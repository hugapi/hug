//! A blank canvas can create one missing module. Only Hug emits Python.
//! A subsequent implementation or a new consumer retires the old undo.
use super::{
    signature::{self, Signature},
    Project, STALE,
};
use crate::{
    pages::Mode,
    storage::Snapshot,
    transaction::{Change, Dependency, Transaction},
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{collections::BTreeSet, fs, path::Path, sync::atomic::Ordering};

const NAME: &str =
    "Choose a new public Python module directly inside the project, such as actions.py.";
const OCCUPIED: &str =
    "A module, package or companion already uses this name. Choose an unused name.";
const IMPORT: &str =
    "Another module imports this name. Review the import in Python before changing the project.";
const REVIEW: &str = "Review and acknowledge the exact change to the unfinished function.";
const UNFINISHED: &str = "The function raises NotImplementedError until you implement it. Review its inputs, return type and defaults.";

pub(super) struct Reversal {
    signature: Signature,
    target: usize,
    redo: bool,
    token: String,
    expected: String,
    reviewed: Option<String>,
}

fn token() -> Result<String, String> {
    let mut bytes = [0; 16];
    getrandom::fill(&mut bytes).map_err(|_| REVIEW)?;
    Ok(format!("stub-{:032x}", u128::from_be_bytes(bytes)))
}

fn module(path: &str) -> Result<&str, String> {
    let stem = path.strip_suffix(".py").ok_or(NAME)?;
    if !stem.as_bytes().first().is_some_and(u8::is_ascii_alphabetic)
        || !stem
            .bytes()
            .all(|ch| ch.is_ascii_alphanumeric() || ch == b'_')
        || matches!(
            stem.to_ascii_lowercase().as_str(),
            "hug" | "hug_designer" | "builtins" | "sitecustomize" | "usercustomize"
        )
    {
        return Err(NAME.into());
    }
    // Check import syntax, including reserved words, using Hug's source parser.
    let imports = hug_source::local_imports(&format!("import {stem}"), Path::new("check.py"))?;
    if !imports.iter().any(|item| item == Path::new(path)) {
        return Err(NAME.into());
    }
    Ok(stem)
}

// Include the current sibling set even when the generated function itself
// has no imports. An undo must not strand a newly connected form or caller.
fn dependencies(root: &Path, path: &str, removing: bool) -> Result<Vec<Dependency>, String> {
    let stem = module(path)?;
    let side = format!("{stem}.hug.toml");
    let prefix = format!("{}.", stem.to_ascii_lowercase());
    let mut siblings = BTreeSet::new();
    for entry in fs::read_dir(root).map_err(|_| STALE)? {
        let item = entry.map_err(|_| STALE)?;
        let name = item.file_name();
        let file = name.to_string_lossy();
        if removing && file == path {
            continue;
        }
        if ["hug", "hug.py", "__init__.py", stem, path, &side]
            .iter()
            .any(|key| file.eq_ignore_ascii_case(key))
        {
            return Err(OCCUPIED.into());
        }
        let folded = file.to_ascii_lowercase();
        if folded.starts_with(&prefix)
            && [".pyc", ".pyd", ".pyi", ".so"]
                .iter()
                .any(|ext| folded.ends_with(ext))
        {
            return Err(OCCUPIED.into());
        }
        if folded.ends_with(".py") {
            siblings.insert(name);
        }
    }
    let mut deps = Vec::new();
    let mut remaining = 16 * 1024 * 1024u64;
    for sibling in siblings {
        let file = root.join(&sibling);
        let meta = fs::symlink_metadata(&file).map_err(|_| STALE)?;
        if !meta.is_file() {
            return Err(STALE.into());
        }
        remaining = remaining
            .checked_sub(meta.len())
            .ok_or("Use a smaller project for import checks.")?;
        let snapshot = Snapshot::read(&file)?;
        let source = snapshot.source_bytes()?;
        let text =
            std::str::from_utf8(&source).map_err(|_| "Check sibling Python file encodings.")?;
        let relative = Path::new(&sibling);
        if hug_source::local_imports(text, relative)?
            .iter()
            .any(|item| {
                item.to_str()
                    .is_some_and(|name| name.eq_ignore_ascii_case(path))
            })
        {
            return Err(IMPORT.into());
        }
        deps.push((
            relative.with_extension("hug.toml"),
            snapshot.companion_bytes(),
        ));
        deps.push((relative.to_owned(), Some(source)));
    }
    Ok(deps)
}

fn proposal(
    root: &Path,
    signature: &Signature,
    removing: bool,
) -> Result<(Transaction, Value), String> {
    let path = &signature.path;
    let deps = dependencies(root, path, removing)?;
    let stub = signature::generate(signature)?;
    if stub.source.starts_with("from typing import ")
        && (path.eq_ignore_ascii_case("typing.py")
            || fs::read_dir(root).map_err(|_| STALE)?.any(|entry| {
                entry
                    .map(|item| {
                        let key = item.file_name().to_string_lossy().to_ascii_lowercase();
                        key == "typing" || key.starts_with("typing.")
                    })
                    .unwrap_or(true)
            }))
    {
        return Err("Rename the local typing module before importing Literal.".into());
    }
    let mut response = signature::describe(signature, &stub)?;
    let (before, after) = if removing {
        (Some(stub.source.into_bytes()), None)
    } else {
        (None, Some(stub.source.into_bytes()))
    };
    let tx = Transaction::prepare(
        root,
        vec![Change {
            path: path.into(),
            before,
            after,
        }],
        deps,
    )?;
    response["settings"] = json!(path);
    Ok((tx, response))
}

fn review(
    response: &mut Value,
    tx: &Transaction,
    removing: bool,
    digest: &str,
) -> Result<(), String> {
    let [edit] = tx.changes() else {
        return Err(STALE.into());
    };
    let path = edit.path.to_str().ok_or(STALE)?;
    let body = response["source"].as_str().ok_or(STALE)?;
    let (from, to, old, new) = if removing {
        (path, "/dev/null", body, "")
    } else {
        ("/dev/null", path, "", body)
    };
    let diff = similar::TextDiff::from_lines(old, new)
        .unified_diff()
        .header(from, to)
        .to_string();
    response["diff"] = json!(diff);
    response["digest"] = json!(digest);
    response["review"] = json!([if removing {
        "Remove the complete, unchanged module. Check for callers, including dynamic imports and uses outside this project."
    } else {
        UNFINISHED
    }]);
    if removing {
        response["html"] = Value::Null;
    }
    Ok(())
}

impl Project {
    pub fn stub(
        &self,
        signature: Signature,
        mode: Mode,
        digest: Option<String>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        let (tx, mut response) = proposal(&self.root, &signature, false)?;
        if matches!(mode, Mode::Preview) {
            return Ok(response);
        }
        if matches!(mode, Mode::Review) {
            review(&mut response, &tx, false, tx.digest())?;
            return Ok(response);
        }
        if !acknowledged || digest.as_deref() != Some(tx.digest()) {
            return Err(REVIEW.into());
        }
        let token = token()?;
        let mut slot = self.stub_reversal.lock().map_err(|_| STALE)?;
        let inverse = tx.commit()?;
        let source = self.root.join(&signature.path);
        let mut saved = self.refresh_module(&source, Some(&signature.name))?;
        let target = saved["target"].as_u64().ok_or(STALE)? as usize;
        saved["reverse"] = json!(token);
        saved["redo"] = json!(false);
        saved["body_line"] = response["body_line"].take();
        *slot = Some(Reversal {
            signature,
            target,
            redo: false,
            token,
            expected: inverse.digest().to_owned(),
            reviewed: None,
        });
        Ok(saved)
    }

    pub fn reverse_stub(
        &self,
        key: &str,
        digest: Option<String>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        let mut slot = self.stub_reversal.lock().map_err(|_| STALE)?;
        let entry = slot
            .as_mut()
            .filter(|state| state.token == key)
            .ok_or(STALE)?;
        let removing = !entry.redo;
        let (tx, mut response) = proposal(&self.root, &entry.signature, removing)?;
        if tx.digest() != entry.expected {
            return Err(STALE.into());
        }
        let Some(digest) = digest else {
            let id = format!(
                "{:x}",
                Sha256::new()
                    .chain_update(token()?)
                    .chain_update(tx.digest())
                    .finalize()
            );
            review(&mut response, &tx, removing, &id)?;
            response["redo"] = json!(entry.redo);
            entry.reviewed = Some(id);
            return Ok(response);
        };
        if !acknowledged || entry.reviewed.as_ref() != Some(&digest) {
            return Err(REVIEW.into());
        }
        let next = token()?;
        let target = self
            .targets
            .lock()
            .map_err(|_| STALE)?
            .get(entry.target)
            .cloned()
            .ok_or(STALE)?;
        if target.source != self.root.join(&entry.signature.path)
            || target.name != entry.signature.name
        {
            return Err(STALE.into());
        }
        entry.reviewed = None;
        let inverse = tx.commit()?;
        target.removed.store(removing, Ordering::Relaxed);
        entry.expected = inverse.digest().to_owned();
        entry.redo = removing;
        entry.token = next;
        Ok(
            json!({"target":(!removing).then_some(entry.target),"reverse":entry.token,"redo":entry.redo}),
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use tempfile::TempDir;

    const SOURCE:&str="def calculate_shipping(\n    *,\n    weight: float,\n    international: bool = False,\n) -> float:\n    raise NotImplementedError\n";

    fn signature(path: &str) -> Signature {
        serde_json::from_value(json!({
            "path":path,"name":"calculate_shipping","result":"float","fields":[
                {"name":"weight","kind":"float","nullable":false,"initial":{"kind":"required"}},
                {"name":"international","kind":"bool","nullable":false,"initial":{"kind":"value","value":"false"}}
            ]
        })).unwrap()
    }

    fn empty() -> (TempDir, Project) {
        let dir = tempfile::tempdir().unwrap();
        let project = Project::discover(dir.path()).unwrap();
        (dir, project)
    }

    fn review(project: &Project) -> String {
        let draft = project
            .stub(signature("actions.py"), Mode::Preview, None, false)
            .unwrap();
        let review = project
            .stub(signature("actions.py"), Mode::Review, None, false)
            .unwrap();
        assert_eq!(draft["source"], SOURCE);
        assert_eq!(draft["html"], review["html"]);
        assert_eq!(review["body_line"], 6);
        assert!(review["diff"]
            .as_str()
            .unwrap()
            .contains("+    raise NotImplementedError"));
        assert!(!project.root.join("actions.py").exists());
        review["digest"].as_str().unwrap().to_owned()
    }

    fn save(project: &Project) -> Value {
        let digest = review(project);
        assert!(project
            .stub(
                signature("actions.py"),
                Mode::Save,
                Some(digest.clone()),
                false
            )
            .is_err());
        assert!(project
            .stub(
                signature("different.py"),
                Mode::Save,
                Some(digest.clone()),
                true
            )
            .is_err());
        let saved = project
            .stub(signature("actions.py"), Mode::Save, Some(digest), true)
            .unwrap();
        assert_eq!(
            fs::read_to_string(project.root.join("actions.py")).unwrap(),
            SOURCE
        );
        assert!(!project.root.join("different.py").exists());
        saved
    }

    #[test]
    fn review_create_undo_and_redo_preserve_one_slot_and_exact_bytes() {
        let (_dir, project) = empty();
        let saved = save(&project);
        assert_eq!(saved["target"], 0);
        assert_eq!(saved["body_line"], 6);
        let mut key = saved["reverse"].as_str().unwrap().to_owned();
        for removing in [true, false] {
            assert!(key.starts_with("stub-"));
            let draft = project.reverse_stub(&key, None, false).unwrap();
            assert_eq!(draft["redo"], !removing);
            assert_eq!(draft["html"].is_null(), removing);
            let digest = draft["digest"].as_str().unwrap().to_owned();
            assert!(project
                .reverse_stub(&key, Some(digest.clone()), false)
                .is_err());
            assert!(project
                .reverse_stub(&key, Some("stale".into()), true)
                .is_err());
            let result = project.reverse_stub(&key, Some(digest), true).unwrap();
            assert_eq!(result["target"].is_null(), removing);
            assert!(project.reverse_stub(&key, None, false).is_err());
            assert_eq!(project.root.join("actions.py").exists(), !removing);
            assert_eq!(project.target(0).is_err(), removing);
            assert_eq!(project.targets.lock().unwrap().len(), 1);
            key = result["reverse"].as_str().unwrap().to_owned();
        }
        assert_eq!(project.target(0).unwrap().name, "calculate_shipping");
        assert_eq!(
            fs::read_to_string(project.root.join("actions.py")).unwrap(),
            SOURCE
        );
    }

    #[test]
    fn implemented_body_new_consumer_or_companion_refuses_undo() {
        for (path, contents) in [
            (
                "actions.py",
                "def calculate_shipping(weight): return weight * 2\n",
            ),
            ("consumer.py", "from actions import calculate_shipping\n"),
            (
                "actions.hug.toml",
                "[calculate_shipping]\nbutton='Get quote'\n",
            ),
            ("new.py", "def another(): pass\n"),
        ] {
            let (_dir, project) = empty();
            let saved = save(&project);
            let key = saved["reverse"].as_str().unwrap();
            let review = project.reverse_stub(key, None, false).unwrap();
            fs::write(project.root.join(path), contents).unwrap();
            let digest = review["digest"].as_str().unwrap().to_owned();
            assert!(project.reverse_stub(key, Some(digest), true).is_err());
            assert_eq!(
                fs::read_to_string(project.root.join(path)).unwrap(),
                contents
            );
            assert!(project.root.join("actions.py").exists());
            assert!(project.target(0).is_ok());
        }
    }

    #[test]
    fn deny_collisions_and_cross_file_changes_including_before_initial_save() {
        for path in [
            "actions.py",
            "ACTIONS.PY",
            "actions.hug.toml",
            "Actions",
            "actions.pyi",
            "actions.abi3.so",
            "hug",
            "hug.py",
            "__init__.py",
            "other.py",
        ] {
            let (_dir, project) = empty();
            let digest = review(&project);
            let target = project.root.join(path);
            if matches!(path, "Actions" | "hug") {
                fs::create_dir(&target).unwrap();
            } else {
                fs::write(&target, b"# original\n").unwrap();
            }
            assert!(
                project
                    .stub(signature("actions.py"), Mode::Save, Some(digest), true)
                    .is_err(),
                "{path}"
            );
            assert_eq!(fs::read_dir(&project.root).unwrap().count(), 1);
            if target.is_file() {
                assert_eq!(fs::read(&target).unwrap(), b"# original\n");
            }
        }
        let (_dir, project) = empty();
        fs::write(
            project.root.join("other.py"),
            "import actions\nraise RuntimeError('never import')\n",
        )
        .unwrap();
        assert!(project
            .stub(signature("actions.py"), Mode::Review, None, false)
            .is_err());
        assert!(!project.root.join("actions.py").exists());
    }

    #[test]
    fn reject_unsafe_module_names_before_publication() {
        let (_dir, project) = empty();
        for path in [
            "../a.py",
            "a/b.py",
            "a\\b.py",
            "a:b.py",
            ".py",
            "a.hug.toml",
            "_internal.py",
            "module.py.py",
            "2.py",
            "class.py",
            "con.py",
            "hug.py",
            "Hug_Designer.py",
            "sitecustomize.py",
            "usercustomize.py",
        ] {
            assert!(
                project
                    .stub(signature(path), Mode::Review, None, false)
                    .is_err(),
                "{path}"
            );
        }
        assert_eq!(fs::read_dir(&project.root).unwrap().count(), 0);
    }
}
