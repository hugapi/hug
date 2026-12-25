//! Keep one reviewed management change in memory. A second save retires
//! the token held by other tabs. Nothing here is a persisted instruction.

use super::{management, Project, Target, STALE};
use crate::{
    storage::Snapshot,
    transaction::{Change, Transaction},
};
use hug_render::preview;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::path::PathBuf;

const CHECK: &str = "Review the latest undo or redo and confirm the change to the application.";

pub(super) struct Reversal {
    source: PathBuf,
    inverse: Transaction,
    focus: Option<String>,
    previous: Option<String>,
    original_review: Vec<String>,
    redo: bool,
    token: String,
    reviewed: Option<String>,
}

fn nonce() -> Result<String, String> {
    let mut bytes = [0; 16];
    getrandom::fill(&mut bytes).map_err(|_| CHECK)?;
    Ok(format!("{:032x}", u128::from_be_bytes(bytes)))
}

impl Project {
    pub(super) fn commit_management(
        &self,
        selected: &Target,
        focus: Option<&str>,
        tx: Transaction,
        review: Vec<String>,
    ) -> Result<Value, String> {
        let token = nonce()?;
        let mut slot = self.reversal.lock().map_err(|_| STALE)?;
        let inverse = tx.commit()?;
        *slot = Some(Reversal {
            source: selected.source.clone(),
            inverse,
            focus: Some(selected.name.clone()),
            previous: focus.map(str::to_owned),
            original_review: review,
            redo: false,
            token: token.clone(),
            reviewed: None,
        });
        let mut response = self.refresh_module(&selected.source, focus)?;
        response["reverse"] = json!(token);
        response["redo"] = json!(false);
        Ok(response)
    }

    pub(super) fn reverse(
        &self,
        token: &str,
        digest: Option<String>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        let mut slot = self.reversal.lock().map_err(|_| STALE)?;
        let entry = slot.as_mut().filter(|e| e.token == token).ok_or(STALE)?;
        let [change] = entry.inverse.changes() else {
            return Err(STALE.into());
        };
        // Re-enumerate all sibling modules on review and again on save. A
        // newly appearing reference would be missing from the old snapshot.
        let snapshot = Snapshot::read(&entry.source)?;
        let (mut files, deps) = management::inputs(&entry.source, &snapshot)?;
        let path = change.path.to_str().ok_or(STALE)?;
        let current = files.get(path).ok_or(STALE)?;
        let next = std::str::from_utf8(change.after.as_deref().ok_or(STALE)?).map_err(|_| STALE)?;
        let tx = Transaction::prepare(
            entry.source.parent().ok_or(STALE)?,
            vec![Change {
                path: change.path.clone(),
                before: Some(current.as_bytes().to_vec()),
                after: change.after.clone(),
            }],
            deps,
        )?;
        if tx.digest() != entry.inverse.digest() {
            return Err(STALE.into());
        }
        let diff = similar::TextDiff::from_lines(current.as_str(), next)
            .unified_diff()
            .context_radius(0)
            .to_string();
        files.insert(path.to_owned(), next.to_owned());
        let pages =
            hug_source::pages_in_workspace(&change.path, next, &files).map_err(|_| STALE)?;
        let page = entry
            .focus
            .as_ref()
            .map(|name| pages.iter().find(|p| p.name == *name).ok_or(STALE))
            .transpose()?;
        if let Some(digest) = digest {
            if !acknowledged || entry.reviewed.as_deref() != Some(&digest) {
                return Err(CHECK.into());
            }
            let token = nonce()?;
            entry.reviewed = None;
            entry.inverse = tx.commit()?;
            entry.token = token;
            entry.redo = !entry.redo;
            std::mem::swap(&mut entry.focus, &mut entry.previous);
            let mut response = self.refresh_module(&entry.source, entry.previous.as_deref())?;
            response["reverse"] = json!(entry.token);
            response["redo"] = json!(entry.redo);
            return Ok(response);
        }
        let mut review = entry.original_review.clone();
        if !entry.redo {
            review.insert(
                0,
                "Undo the change below. Check restored routes, access rules and actions. Stored records stay unchanged.".into(),
            );
        }
        let digest = format!(
            "{:x}",
            Sha256::new()
                .chain_update(nonce()?)
                .chain_update(tx.digest())
                .finalize()
        );
        let response = json!({
            "settings":path,"diff":diff,"digest":digest,"review":review,
            "redo":entry.redo,"html":page.map(preview::page),"page":page
        });
        entry.reviewed = Some(digest);
        Ok(response)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{editor::management::Operation, pages::Mode};
    use std::fs;

    const PAGES: &str = r#"import hug

def quote(weight: float):
    raise RuntimeError("private-canary")

@hug.page("/")
def home():
    return hug.heading("Home")

@hug.page("/archive")
def archive():
    return hug.text("History")
"#;

    fn fixture() -> (tempfile::TempDir, PathBuf) {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("app.py");
        fs::write(&file, PAGES).unwrap();
        (dir, file)
    }

    fn revision(project: &Project, id: usize) -> String {
        project.target(id).unwrap().open().unwrap()["revision"]
            .as_str()
            .unwrap()
            .into()
    }

    fn change(project: &Project, id: usize, operation: Value) -> Value {
        let rev = revision(project, id);
        let op = || serde_json::from_value::<Operation>(operation.clone()).unwrap();
        let review = project
            .manage(id, &rev, op(), Mode::Review, None, false)
            .unwrap();
        let digest = review["digest"].as_str().unwrap().to_owned();
        project
            .manage(id, &rev, op(), Mode::Save, Some(digest), true)
            .unwrap()
    }

    fn reverse(project: &Project, saved: &Value) -> Value {
        let token = saved["reverse"].as_str().unwrap();
        let review = project.reverse(token, None, false).unwrap();
        assert_eq!(review["redo"], saved["redo"]);
        assert!(!review.to_string().contains("private-canary"));
        let digest = review["digest"].as_str().unwrap().to_owned();
        assert!(project.reverse(token, Some(digest.clone()), false).is_err());
        assert!(project
            .reverse(token, Some("invalid".into()), true)
            .is_err());
        let result = project.reverse(token, Some(digest), true).unwrap();
        assert_ne!(result["redo"], saved["redo"]);
        assert!(project.reverse(token, None, false).is_err());
        result
    }

    #[test]
    fn removing_and_restoring_a_page_preserves_indices_and_single_function_scope() {
        let (_dir, file) = fixture();
        let project = Project::one(&file, "archive").unwrap();
        let saved = change(&project, 0, json!({"kind":"remove"}));
        let removed = fs::read_to_string(&file).unwrap();
        assert!(saved["target"].is_null() && !removed.contains("def archive"));
        assert!(project.target(0).is_err());
        let undo = reverse(&project, &saved);
        assert_eq!(undo["target"], 0);
        assert_eq!(project.target(0).unwrap().name, "archive");
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        let redo = reverse(&project, &undo);
        assert!(redo["target"].is_null() && project.target(0).is_err());
        assert_eq!(project.targets.lock().unwrap().len(), 1);
        assert_eq!(fs::read_to_string(&file).unwrap(), removed);
    }

    #[test]
    fn copied_page_returns_to_its_original_slot_without_exposing_other_functions() {
        let (_dir, file) = fixture();
        let project = Project::one(&file, "home").unwrap();
        let copy = change(
            &project,
            0,
            json!({"kind":"duplicate","route":"/two","name":"second"}),
        );
        assert_eq!(copy["target"], 1);
        let after = fs::read(&file).unwrap();
        let undo = reverse(&project, &copy);
        assert_eq!(undo["target"], 0);
        assert!(project.target(1).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        let redo = reverse(&project, &undo);
        assert_eq!(redo["target"], 1);
        assert_eq!(project.target(1).unwrap().name, "second");
        assert_eq!(project.targets.lock().unwrap().len(), 2);
        assert_eq!(fs::read(&file).unwrap(), after);
    }

    #[test]
    fn refuse_replaced_reviews_and_changed_or_new_dependencies() {
        for edited in [
            "app.py",
            "app.hug.toml",
            "links.py",
            "other.py",
            "other.hug.toml",
        ] {
            let (_dir, file) = fixture();
            let root = file.parent().unwrap();
            fs::write(root.join("other.py"), "def unrelated(): pass\n").unwrap();
            let project = Project::one(&file, "home").unwrap();
            let old = change(&project, 0, json!({"kind":"route","route":"/first"}));
            let saved = change(&project, 0, json!({"kind":"route","route":"/new"}));
            assert!(project
                .reverse(old["reverse"].as_str().unwrap(), None, false)
                .is_err());
            let token = saved["reverse"].as_str().unwrap();
            let digest = || {
                project.reverse(token, None, false).unwrap()["digest"]
                    .as_str()
                    .unwrap()
                    .to_owned()
            };
            let first = digest();
            let current = digest();
            assert!(project.reverse(token, Some(first), true).is_err());
            fs::write(root.join(edited), "# external\n").unwrap();
            let after = fs::read(&file).unwrap();
            assert!(
                project.reverse(token, Some(current), true).is_err(),
                "{edited}"
            );
            assert_eq!(fs::read(&file).unwrap(), after);
            assert_eq!(
                fs::read_to_string(root.join(edited)).unwrap(),
                "# external\n"
            );
        }
    }

    #[test]
    fn attach_requires_current_visible_same_directory_functions() {
        let (_dir, file) = fixture();
        let root = file.parent().unwrap();
        fs::write(root.join("other.py"), "def calculate(count:int): pass\n").unwrap();
        let attach = |name: &str, path: &str| {
            json!({"kind":"attach","intent":{
                "kind":"create_page","path":"app.py","name":"added","route":"/added",
                "root":{"kind":"form","target":{"name":name,"path":path},"binding":"entry","clear_on_success":[]}
            }})
        };
        let one = Project::one(&file, "home").unwrap();
        let selected = Project::file(&file).unwrap();
        let external = attach("calculate", "other.py");
        for (project, id, value) in [
            (&one, 0, external.clone()),
            (&one, 0, attach("quote", "app.py")),
            (&selected, 1, external.clone()),
            (&selected, 1, attach("quote", "../app.py")),
        ] {
            let rev = revision(project, id);
            let operation = serde_json::from_value(value).unwrap();
            assert!(project
                .manage(id, &rev, operation, Mode::Review, None, false)
                .is_err());
            assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        }
        let all = Project::discover(root).unwrap();
        let saved = change(&all, 1, external);
        assert!(fs::read_to_string(&file)
            .unwrap()
            .contains("from other import calculate"));
        reverse(&all, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
    }
}
