//! Keep one reviewed management change in memory. A second save retires
//! the token held by other tabs. Nothing here is a persisted instruction.

use super::{management, Project, Target, STALE};
use crate::{storage::Snapshot, transaction::Transaction};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::path::PathBuf;

const CHECK: &str = "Review the latest undo or redo and confirm the change to the application.";

pub(super) struct Reversal {
    source: PathBuf,
    inverse: Transaction,
    // None for unrelated edits. A missing project layout has its own stamp.
    table_layout: Option<String>,
    focus: Option<String>,
    previous: Option<String>,
    original_review: Vec<String>,
    undo_warning: Option<String>,
    helper: Option<String>,
    affected: Vec<(String, String)>,
    redo: bool,
    token: String,
    reviewed: Option<String>,
}

pub(super) fn nonce() -> Result<String, String> {
    let mut bytes = [0; 16];
    getrandom::fill(&mut bytes).map_err(|_| CHECK)?;
    Ok(format!("{:032x}", u128::from_be_bytes(bytes)))
}

impl Project {
    fn refresh_siblings(
        &self,
        source: &std::path::Path,
        group: &Transaction,
    ) -> Result<(), String> {
        for change in group.changes() {
            let file = source.with_file_name(&change.path);
            if file != source {
                self.refresh_module(&file, None)?;
            }
        }
        Ok(())
    }

    // The Python transaction may be in a package. Check the project layout
    // separately and retain the original approval across both directions.
    fn check_table_layout(&self, expected: Option<&str>) -> Result<(), String> {
        if let Some(stamp) = expected {
            let bytes = crate::transaction::read_layout(&self.root)?;
            if super::page_styles::stamp(bytes.as_deref()) != stamp {
                return Err("The project layout changed. Reopen the table and review its result view before editing.".into());
            }
        }
        Ok(())
    }

    pub(super) fn commit_management(
        &self,
        selected: &Target,
        focus: Option<&str>,
        (tx, table_layout): (Transaction, Option<String>),
        review: Vec<String>,
        affected: Vec<(String, String)>,
        operation: &management::Operation,
    ) -> Result<Value, String> {
        use management::Operation;
        let helper = match operation {
            Operation::ExtractSection { name, .. } => Some(name.as_str()),
            _ => None,
        };
        let undo_warning = match operation {
            Operation::RepairFormSection {section,old,new} => Some(format!(
                "Undo restores the missing input {old} in {section} on every calling page. The writer still uses {new}. Repair the success settings before running the app."
            )),
            Operation::RepairFields {..} | Operation::RepairField {..} => Some(
                "Undo restores stale form references. The Python inputs stay changed. Check the success settings before running the app.".into()
            ),
            _ => None,
        };
        let token = nonce()?;
        let mut slot = self.reversal.lock().map_err(|_| STALE)?;
        self.check_table_layout(table_layout.as_deref())?;
        let inverse = tx.commit()?;
        *slot = Some(Reversal {
            source: selected.source.clone(),
            inverse,
            table_layout,
            focus: Some(selected.name.clone()),
            previous: focus.map(str::to_owned),
            original_review: review,
            undo_warning,
            helper: helper.map(str::to_owned),
            affected,
            redo: false,
            token: token.clone(),
            reviewed: None,
        });
        let source = &selected.source;
        self.refresh_siblings(source, &slot.as_ref().ok_or(STALE)?.inverse)?;
        let mut response = self.refresh_with_helper(source, focus, helper)?;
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

        crate::transaction::begin_inverse(&mut entry.reviewed, digest.as_deref(), acknowledged)?;

        // An exact source match is insufficient when a later refresh
        // retired a participating page. A removal has no current focus.
        {
            let targets = self.targets.lock().map_err(|_| STALE)?;
            let visible = |source: &std::path::Path, name: &str| {
                targets.iter().any(|t| {
                    t.source == source
                        && t.name == name
                        && !t.removed.load(std::sync::atomic::Ordering::Relaxed)
                })
            };
            if entry
                .previous
                .as_ref()
                .is_some_and(|name| !visible(&entry.source, name))
                || entry
                    .affected
                    .iter()
                    .any(|(path, name)| !visible(&entry.source.with_file_name(path), name))
            {
                return Err(STALE.into());
            }
        }

        // Re-enumerate all sibling modules on review and again on save. A
        // newly appearing reference would be missing from the old snapshot.
        let snapshot = Snapshot::read(&entry.source)?;
        let (mut files, deps) = management::inputs(&entry.source, &snapshot)?;
        let path = entry
            .source
            .file_name()
            .and_then(|f| f.to_str())
            .ok_or(STALE)?;
        let updates = entry
            .inverse
            .changes()
            .iter()
            .map(|change| {
                let file = change.path.to_str().ok_or(STALE)?.to_owned();
                let text = std::str::from_utf8(change.after.as_deref().ok_or(STALE)?)
                    .map_err(|_| STALE)?;
                Ok((file, text.to_owned()))
            })
            .collect::<Result<Vec<_>, &str>>()?;
        let tx = management::group(
            entry.source.parent().ok_or(STALE)?,
            &mut files,
            deps,
            updates.into_iter(),
        )?;
        if tx.digest() != entry.inverse.digest() {
            return Err(STALE.into());
        }
        // Only an exact, reviewed inverse may restore the original, broken
        // declaration. Keep it out of the otherwise validated preview.
        let (site, missing) = match super::existing_site(&files, path) {
            Ok(site) => (site, false),
            Err(reason) if !entry.redo => {
                let original = hug_author::site_for_repair(&files, path)?.ok_or(reason)?;
                (Some(original), true)
            }
            Err(reason) => return Err(reason),
        };
        let mut style = site.clone();
        if let Some(settings) = style.as_mut().filter(|_| missing) {
            settings.navigation.clear();
        }
        let mut response = management::preview_page(
            &self.sections_in(&entry.source)?,
            &files,
            path,
            entry.focus.as_deref(),
            style.as_ref(),
            &entry.affected,
        )?;
        self.check_table_layout(entry.table_layout.as_deref())?;
        if digest.is_some() {
            let token = nonce()?;
            entry.inverse = tx.commit()?;
            entry.token = token;
            entry.redo = !entry.redo;
            std::mem::swap(&mut entry.focus, &mut entry.previous);
            self.refresh_siblings(&entry.source, &entry.inverse)?;
            let mut response = self.refresh_with_helper(
                &entry.source,
                entry.previous.as_deref(),
                if entry.redo {
                    None
                } else {
                    entry.helper.as_deref()
                },
            )?;
            response["reverse"] = json!(entry.token);
            response["redo"] = json!(entry.redo);
            return Ok(response);
        }
        let mut review = entry.original_review.clone();
        if !entry.redo {
            // Clearing a menu has no new destinations to flag on initial
            // review. Undo can make guarded destinations visible again.
            if let Some(site) = &site {
                let routes = super::site_routes(&files, path)?;
                for (_, link) in &site.navigation {
                    if routes
                        .iter()
                        .any(|route| route.route == *link && route.guarded)
                    {
                        review.push(format!("After undo, every visitor can see the link to {link}. The destination still checks its request provider."));
                    }
                }
            }
            review.insert(
                0,
                "Undo the original change described below. Check restored routes, access rules and actions. Stored records stay unchanged.".into(),
            );
            if let Some(message) = &entry.undo_warning {
                review.insert(0, message.clone());
            }
        }
        let digest = format!(
            "{:x}",
            Sha256::new()
                .chain_update(nonce()?)
                .chain_update(tx.digest())
                .finalize()
        );
        if missing {
            review.insert(0, "Undo restores missing navigation destinations. The app may refuse to start until you repair them. The preview omits the menu.".into());
        }
        management::diffs(&mut response, &tx)?;
        response["name"] = json!(entry.focus);
        response["digest"] = json!(digest);
        response["review"] = json!(review);
        response["redo"] = json!(entry.redo);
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
        let backup = file.with_extension("pending");
        fs::rename(&file, &backup).unwrap();
        assert_eq!(project.catalog(true).unwrap()["removed"], json!([0, 1]));
        fs::rename(&backup, &file).unwrap();
        assert!(project
            .reverse(copy["reverse"].as_str().unwrap(), None, false)
            .is_err());
        assert_eq!(project.catalog(true).unwrap()["added"], json!([0, 1]));
        assert_eq!(project.targets.lock().unwrap().len(), 2);
        let after = fs::read(&file).unwrap();
        let undo = reverse(&project, &copy);
        assert_eq!(undo["target"], 0);
        assert!(project.target(1).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        assert_eq!(project.catalog(true).unwrap()["added"], json!([]));
        let redo = reverse(&project, &undo);
        assert_eq!(redo["target"], 1);
        assert_eq!(project.target(1).unwrap().name, "second");
        assert_eq!(project.targets.lock().unwrap().len(), 2);
        assert_eq!(fs::read(&file).unwrap(), after);
    }

    #[test]
    fn restoring_source_after_a_conflict_requires_another_undo_review() {
        let (_dir, file) = fixture();
        let project = Project::one(&file, "home").unwrap();
        let saved = change(&project, 0, json!({"kind":"route","route":"/first"}));
        let token = saved["reverse"].as_str().unwrap();
        let digest = || {
            project.reverse(token, None, false).unwrap()["digest"]
                .as_str()
                .unwrap()
                .to_owned()
        };
        let first = digest();
        let original = fs::read(&file).unwrap();
        fs::write(&file, "# external edit").unwrap();
        assert!(project.reverse(token, Some(first.clone()), true).is_err());
        fs::write(&file, &original).unwrap();
        assert!(project.reverse(token, Some(first), true).is_err());
        assert_eq!(fs::read(&file).unwrap(), original);
        project.reverse(token, Some(digest()), true).unwrap();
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

    fn review(project: &Project, id: usize, value: Value) -> Result<Value, String> {
        project.manage(
            id,
            &revision(project, id),
            serde_json::from_value(value).unwrap(),
            Mode::Review,
            None,
            false,
        )
    }

    #[test]
    fn rename_changes_only_the_declaration_and_restores_each_target_slot() {
        let (_dir, file) = fixture();
        let project = Project::one(&file, "home").unwrap();
        let op = json!({"kind":"rename","name":"start"});
        let link = file.with_file_name("consumer.py");
        fs::write(&link, "from app import home\n").unwrap();
        assert!(review(&project, 0, op.clone()).is_err());
        fs::write(&link, "").unwrap();
        assert!(review(&project, 0, json!({"kind":"rename","name":"archive"})).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        let saved = change(&project, 0, op);
        let expected = PAGES.replace("def home(", "def start(");
        assert_eq!(saved["target"], 1);
        assert!(project.target(0).is_err());
        assert_eq!(project.target(1).unwrap().name, "start");
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
        let undo = reverse(&project, &saved);
        assert_eq!(undo["target"], 0);
        assert_eq!(project.target(0).unwrap().name, "home");
        assert!(project.target(1).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        assert_eq!(project.catalog(true).unwrap()["added"], json!([]));
        let redo = reverse(&project, &undo);
        assert_eq!(redo["target"], 1);
        assert!(project.target(0).is_err());
        assert_eq!(project.targets.lock().unwrap().len(), 2);
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
    }

    const AUTH: &str = "# policy\r\ndef member(request) -> str:\r\n    raise PermissionError('private-canary')\r\n";

    #[test]
    fn guarded_attach_needs_a_visible_current_provider_and_retains_its_source() {
        let (_dir, file) = fixture();
        let auth = file.with_file_name("policy.py");
        fs::write(&auth, AUTH).unwrap();
        let op = json!({"kind":"attach","actor":{"path":"policy.py","name":"member"},
            "intent":{"kind":"create_page","path":"app.py","name":"inbox","route":"/inbox",
            "root":{"kind":"text","text":"Inbox"}}});
        let scoped = Project::file(&file).unwrap();
        assert!(review(&scoped, 1, op.clone()).is_err());
        let project = Project::discover(file.parent().unwrap()).unwrap();
        let check = review(&project, 1, op.clone()).unwrap();
        assert_eq!(
            check["actor"],
            json!({"path":"policy.py","name":"member","line":2})
        );
        assert!(!check.to_string().contains("private-canary"));
        fs::write(&auth, AUTH.replace("request", "user")).unwrap();
        assert!(review(&project, 1, op.clone()).is_err());
        fs::write(&auth, format!("{AUTH}\n# new policy\n")).unwrap();
        assert!(project
            .manage(
                1,
                &revision(&project, 1),
                serde_json::from_value(op.clone()).unwrap(),
                Mode::Save,
                Some(check["digest"].as_str().unwrap().into()),
                true
            )
            .is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        fs::write(&auth, AUTH).unwrap();
        let saved = change(&project, 1, op);
        let after = fs::read_to_string(&file).unwrap();
        assert!(after.contains("from policy import member"));
        assert!(after.contains(r#"provide={"_actor": member}"#));
        let undo = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        reverse(&project, &undo);
        assert_eq!(fs::read_to_string(&file).unwrap(), after);
        assert_eq!(fs::read_to_string(&auth).unwrap(), AUTH);
    }

    const BOARD: &str = r#"import hug
from policy import member

def save(text: str, *, _actor: str):
    raise RuntimeError("private-canary")

def rows():
    return []

@hug.page("/", provide={"_actor": member})
def home(*, _actor):
    composer = hug.form(save)
    return hug.column(composer, hug.table(rows))
"#;

    #[test]
    fn guarded_connection_uses_verified_provider_for_review_save_and_reverse() {
        let (_dir, file) = fixture();
        let auth = file.with_file_name("policy.py");
        fs::write(&file, BOARD).unwrap();
        fs::write(&auth, AUTH).unwrap();
        let project = Project::one(&file, "home").unwrap();
        let op = json!({"kind":"connect","path":[1],"binding":"composer"});
        let check = review(&project, 0, op.clone()).unwrap();
        assert_eq!(check["page"]["root"]["kind"], "column");
        assert_eq!(
            check["actor"],
            json!({"path":"policy.py","name":"member","line":2})
        );
        assert!(!check.to_string().contains("private-canary"));
        let saved = change(&project, 0, op);
        let after = BOARD.replace("table(rows)", "table(rows, refresh_on=composer.success)");
        assert_eq!(fs::read_to_string(&file).unwrap(), after);
        let token = saved["reverse"].as_str().unwrap();
        let undo_review = project.reverse(token, None, false).unwrap();
        assert_eq!(undo_review["actor"], check["actor"]);
        assert_eq!(undo_review["page"]["root"]["kind"], "column");
        let undo = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), BOARD);
        let redo = reverse(&project, &undo);
        assert_eq!(fs::read_to_string(&file).unwrap(), after);
        assert_eq!(fs::read_to_string(&auth).unwrap(), AUTH);
        fs::write(&auth, format!("{AUTH}\n# external\n")).unwrap();
        assert!(project
            .reverse(redo["reverse"].as_str().unwrap(), None, false)
            .is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), after);
    }

    fn display(path: &[usize], property: &str, value: Option<&str>) -> Value {
        json!({"kind":"set_display","path":path,"property":property,"value":value})
    }

    #[test]
    fn display_defaults_and_exact_heading_history_are_distinct() {
        let (_dir, file) = fixture();
        let project = Project::one(&file, "home").unwrap();
        let level = |value| display(&[], "level", value);
        assert!(serde_json::from_value::<Operation>(json!({
            "kind":"set_display", "path":[], "property":"level"
        }))
        .is_err());
        for op in [
            level(None),
            level(Some("0")),
            level(Some("7")),
            level(Some("01")),
            display(&[], "button", Some("Wrong target")),
            display(&[], "text", None),
            display(&[], "text", Some("Home")),
            display(&[], "unknown", Some("Do not replace")),
        ] {
            assert!(review(&project, 0, op).is_err());
        }
        let saved = change(&project, 0, level(Some("1")));
        let explicit = PAGES.replace("heading(\"Home\")", "heading(\"Home\", level=1)");
        assert_eq!(fs::read_to_string(&file).unwrap(), explicit);
        assert!(review(&project, 0, level(Some("1"))).is_err());
        let undo = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        reverse(&project, &undo);
        assert_eq!(fs::read_to_string(&file).unwrap(), explicit);
        change(&project, 0, level(Some("6")));
        assert_eq!(
            fs::read_to_string(&file).unwrap(),
            explicit.replace("level=1", "level=6")
        );
        change(&project, 0, level(None));
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
    }

    #[test]
    fn guarded_text_history_preserves_literals_comments_and_crlf_and_refuses_stale_undo() {
        let (_dir, file) = fixture();
        let auth = file.with_file_name("policy.py");
        fs::write(&auth, AUTH).unwrap();
        let original = BOARD
            .replace(
                "hug.column(composer, hug.table(rows))",
                "hug.column(\n        hug.heading('Notes', level=2),  # heading\n        hug.text(('Read first')),  # guidance\n        composer, hug.table(rows),\n    )",
            )
            .replace('\n', "\r\n");
        fs::write(&file, &original).unwrap();
        let project = Project::one(&file, "home").unwrap();
        assert!(review(&project, 0, display(&[2], "text", Some("No"))).is_err());
        for (index, old) in [(0, "'Notes'"), (1, "'Read first'")] {
            let op = display(&[index], "text", Some("Today's \"tasks\""));
            let checked = review(&project, 0, op.clone()).unwrap();
            assert_eq!(checked["actor"]["name"], "member");
            assert!(!checked.to_string().contains("private-canary"));
            assert_eq!(fs::read_to_string(&file).unwrap(), original);
            let edited = original.replace(old, r#""Today's \"tasks\"""#);
            let saved = change(&project, 0, op);
            assert_eq!(fs::read_to_string(&file).unwrap(), edited);
            let undo = reverse(&project, &saved);
            assert_eq!(fs::read_to_string(&file).unwrap(), original);
            let redo = reverse(&project, &undo);
            assert_eq!(fs::read_to_string(&file).unwrap(), edited);
            let token = redo["reverse"].as_str().unwrap();
            let approval = project.reverse(token, None, false).unwrap();
            fs::write(&auth, format!("{AUTH}\n# changed\n")).unwrap();
            assert!(project
                .reverse(
                    token,
                    Some(approval["digest"].as_str().unwrap().to_owned()),
                    true
                )
                .is_err());
            assert_eq!(fs::read_to_string(&file).unwrap(), edited);
            fs::write(&auth, AUTH).unwrap();
            fs::write(&file, &original).unwrap();
        }
    }

    #[test]
    fn guarded_caption_preserves_events_comments_crlf_and_approval_scope() {
        let (_dir, file) = fixture();
        let auth = file.with_file_name("policy.py");
        fs::write(&auth, AUTH).unwrap();
        let board = BOARD
            .replace(
                "hug.form(save)",
                "hug.form(\n        save,\n        focus_on_success='text',\n    )  # writer",
            )
            .replace(
                "hug.table(rows)",
                "hug.table(rows, refresh_on=composer.success)",
            )
            .replace('\n', "\r\n");
        fs::write(&file, &board).unwrap();
        let project = Project::one(&file, "home").unwrap();
        let button = |value| display(&[0], "button", value);
        let set = button(Some("Save"));
        let checked = review(&project, 0, set.clone()).unwrap();
        assert_eq!(checked["actor"]["name"], "member");
        assert!(!checked.to_string().contains("private-canary"));
        assert_eq!(fs::read_to_string(&file).unwrap(), board);
        let rev = revision(&project, 0);
        fs::write(&auth, format!("{AUTH}\n# reconsider access\n")).unwrap();
        assert!(project
            .manage(
                0,
                &rev,
                serde_json::from_value(set.clone()).unwrap(),
                Mode::Save,
                Some(checked["digest"].as_str().unwrap().into()),
                true
            )
            .is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), board);
        fs::write(&auth, AUTH).unwrap();
        let saved = change(&project, 0, set);
        let explicit = board.replace(
            "focus_on_success='text',",
            "focus_on_success='text',\r\n        button=\"Save\",",
        );
        assert_eq!(fs::read_to_string(&file).unwrap(), explicit);
        let undo = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), board);
        reverse(&project, &undo);
        let reset = change(&project, 0, button(None));
        assert_eq!(fs::read_to_string(&file).unwrap(), board);
        reverse(&project, &reset);
        assert_eq!(fs::read_to_string(&file).unwrap(), explicit);
        let single = explicit.replace("button=\"Save\"", "button = 'Save'");
        fs::write(&file, &single).unwrap();
        let edited = change(&project, 0, button(Some("Send")));
        assert_eq!(
            fs::read_to_string(&file).unwrap(),
            single.replace("'Save'", "\"Send\"")
        );
        reverse(&project, &edited);
        assert_eq!(fs::read_to_string(&file).unwrap(), single);
    }

    #[test]
    fn display_reset_refuses_a_destructive_default_and_ambiguous_comments() {
        let (_dir, file) = fixture();
        fs::write(file.with_file_name("policy.py"), AUTH).unwrap();
        for call in [
            "save, button='Remove', destructive=True",
            "save, # reason,\n        button='Save'",
            "save, button='Save', # specific to this label\n    ",
        ] {
            let original = BOARD.replace("form(save)", &format!("form({call})"));
            fs::write(&file, &original).unwrap();
            let project = Project::one(&file, "home").unwrap();
            assert!(review(&project, 0, display(&[0], "button", None)).is_err());
            assert_eq!(fs::read_to_string(&file).unwrap(), original);
        }
    }

    #[test]
    fn guarded_table_events_keep_identity_across_review_undo_and_stale_notice() {
        let (_dir, file) = fixture();
        let auth = file.with_file_name("policy.py");
        let board = BOARD
            .replace(
                "def rows()",
                "def correct(text: str, *, _actor: str):\n    pass\n\ndef rows()",
            )
            .replace(
                "return hug.column(composer,",
                "corrector = hug.form(correct)\n    return hug.column(composer, corrector,",
            )
            .replace("table(rows)", "table(rows, refresh_on=composer.success)");
        fs::write(&file, &board).unwrap();
        fs::write(&auth, AUTH).unwrap();
        let project = Project::one(&file, "home").unwrap();
        let op = json!({"kind":"set_table_events","path":[2],"refresh":["composer","corrector"],"invalidate":null});
        let check = review(&project, 0, op.clone()).unwrap();
        assert_eq!(check["actor"]["name"], "member");
        assert!(!check.to_string().contains("private-canary"));
        let saved = change(&project, 0, op);
        let both = board.replace("composer.success", "(composer.success, corrector.success)");
        assert_eq!(fs::read_to_string(&file).unwrap(), both);
        let undo = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), board);
        reverse(&project, &undo);
        assert_eq!(fs::read_to_string(&file).unwrap(), both);
        let notice = |name: &str| json!({"kind":"set_table_events","path":[2],"refresh":[],"invalidate":name});
        assert!(review(&project, 0, notice("unknown")).is_err());
        let saved = change(&project, 0, notice("corrector"));
        let stale = board.replace(
            "refresh_on=composer.success",
            "invalidate_on=corrector.success",
        );
        assert_eq!(fs::read_to_string(&file).unwrap(), stale);
        fs::write(&auth, format!("{AUTH}\n# external\n")).unwrap();
        assert!(project
            .reverse(saved["reverse"].as_str().unwrap(), None, false)
            .is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), stale);
    }

    #[test]
    fn missing_computed_or_shadowed_authority_never_falls_back_to_public_connect() {
        let (_dir, file) = fixture();
        fs::write(&file, BOARD).unwrap();
        let auth = file.with_file_name("policy.py");
        let project = Project::one(&file, "home").unwrap();
        let op = json!({"kind":"connect","path":[1],"binding":"composer"});
        let denied = || {
            let error = review(&project, 0, op.clone()).unwrap_err();
            assert!(!error.contains("private-canary"));
        };
        denied();
        fs::write(&auth, format!("{AUTH}\nmember = other\n")).unwrap();
        denied();
        fs::write(&auth, AUTH).unwrap();
        fs::write(
            &file,
            BOARD.replace(r#"{"_actor": member}"#, "configuration()"),
        )
        .unwrap();
        denied();
        fs::write(&file, BOARD).unwrap();
        let current = revision(&project, 0);
        fs::create_dir(file.with_file_name("policy")).unwrap();
        assert!(project
            .manage(
                0,
                &current,
                serde_json::from_value(op).unwrap(),
                Mode::Review,
                None,
                false
            )
            .is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), BOARD);
    }

    #[test]
    fn import_check_rejects_native_extensions_without_opening_them() {
        let files = hug_author::Workspace::from([("policy.py".into(), AUTH.into())]);
        for ext in [
            "policy.so",
            "POLICY.cp313-win_amd64.pyd",
            "hug.abi3.so",
            "Policy.PY",
        ] {
            let dir = tempfile::tempdir().unwrap();
            fs::write(dir.path().join("unrelated.so"), "").unwrap();
            management::check_imports(dir.path(), &files).unwrap();
            fs::write(dir.path().join(ext), "").unwrap();
            assert!(
                management::check_imports(dir.path(), &files).is_err(),
                "{ext}"
            );
        }
    }

    const WRITER: &str = r#"import hug
from posts import send

@hug.page("/")
def home():
    editor = hug.form(
        send, button="text",
        clear_on_success=["text"], # text stays a label
        focus_on_success='text',
    )
    return hug.column(hug.heading("text"), editor)
"#;
    const ORIGINAL: &str = "def send(text: str): raise RuntimeError('private-canary')\n";
    const REVISED: &str = "def send(message: str): raise RuntimeError('private-canary')\n";

    fn repair_op(baseline: &Value) -> Value {
        json!({"kind":"repair_field", "binding":"editor", "old":"text",
            "new":"message", "baseline":baseline["revision"]})
    }

    #[test]
    fn repair_requires_two_known_revisions_and_preserves_the_edited_action_and_other_literals() {
        for local in [false, true] {
            let (_dir, file) = fixture();
            let posts = file.with_file_name("posts.py");
            let source = WRITER.replace('\n', "\r\n");
            let current = if local {
                fs::write(&file, source.replace("from posts import send", ORIGINAL)).unwrap();
                source.replace("from posts import send", REVISED)
            } else {
                fs::write(&file, &source).unwrap();
                fs::write(&posts, ORIGINAL).unwrap();
                source
            };
            let project = Project::one(&file, "home").unwrap();
            let initial = project.open_target(0).unwrap();
            assert!(initial.get("field_repairs").is_none());
            fs::write(
                if local { &file } else { &posts },
                if local { current.as_str() } else { REVISED },
            )
            .unwrap();
            let op = repair_op(&initial);
            assert!(review(&project, 0, op.clone()).is_err());
            let changed = project.open_target(0).unwrap();
            assert_eq!(
                changed["field_repairs"],
                json!([{
                    "binding":"editor","function":"send","old":"text","choices":["message"],
                    "clear":true,"focus":true,"baseline":initial["revision"]
                }]),
                "{changed}"
            );
            assert!(!changed.to_string().contains("private-canary"));
            let proposal = review(&project, 0, op.clone()).unwrap();
            assert!(!proposal.to_string().contains("private-canary"));
            assert_eq!(fs::read_to_string(&file).unwrap(), current);
            for (key, invalid) in [
                ("old", "other"),
                ("binding", "send"),
                ("new", "_actor"),
                ("baseline", "stale"),
            ] {
                let mut wrong = op.clone();
                wrong[key] = json!(invalid);
                assert!(review(&project, 0, wrong).is_err());
            }
            let saved = change(&project, 0, op);
            let expected = current
                .replace("[\"text\"]", "[\"message\"]")
                .replace("'text'", "'message'");
            assert_eq!(fs::read_to_string(&file).unwrap(), expected);
            let undo = reverse(&project, &saved);
            assert_eq!(fs::read_to_string(&file).unwrap(), current);
            reverse(&project, &undo);
            assert_eq!(fs::read_to_string(&file).unwrap(), expected);
            if !local {
                assert_eq!(fs::read_to_string(&posts).unwrap(), REVISED);
            }
        }
    }

    #[test]
    fn repair_denies_cold_open_ambiguous_imports_new_actions_and_replaced_selections() {
        for conflict in [
            "cold", "shadow", "action", "window", "page", "restored", "rereview",
        ] {
            let (_dir, file) = fixture();
            let posts = file.with_file_name("posts.py");
            fs::write(&file, WRITER).unwrap();
            fs::write(&posts, ORIGINAL).unwrap();
            let project = Project::discover(file.parent().unwrap()).unwrap();
            let first = project.open_target(0).unwrap();
            fs::write(&posts, REVISED).unwrap();
            let operation = repair_op(&first);
            let changed = project.open_target(0).unwrap();
            let proposal = review(&project, 0, operation.clone()).unwrap();
            let reopened = Project::discover(file.parent().unwrap()).unwrap();
            let active = match conflict {
                "cold" => {
                    assert!(reopened
                        .open_target(0)
                        .unwrap()
                        .get("field_repairs")
                        .is_none());
                    &reopened
                }
                "restored" => {
                    fs::write(&posts, ORIGINAL).unwrap();
                    project.open_target(0).unwrap();
                    fs::write(&posts, REVISED).unwrap();
                    project.open_target(0).unwrap();
                    review(&project, 0, operation.clone()).unwrap();
                    &project
                }
                "rereview" => {
                    review(&project, 0, operation.clone()).unwrap();
                    &project
                }
                "shadow" => {
                    fs::write(file.with_file_name("posts.so"), "").unwrap();
                    &project
                }
                "action" => {
                    fs::write(&posts, format!("{REVISED}# changed\n")).unwrap();
                    &project
                }
                "page" => {
                    fs::write(&file, WRITER.replace("heading", "text")).unwrap();
                    &project
                }
                _ => {
                    project.open_target(1).unwrap();
                    &project
                }
            };
            let before = fs::read(&file).unwrap();
            let handler = fs::read(&posts).unwrap();
            assert!(
                active
                    .manage(
                        0,
                        changed["revision"].as_str().unwrap(),
                        serde_json::from_value(operation).unwrap(),
                        Mode::Save,
                        Some(proposal["digest"].as_str().unwrap().into()),
                        true
                    )
                    .is_err(),
                "{conflict}"
            );
            assert_eq!(fs::read(&file).unwrap(), before);
            assert_eq!(fs::read(&posts).unwrap(), handler);
        }
    }

    fn removal(path: &[usize]) -> Value {
        json!({"kind":"remove_component","path":path})
    }

    #[test]
    fn remove_a_single_unlinked_placement_without_stranding_a_shared_action() {
        let (_dir, file) = fixture();
        let source = PAGES.replace(
            r#"    return hug.heading("Home")"#,
            "    top = hug.form(quote, key='top')\n    bottom = hug.form(quote, key='bottom')\n    return hug.column(hug.heading('Home'), hug.row(top, bottom))",
        );
        fs::write(&file, &source).unwrap();
        let project = Project::one(&file, "home").unwrap();
        for path in [&[][..], &[1], &[1, 2], &[0, 0]] {
            assert!(review(&project, 0, removal(path)).is_err());
        }
        let op = removal(&[1, 1]);
        let checked = review(&project, 0, op.clone()).unwrap();
        assert!(!checked.to_string().contains("private-canary"));
        assert!(checked["review"]
            .to_string()
            .contains("does not revoke access"));
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        let saved = change(&project, 0, op);
        let expected = source
            .replace("    bottom = hug.form(quote, key='bottom')\n", "")
            .replace("hug.row(top, bottom)", "hug.row(top)");
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
        assert_eq!(saved["target"], 0);
        assert!(review(&project, 0, removal(&[1, 0])).is_err());
        let undo = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        reverse(&project, &undo);
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
    }

    #[test]
    fn guarded_removal_preserves_the_provider_and_rechecks_it_before_undo() {
        for (index, expected) in [
            (
                0,
                BOARD
                    .replace("    composer = hug.form(save)\n", "")
                    .replace("composer, ", ""),
            ),
            (1, BOARD.replace(", hug.table(rows)", "")),
        ] {
            let (_dir, file) = fixture();
            let auth = file.with_file_name("policy.py");
            fs::write(&auth, AUTH).unwrap();
            let source = BOARD.replace('\n', "\r\n");
            fs::write(&file, &source).unwrap();
            let project = Project::one(&file, "home").unwrap();
            let op = removal(&[index]);
            let checked = review(&project, 0, op.clone()).unwrap();
            assert_eq!(checked["actor"]["name"], "member");
            assert!(!checked.to_string().contains("private-canary"));
            let saved = change(&project, 0, op);
            let reduced = expected.replace('\n', "\r\n");
            assert_eq!(fs::read_to_string(&file).unwrap(), reduced);
            let undo = reverse(&project, &saved);
            assert_eq!(fs::read_to_string(&file).unwrap(), source);
            let redo = reverse(&project, &undo);
            assert_eq!(fs::read_to_string(&file).unwrap(), reduced);
            fs::write(&auth, format!("{AUTH}# new provider\n")).unwrap();
            assert!(project
                .reverse(redo["reverse"].as_str().unwrap(), None, false)
                .is_err());
            assert_eq!(fs::read_to_string(&file).unwrap(), reduced);
        }
    }

    #[test]
    fn removal_refuses_attached_comments_event_endpoints_and_unresolved_access() {
        let (_dir, file) = fixture();
        fs::write(&file, BOARD).unwrap();
        let project = Project::one(&file, "home").unwrap();
        assert!(review(&project, 0, removal(&[0])).is_err());
        fs::write(file.with_file_name("policy.py"), AUTH).unwrap();
        for event in ["refresh_on", "invalidate_on"] {
            let linked = BOARD.replace(
                "table(rows)",
                &format!("table(rows, {event}=composer.success)"),
            );
            fs::write(&file, &linked).unwrap();
            for index in [0, 1] {
                assert!(review(&project, 0, removal(&[index])).is_err());
            }
            assert_eq!(fs::read_to_string(&file).unwrap(), linked);
        }
        let commented = BOARD.replace("form(save)", "form(save)  # keep registration note");
        fs::write(&file, &commented).unwrap();
        assert!(review(&project, 0, removal(&[0])).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), commented);
    }

    fn navigation() -> Value {
        json!({"kind":"site","site":{"navigation":[["Start","/"],["History","/archive"]],
          "accent":"#225e98","font":"serif-headings","spacing":"compact"}})
    }

    #[test]
    fn site_review_save_and_reverse_use_the_candidate_on_every_page() {
        let (_dir, file) = fixture();
        let project = Project::file(&file).unwrap();
        let op = navigation();
        let initial = project.open_target(1).unwrap();
        let preview = review(&project, 1, op.clone()).unwrap();
        assert_eq!(preview["site"]["navigation"], op["site"]["navigation"]);
        assert!(preview["html"].as_str().unwrap().contains("History"));
        assert!(!preview.to_string().contains("private-canary"));
        let html = preview["html"].as_str().unwrap();
        assert!(html.contains("#225e98") && html.contains(r#"aria-current="page""#));
        assert!(!html.contains("href="));
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        let saved = change(&project, 1, op);
        let after = fs::read(&file).unwrap();
        let opened = project.open_target(1).unwrap();
        assert_eq!(opened["html"], preview["html"]);
        assert_eq!(project.open_target(2).unwrap()["site"], opened["site"]);
        let undo_review = project
            .reverse(saved["reverse"].as_str().unwrap(), None, false)
            .unwrap();
        assert_eq!(undo_review["html"], initial["html"]);
        let undone = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        let redo_review = project
            .reverse(undone["reverse"].as_str().unwrap(), None, false)
            .unwrap();
        assert_eq!(redo_review["site"], opened["site"]);
        assert_eq!(redo_review["html"], preview["html"]);
        reverse(&project, &undone);
        assert_eq!(fs::read(&file).unwrap(), after);
        let rename = change(&project, 2, json!({"kind":"rename","name":"past"}));
        let renamed = project
            .open_target(rename["target"].as_u64().unwrap() as usize)
            .unwrap();
        assert_eq!(renamed["site"], opened["site"]);
        let undo = project
            .reverse(rename["reverse"].as_str().unwrap(), None, false)
            .unwrap();
        assert_eq!(undo["site"], opened["site"]);
        reverse(&project, &rename);
        assert_eq!(fs::read(&file).unwrap(), after);
        let cleared = change(&project, 1, json!({"kind":"site","site":null}));
        assert!(project.open_target(1).unwrap()["site"].is_null());
        reverse(&project, &cleared);
        assert_eq!(fs::read(&file).unwrap(), after);
    }

    #[test]
    fn navigation_needs_visible_routes_and_explicit_removal() {
        let (_dir, file) = fixture();
        assert!(serde_json::from_value::<Operation>(json!({"kind":"site"})).is_err());
        let one = Project::one(&file, "home").unwrap();
        assert!(review(&one, 0, navigation()).is_err());
        let project = Project::file(&file).unwrap();
        for link in [
            "https://other.invalid",
            "/missing",
            "//example",
            "/../private",
        ] {
            let operation = json!({"kind":"site","site":{"navigation":[["Unexpected",link]]}});
            assert!(review(&project, 1, operation).is_err());
        }
        for style in [
            json!({"font":"url(evil)"}),
            json!({"spacing":"-1"}),
            json!({"accent":"#ffffff"}),
        ] {
            let op = json!({"kind":"site","site":style});
            assert!(review(&project, 1, op).is_err());
        }
        assert_eq!(fs::read_to_string(&file).unwrap(), PAGES);
        change(&project, 1, navigation());
        let after = fs::read(&file).unwrap();
        let one = Project::one(&file, "home").unwrap();
        let visible = one.open_target(0).unwrap();
        assert_eq!(
            visible["site_routes"],
            json!([{"name":"home","route":"/","guarded":false}])
        );
        assert!(review(&one, 0, json!({"kind":"site","site":null})).is_err());
        assert!(review(&project, 2, json!({"kind":"route","route":"/moved"})).is_err());
        assert!(review(&project, 2, json!({"kind":"remove"})).is_err());
        assert_eq!(fs::read(&file).unwrap(), after);
    }

    #[test]
    fn protected_navigation_needs_the_current_provider_and_an_unchanged_review() {
        let (_dir, file) = fixture();
        let auth = file.with_file_name("policy.py");
        let before = PAGES
            .replace("import hug", "import hug\nfrom policy import member")
            .replace(
                "@hug.page(\"/archive\")\ndef archive():",
                "@hug.page(\"/archive\", provide={'_actor':member})\ndef archive(*, _actor):",
            );
        fs::write(&file, &before).unwrap();
        fs::write(&auth, AUTH).unwrap();
        let project = Project::file(&file).unwrap();
        let opened = project.open_target(1).unwrap();
        assert_eq!(
            opened["site_routes"][1],
            json!({"name":"archive","route":"/archive","guarded":true})
        );
        let proposal = review(&project, 1, navigation()).unwrap();
        assert!(proposal["review"]
            .to_string()
            .contains("visible to all visitors"));
        let commit = |target: usize| {
            project.manage(
                target,
                &revision(&project, target),
                serde_json::from_value(navigation()).unwrap(),
                Mode::Save,
                Some(proposal["digest"].as_str().unwrap().into()),
                true,
            )
        };
        assert!(commit(2).is_err());
        fs::write(&auth, format!("{AUTH}# policy changed\n")).unwrap();
        assert!(commit(1).is_err());
        fs::write(&auth, AUTH.replace("member(request)", "member(actor)")).unwrap();
        assert!(review(&project, 1, navigation()).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), before);
        fs::write(&auth, AUTH).unwrap();
        let saved = change(&project, 2, navigation());
        let current = project.open_target(2).unwrap();
        assert_eq!(current["actor"]["name"], "member");
        assert!(current["html"].as_str().unwrap().contains("Start"));
        assert_eq!(fs::read_to_string(&auth).unwrap(), AUTH);
        reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), before);
        change(&project, 1, navigation());
        let clear = change(&project, 1, json!({"kind":"site","site":null}));
        let restore = project
            .reverse(clear["reverse"].as_str().unwrap(), None, false)
            .unwrap();
        assert!(restore["review"]
            .to_string()
            .contains("every visitor can see the link to /archive"));
        assert!(!restore.to_string().contains("private-canary"));
        reverse(&project, &clear);
    }

    #[test]
    fn saved_layout_returns_only_launch_visible_pages_and_refreshes_the_repair_baseline() {
        let (_dir, file) = fixture();
        fs::write(&file,format!("{WRITER}\n@hug.page('/archive')\ndef archive(): return hug.text('Private project page')\n")).unwrap();
        let action = file.with_file_name("posts.py");
        fs::write(&action, ORIGINAL).unwrap();
        let project = Project::one(&file, "home").unwrap();
        let runner = std::sync::Mutex::new(crate::run::Runner::new(&file));
        let request = |body| {
            project
                .handle(serde_json::from_value(body).unwrap(), &runner)
                .unwrap()
        };
        let initial = request(json!({"op":"open","target":0}));
        let mut draft = json!({
            "op":"layout","target":0,"revision":initial["revision"],"mode":"review",
            "edits":[{"op":"text","path":[0],"value":"New heading"}]
        });
        let reviewed = request(draft.clone());
        draft["digest"] = reviewed["digest"].clone();
        draft["mode"] = json!("save");
        let saved = request(draft);
        assert_eq!(
            initial["site_routes"],
            json!([{"name":"home","route":"/","guarded":false}])
        );
        assert_eq!(saved["site_routes"], initial["site_routes"]);
        assert_ne!(saved["revision"], initial["revision"]);
        fs::write(action, REVISED).unwrap();
        let reopened = request(json!({"op":"open","target":0}));
        assert_eq!(reopened["field_repairs"][0]["baseline"], saved["revision"]);
    }

    fn movement(path: &[usize], parent: &[usize], index: usize) -> Value {
        json!({"kind":"move_component","path":path,"parent":parent,"index":index})
    }

    #[test]
    fn movement_uses_original_group_paths_and_gaps_and_preserves_site_on_undo() {
        let (_dir, file) = fixture();
        let source = PAGES
            .replace("import hug", "import hug\nhug.site(font='mono')")
            .replace(
                r#"hug.heading("Home")"#,
                "hug.column(hug.text('A'), hug.row(hug.text('B'), hug.text('C')))",
            );
        fs::write(&file, &source).unwrap();
        let project = Project::one(&file, "home").unwrap();
        let op = movement(&[0], &[1], 1);
        let proposed = review(&project, 0, op.clone()).unwrap();
        assert_eq!(proposed["site"]["font"], "mono");
        let saved = change(&project, 0, op);
        let expected = source.replace(
            "hug.text('A'), hug.row(hug.text('B'), ",
            "hug.row(hug.text('B'), hug.text('A'), ",
        );
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
        let undone = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        reverse(&project, &undone);
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
    }

    #[test]
    fn guarded_move_retains_the_linked_writer_and_checks_external_provider_edits() {
        let (_dir, file) = fixture();
        let auth = file.with_file_name("policy.py");
        let source=BOARD.replace(
            "return hug.column(composer, hug.table(rows))",
            "feed = hug.table(rows, refresh_on=composer.success)\n    return hug.column(hug.row(composer, hug.text('A')), hug.row(hug.text('B'), feed))"
        ).replace('\n',"\r\n");
        fs::write(&file, &source).unwrap();
        let project = Project::one(&file, "home").unwrap();
        let op = movement(&[0, 0], &[1], 1);
        assert!(review(&project, 0, op.clone()).is_err());
        fs::write(&auth, AUTH).unwrap();
        let proposed = review(&project, 0, op.clone()).unwrap();
        assert_eq!(proposed["actor"]["name"], "member");
        let group = &proposed["page"]["root"]["children"][1]["children"];
        assert_eq!(group[1]["binding"], "composer");
        assert_eq!(
            group[2]["properties"]["refresh_on"]["value"],
            "composer.success"
        );
        assert!(!proposed.to_string().contains("private-canary"));
        fs::write(&auth, format!("{AUTH}# changed\n")).unwrap();
        assert!(project
            .manage(
                0,
                &revision(&project, 0),
                serde_json::from_value(op.clone()).unwrap(),
                Mode::Save,
                Some(proposed["digest"].as_str().unwrap().into()),
                true
            )
            .is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        let saved = change(&project, 0, op);
        let expected = source
            .replace("row(composer, ", "row(")
            .replace(", feed)", ", composer, feed)");
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
        reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
    }

    #[test]
    fn refuse_movement_across_keyed_groups_or_to_invalid_and_unchanged_gaps() {
        let (_dir, file) = fixture();
        let source = PAGES.replace(
            r#"hug.heading("Home")"#,
            "hug.column(hug.row(hug.form(quote), hug.text('B'), key='left'), hug.text('C'))",
        );
        fs::write(&file, &source).unwrap();
        let project = Project::one(&file, "home").unwrap();
        for op in [
            movement(&[0, 0], &[], 1),
            movement(&[0], &[0], 1),
            movement(&[], &[], 0),
            movement(&[0, 0], &[0], 0),
            movement(&[0, 0], &[0], 1),
            movement(&[5], &[], 1),
            movement(&[1], &[], 7),
        ] {
            assert!(review(&project, 0, op.clone()).is_err(), "{op}");
            assert_eq!(fs::read_to_string(&file).unwrap(), source);
        }
    }

    fn key(path: &[usize], key: &str) -> Value {
        json!({"kind":"set_component_key","path":path,"key":key})
    }

    fn insert_again(index: usize, component: Value) -> Value {
        json!({"kind":"insert","index":index,"parent":[],"component":component,"repeat":true})
    }

    #[test]
    fn repeat_pins_the_existing_identity_only_after_explicit_review() {
        let (_dir, file) = fixture();
        let auth = file.with_file_name("policy.py");
        let source = BOARD
            .replace("table(rows)", "table(rows, refresh_on=composer.success)")
            .replace('\n', "\r\n");
        fs::write(&file, &source).unwrap();
        fs::write(&auth, AUTH).unwrap();
        let project = Project::file(&file).unwrap();
        let form = json!({"kind":"form","target":{"path":"app.py","name":"save"},
            "binding":"second","clear_on_success":[]});
        let op = insert_again(2, form);
        let mut plain = op.clone();
        plain.as_object_mut().unwrap().remove("repeat");
        assert!(review(&project, 2, plain.clone()).is_err());
        plain["repeat"] = json!(false);
        assert!(review(&project, 2, plain).is_err());
        let proposed = review(&project, 2, op.clone()).unwrap();
        assert_eq!(proposed["actor"]["name"], "member");
        let controls = &proposed["page"]["root"]["children"];
        assert_eq!(controls[0]["properties"]["key"]["value"], "save");
        assert_eq!(controls[0]["binding"], "composer");
        assert_eq!(
            controls[1]["properties"]["refresh_on"]["value"],
            "composer.success"
        );
        assert_eq!(controls[2]["binding"], "second");
        let second = controls[2]["properties"]["key"]["value"].as_str().unwrap();
        assert!(!second.is_empty() && second != "save");
        assert!(!proposed.to_string().contains("private-canary"));
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        let saved = change(&project, 2, op);
        let updated = fs::read_to_string(&file).unwrap();
        assert!(!updated.replace("\r\n", "").contains('\n'));
        assert_eq!(
            updated.split("    composer =").next(),
            source.split("    composer =").next()
        );
        let restored = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        reverse(&project, &restored);
        assert_eq!(fs::read_to_string(&file).unwrap(), updated);
        assert_eq!(fs::read_to_string(&auth).unwrap(), AUTH);
    }

    #[test]
    fn repeated_reader_chooses_a_free_key_and_respects_launch_scope() {
        let (_dir, file) = fixture();
        let source = r#"import hug

def rows():
    return []

@hug.page("/")
def home():
    return hug.column(hug.table(rows, key="rows_1"), hug.table(rows, key="rows_2"))
"#;
        fs::write(&file, source).unwrap();
        let table = json!({"kind":"table","target":{"path":"app.py","name":"rows"},
            "columns":["text"],"page_size":3});
        let op = insert_again(2, table);
        let one = Project::one(&file, "home").unwrap();
        assert!(review(&one, 0, op.clone()).is_err());
        let project = Project::file(&file).unwrap();
        let mut ordinary = op.clone();
        ordinary.as_object_mut().unwrap().remove("repeat");
        let checked = review(&project, 1, ordinary.clone()).unwrap();
        let tables = &checked["page"]["root"]["children"];
        for i in 0..3 {
            assert_eq!(tables[i]["target"], "rows");
            assert_eq!(
                tables[i]["properties"]["key"]["value"],
                format!("rows_{}", i + 1)
            );
        }
        let saved = change(&project, 1, ordinary);
        assert_eq!(
            fs::read_to_string(&file)
                .unwrap()
                .matches("def rows(")
                .count(),
            1
        );
        reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
    }

    #[test]
    fn explicit_component_key_preserves_connections_and_rejects_collisions_or_provider_drift() {
        let (_dir, file) = fixture();
        let auth = file.with_file_name("policy.py");
        let source = BOARD.replace(
            "table(rows)",
            "table(rows, key='feed', refresh_on=composer.success)",
        );
        fs::write(&file, &source).unwrap();
        let project = Project::one(&file, "home").unwrap();
        let op = key(&[0], "editor");
        assert!(review(&project, 0, op.clone()).is_err());
        fs::write(&auth, AUTH).unwrap();
        for bad in [
            key(&[0], ""),
            key(&[0], "a.b"),
            key(&[0], "feed"),
            key(&[9], "missing"),
        ] {
            assert!(review(&project, 0, bad).is_err());
        }
        let checked = review(&project, 0, op.clone()).unwrap();
        assert!(checked["review"].to_string().contains("feedback"));
        let table = review(&project, 0, key(&[1], "archive")).unwrap();
        assert!(table["review"].to_string().contains("cursor.feed"));
        assert!(review(&project, 0, key(&[1], "feed")).is_err());
        let body = &checked["page"]["root"]["children"];
        assert_eq!(body[0]["properties"]["key"]["value"], "editor");
        assert_eq!(body[0]["binding"], "composer");
        assert_eq!(
            body[1]["properties"]["refresh_on"]["value"],
            "composer.success"
        );
        fs::write(&auth, format!("{AUTH}# external\n")).unwrap();
        assert!(project
            .manage(
                0,
                &revision(&project, 0),
                serde_json::from_value(op.clone()).unwrap(),
                Mode::Save,
                Some(checked["digest"].as_str().unwrap().into()),
                true
            )
            .is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        let saved = change(&project, 0, op);
        let updated = fs::read_to_string(&file).unwrap();
        assert!(updated.contains("key='feed', refresh_on=composer.success"));
        let undo = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        reverse(&project, &undo);
        assert_eq!(fs::read_to_string(&file).unwrap(), updated);
    }

    #[test]
    fn repeat_refuses_a_same_named_function_from_another_visible_module() {
        let (_dir, file) = fixture();
        let source = "import hug
from posts import send

@hug.page('/')
def home():
    first = hug.form(send)
    return first
";
        fs::write(&file, source).unwrap();
        for path in ["posts.py", "replica.py"] {
            fs::write(file.with_file_name(path), ORIGINAL).unwrap();
        }
        let project = Project::discover(file.parent().unwrap()).unwrap();
        let insert = |path| {
            insert_again(
                1,
                json!({
                    "kind":"form","target":{"path":path,"name":"send"},
                    "binding":"second","clear_on_success":[]
                }),
            )
        };
        assert!(review(&project, 0, insert("replica.py")).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        let saved = change(&project, 0, insert("posts.py"));
        let after = fs::read_to_string(&file).unwrap();
        assert_eq!(after.matches("from posts import send").count(), 1);
        assert!(!after.contains("replica"));
        reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
    }

    #[test]
    fn reject_unknown_or_ambiguous_page_ownership_before_review() {
        let (_dir, file) = fixture();
        let computed = BOARD.replace(r#"{"_actor": member}"#, "settings('private-canary')");
        // A valid sibling destination must not let an unresolved selection
        // write global settings, even when that menu has no links.
        let extra = "\n@hug.page('/other')\ndef other(): return hug.heading('Other')\n";
        for source in [
            computed + extra,
            BOARD.to_owned() + extra,
            PAGES.replace("@hug.page(\"/\")", "@hug.page('/two')\n@hug.page('/')"),
            PAGES.replace(
                "@hug.page(\"/\")",
                "@hug.page('/', template='private-canary')",
            ),
            PAGES.replace(
                "hug.heading(\"Home\")",
                "hug.column(hug.text('Hello'), computed('private-canary'))",
            ),
        ] {
            fs::write(&file, &source).unwrap();
            let project = Project::one(&file, "home").unwrap();
            for op in [
                json!({"kind":"site","site":{"font":"mono"}}),
                json!({"kind":"route","route":"/next"}),
            ] {
                let error = review(&project, 0, op).unwrap_err();
                assert!(!error.contains("private-canary"));
                assert_eq!(fs::read_to_string(&file).unwrap(), source);
            }
        }
    }

    #[test]
    fn route_changes_preserve_verified_existing_providers_and_ordinary_module_setup() {
        let (_dir, file) = fixture();
        for source in [
            BOARD.replace(
                "from policy import member",
                "def member(request):\n    raise PermissionError('private-canary')",
            ),
            BOARD.replace(
                "from policy import member",
                "def member(request) -> str:\n    raise PermissionError('private-canary')",
            ),
            PAGES.replace("import hug", "VERSION = 3\nimport hug"),
        ] {
            fs::write(&file, &source).unwrap();
            let project = Project::one(&file, "home").unwrap();
            let op = json!({"kind":"route","route":"/next"});
            let proposed = review(&project, 0, op.clone()).unwrap();
            assert!(!proposed.to_string().contains("private-canary"));
            let saved = change(&project, 0, op);
            assert_eq!(
                fs::read_to_string(&file).unwrap(),
                source.replace("\"/\"", "\"/next\"")
            );
            reverse(&project, &saved);
            assert_eq!(fs::read_to_string(&file).unwrap(), source);
        }
    }

    const SECTIONS: &str = r#"import hug

def intro():
    return hug.row(hug.heading("News"), hug.text("Check <sources> today."))

@hug.page("/")
def home():
    return hug.column(hug.text("Latest"))

@hug.page("/notes")
def notes():
    return hug.column(intro(), hug.text("Archive"))
"#;

    fn section(name: &str) -> Value {
        json!({"kind":"insert_section","section":name,"parent":[], "index":1})
    }

    #[test]
    fn a_checked_section_renders_only_where_used_and_keeps_a_single_definition() {
        let (_dir, file) = fixture();
        let source = SECTIONS
            .replace(
                "import hug",
                "import hug\nhug.site(navigation=[('News desk', '/')], font='mono')",
            )
            .replace('\n', "\r\n");
        fs::write(&file, &source).unwrap();
        let project = Project::file(&file).unwrap();
        let opened = project.open_target(1).unwrap();
        assert_eq!(opened["sections"][0]["name"], "intro");
        assert_eq!(opened["sections"][0]["uses"][0]["page"], "notes");
        let content = "Check &lt;sources&gt; today.";
        assert!(!opened["html"].as_str().unwrap().contains(content));
        let op = section("intro");
        let reviewed = review(&project, 1, op.clone()).unwrap();
        let html = reviewed["html"].as_str().unwrap();
        assert!(html.contains(content) && html.contains("News desk"));
        assert!(reviewed["diff"].as_str().unwrap().contains("intro()"));
        assert!(!reviewed["diff"]
            .as_str()
            .unwrap()
            .contains("Check <sources>"));
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        let saved = change(&project, 1, op);
        let after = fs::read_to_string(&file).unwrap();
        assert_eq!(after.matches("def intro():").count(), 1);
        assert_eq!(after.matches("Check <sources>").count(), 1);
        assert_eq!(after.matches("intro()").count(), 3);
        assert!(!after.replace("\r\n", "").contains('\n'));
        let opened = project.open_target(1).unwrap();
        assert_eq!(opened["sections"][0]["uses"].as_array().unwrap().len(), 2);
        assert_eq!(opened["html"], reviewed["html"]);
        let undo = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        let redo = project
            .reverse(undo["reverse"].as_str().unwrap(), None, false)
            .unwrap();
        assert_eq!(redo["html"], reviewed["html"]);
        reverse(&project, &undo);
        assert_eq!(fs::read_to_string(&file).unwrap(), after);
    }

    #[test]
    fn declaring_a_helper_does_not_expand_restricted_launches_or_past_review() {
        let (_dir, file) = fixture();
        fs::write(&file, SECTIONS).unwrap();
        let selected = Project::one(&file, "home").unwrap();
        let opened = selected.open_target(0).unwrap().to_string();
        for hidden in ["intro", "sources", "notes"] {
            assert!(!opened.contains(hidden), "{hidden}");
        }
        assert!(review(&selected, 0, section("intro")).is_err());
        // Existing calls still render their checked, visitor-facing text.
        // No section choices or usage list from other pages are available.
        let linked = Project::one(&file, "notes").unwrap();
        let notes = linked.open_target(0).unwrap();
        assert!(notes["html"]
            .as_str()
            .unwrap()
            .contains("Check &lt;sources&gt;"));
        assert!(notes["sections"].as_array().is_none_or(Vec::is_empty));
        assert!(review(&linked, 0, section("intro")).is_err());
        let project = Project::file(&file).unwrap();
        let reviewed = review(&project, 1, section("intro")).unwrap();
        let revised = SECTIONS.replace("Check <sources>", "Unreviewed");
        fs::write(&file, &revised).unwrap();
        assert!(project
            .manage(
                1,
                &revision(&project, 1),
                serde_json::from_value(section("intro")).unwrap(),
                Mode::Save,
                Some(reviewed["digest"].as_str().unwrap().into()),
                true
            )
            .is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), revised);
        let saved = change(&project, 1, section("intro"));
        let changed = fs::read_to_string(&file)
            .unwrap()
            .replace("Unreviewed", "Latest change");
        fs::write(&file, &changed).unwrap();
        assert!(project
            .reverse(saved["reverse"].as_str().unwrap(), None, false)
            .is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), changed);
    }

    #[test]
    fn unresolved_calls_and_unverified_or_private_helpers_do_not_grant_insertions() {
        let (_dir, file) = fixture();
        let prefix = SECTIONS.split("@hug.page(\"/notes\")").next().unwrap();
        for (name, source) in [
            (
                "intro",
                prefix.replace(
                    "return hug.row",
                    "send('private-canary')\n    return hug.row",
                ),
            ),
            (
                "intro",
                prefix.replace(
                    "hug.text(\"Latest\")",
                    "hug.text(\"Latest\"), computed('private-canary')",
                ),
            ),
            ("intro", prefix.replace("intro():", "intro(actor):")),
            ("intro", prefix.replace("def intro", "@outer\ndef intro")),
            ("intro", prefix.replace("def intro", "async def intro")),
            ("_intro", prefix.replace("def intro", "def _intro")),
            (
                "intro",
                prefix.replace("def intro", "__all__ = ['home']\n\ndef intro"),
            ),
        ] {
            fs::write(&file, &source).unwrap();
            let project = Project::file(&file).unwrap();
            let index = project
                .targets
                .lock()
                .unwrap()
                .iter()
                .position(|t| t.name == "home")
                .unwrap();
            let opened = project.open_target(index).unwrap();
            assert!(!opened.to_string().contains("private-canary"));
            assert!(review(&project, index, section(name)).is_err(), "{source}");
            assert_eq!(fs::read_to_string(&file).unwrap(), source);
        }
    }

    #[test]
    fn guarded_section_requires_the_current_provider_and_preserves_event_links() {
        let (_dir, file) = fixture();
        let source = BOARD
            .replace(
                "def save",
                "def intro():\n    return hug.text('Today only')\n\ndef save",
            )
            .replace("table(rows)", "table(rows, refresh_on=composer.success)");
        fs::write(&file, &source).unwrap();
        let project = Project::file(&file).unwrap();
        let op = section("intro");
        assert!(review(&project, 3, op.clone()).is_err());
        let auth = file.with_file_name("policy.py");
        fs::write(&auth, AUTH).unwrap();
        let review = review(&project, 3, op.clone()).unwrap();
        assert_eq!(review["actor"]["name"], "member");
        assert!(review["html"].as_str().unwrap().contains("Today only"));
        assert!(!review.to_string().contains("private-canary"));
        let saved = change(&project, 3, op);
        let after = fs::read_to_string(&file).unwrap();
        assert!(after.contains("hug.table(rows, refresh_on=composer.success)"));
        assert!(after.contains("composer = hug.form(save)"));
        assert_eq!(fs::read_to_string(&auth).unwrap(), AUTH);
        reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
    }

    #[test]
    fn new_helpers_and_uses_wait_for_an_explicit_reopen_of_the_project() {
        let (_dir, file) = fixture();
        fs::write(&file, SECTIONS).unwrap();
        let project = Project::file(&file).unwrap();
        let revised = format!("{SECTIONS}\ndef later(): return hug.text('private-canary')\n\n@hug.page('/extra')\ndef extra(): return hug.column(intro())\n");
        fs::write(&file, &revised).unwrap();
        let current = project.open_target(1).unwrap();
        let listed = current["sections"].as_array().unwrap();
        assert_eq!(listed.len(), 1);
        assert_eq!(listed[0]["name"], "intro");
        assert_eq!(listed[0]["uses"].as_array().unwrap().len(), 1);
        assert_eq!(listed[0]["uses"][0]["page"], "notes");
        assert_eq!(listed[0]["partial"], true);
        assert!(review(&project, 2, wording()).is_err());
        assert!(!current.to_string().contains("private-canary"));
        assert!(review(&project, 1, section("later")).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), revised);
        let reopened = Project::file(&file).unwrap();
        let listing = reopened.open_target(1).unwrap();
        assert_eq!(listing["sections"].as_array().unwrap().len(), 2);
        assert_eq!(listing["sections"][0]["uses"].as_array().unwrap().len(), 2);
        assert!(review(&reopened, 1, section("later")).is_ok());
    }

    fn wording() -> Value {
        json!({"kind":"set_section_text","section":"intro","path":[1],"value":"Updated <content>"})
    }

    #[test]
    fn shared_text_requires_every_affected_page_and_approval_from_the_selected_one() {
        let (_dir, file) = fixture();
        let auth = file.with_file_name("policy.py");
        fs::write(&auth, AUTH).unwrap();
        let source = SECTIONS
            .replace("import hug","import hug\nfrom policy import member\nhug.site(navigation=[('News desk', '/')], font='mono')")
            .replace("hug.text(\"Latest\")","intro(), intro()")
            .replace("@hug.page(\"/notes\")\ndef notes():", "@hug.page('/notes', provide={'_actor': member})\ndef notes(*, _actor):");
        fs::write(&file, &source).unwrap();
        let project = Project::file(&file).unwrap();
        let op = wording();
        let public = review(&project, 1, op.clone()).unwrap();
        let guarded = review(&project, 2, op.clone()).unwrap();
        assert_ne!(public["digest"], guarded["digest"]);
        assert_eq!(public["affected"].as_array().unwrap().len(), 1);
        assert_eq!(guarded["affected"].as_array().unwrap().len(), 1);
        assert_eq!(public["affected"][0]["name"], "notes");
        assert_eq!(public["affected"][0]["html"], guarded["html"]);
        for key in ["page", "sections", "guarded", "site"] {
            assert_eq!(public["affected"][0][key], guarded[key]);
        }
        assert_eq!(guarded["guarded"], true);
        assert_eq!(guarded["sections"][0]["uses"].as_array().unwrap().len(), 1);
        assert_eq!(public["sections"][0]["uses"].as_array().unwrap().len(), 2);
        assert_eq!(
            public["sections"][0]["root"]["children"][1]["properties"]["text"]["value"],
            "Updated <content>"
        );
        assert_eq!(guarded["affected"][0]["name"], "home");
        assert_eq!(guarded["affected"][0]["html"], public["html"]);
        assert_eq!(guarded["actor"]["name"], "member");
        for proposed in [&public, &guarded] {
            let html = proposed["html"].as_str().unwrap();
            assert!(html.contains("Updated &lt;content&gt;") && html.contains("News desk"));
            assert!(!proposed.to_string().contains("private-canary"));
        }
        assert!(project
            .manage(
                1,
                &revision(&project, 1),
                serde_json::from_value(op.clone()).unwrap(),
                Mode::Save,
                Some(guarded["digest"].as_str().unwrap().into()),
                true
            )
            .is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        let saved = change(&project, 2, op);
        let after = source.replace("Check <sources> today.", "Updated <content>");
        assert_eq!(fs::read_to_string(&file).unwrap(), after);
        let undo = project
            .reverse(saved["reverse"].as_str().unwrap(), None, false)
            .unwrap();
        assert_eq!(undo["actor"]["name"], "member");
        assert_eq!(undo["affected"][0]["name"], "home");
        assert!(undo["affected"][0]["html"]
            .as_str()
            .unwrap()
            .contains("Check &lt;sources&gt;"));
        let restored = reverse(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        reverse(&project, &restored);
        assert_eq!(fs::read_to_string(&file).unwrap(), after);
        assert_eq!(fs::read_to_string(&auth).unwrap(), AUTH);
    }

    #[test]
    fn shared_wording_respects_existing_use_and_refuses_unresolved_consumers() {
        let (_dir, file) = fixture();
        fs::write(&file, SECTIONS).unwrap();
        let project = Project::file(&file).unwrap();
        assert!(review(&project, 1, wording()).is_err());
        assert!(review(&Project::one(&file, "notes").unwrap(), 0, wording()).is_err());
        let sibling = file.with_file_name("consumer.py");
        fs::write(&sibling, "from app import intro\n").unwrap();
        assert!(review(&project, 2, wording()).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), SECTIONS);
    }

    #[test]
    fn refuse_a_shared_review_when_combined_previews_are_too_large() {
        let (_dir, file) = fixture();
        let calls = vec!["intro()"; 52].join(", ");
        let source = SECTIONS
            .replace("hug.text(\"Latest\")", &calls)
            .replace("intro(), hug.text(\"Archive\")", &calls);
        fs::write(&file, &source).unwrap();
        let project = Project::file(&file).unwrap();
        let mut op = wording();
        op["value"] = json!("<".repeat(48 * 1024));
        let message = review(&project, 1, op).unwrap_err();
        assert!(message.contains("16 MiB"), "{message}");
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
    }
}
