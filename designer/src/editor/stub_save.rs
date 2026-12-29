//! Create an unfinished function and, optionally, one new page that imports it.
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
use hug_author::{Component, Intent, Workspace};
use serde::Deserialize;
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

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Page {
    path: String,
    name: String,
    route: String,
    heading: String,
}

impl Page {
    fn plan(&self, signature: &Signature, source: &str) -> Result<hug_author::Proposal, String> {
        // Keep the binding distinct even if the page or action is called form.
        let binding = ["form", "entry", "submit_form"]
            .into_iter()
            .find(|n| *n != signature.name && *n != self.name)
            .ok_or(NAME)?;
        let intent = Intent::CreatePage {
            path: self.path.clone(),
            name: self.name.clone(),
            route: self.route.clone(),
            root: Component::Column {
                children: vec![
                    Component::Heading {
                        text: self.heading.clone(),
                        level: 1,
                    },
                    Component::Form {
                        target: hug_author::Target {
                            path: signature.path.clone(),
                            name: signature.name.clone(),
                        },
                        binding: binding.into(),
                        button: None,
                        clear_on_success: vec![],
                        focus_on_success: None,
                    },
                ],
            },
        };
        let workspace = Workspace::from([(signature.path.clone(), source.to_owned())]);
        hug_author::plan(&workspace, &intent).map_err(|e| e.join(" "))
    }
}

pub(super) struct Reversal {
    signature: Signature,
    page: Option<Page>,
    target: usize,
    page_target: Option<usize>,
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

pub(super) fn module(path: &str) -> Result<&str, String> {
    let stem = path.strip_suffix(".py").ok_or(NAME)?;
    if !stem.as_bytes().first().is_some_and(u8::is_ascii_alphabetic)
        || !stem
            .bytes()
            .all(|ch| ch.is_ascii_alphanumeric() || ch == b'_')
        || matches!(
            stem.to_ascii_lowercase().as_str(),
            "hug" | "hug_studio" | "hug_designer" | "builtins" | "sitecustomize" | "usercustomize"
        )
    {
        return Err(NAME.into());
    }
    // Check import syntax, including reserved words, using hug's source parser.
    let imports = hug_source::local_imports(&format!("import {stem}"), Path::new("check.py"))?;
    if !imports.iter().any(|item| item == Path::new(path)) {
        return Err(NAME.into());
    }
    Ok(stem)
}

// Existing page receipts bind selected sources and their companions only.
// Rescan incoming imports on every review and save, without retaining other
// sibling contents or adding them to the private record.
pub(super) fn check_page_module(root: &Path, path: &str, removing: bool) -> Result<(), String> {
    check_siblings(root, &[path], removing, |_| {})
}

// Check even a standalone module with no outgoing imports. Undo must not
// strand a newly connected form or caller.
pub(super) fn check_siblings(
    root: &Path,
    paths: &[&str],
    removing: bool,
    mut include: impl FnMut(Dependency),
) -> Result<(), String> {
    let mut stems = BTreeSet::new();
    for path in paths {
        if !stems.insert(module(path)?.to_ascii_lowercase()) {
            return Err(OCCUPIED.into());
        }
    }
    let mut siblings = BTreeSet::new();
    for entry in fs::read_dir(root).map_err(|_| STALE)? {
        let name = entry.map_err(|_| STALE)?.file_name();
        let file = name.to_string_lossy();
        if removing && paths.contains(&file.as_ref()) {
            continue;
        }
        let folded = file.to_ascii_lowercase();
        let (stem, ext) = folded.split_once('.').unwrap_or((&folded, ""));
        // Companion examples and interface fixtures attach by file name.
        // Never adopt one on creation or orphan one on undo, even when
        // its contents are invalid or the entry is a symlink.
        if stems.contains(stem)
            && ext
                .strip_suffix(".examples.json")
                .or_else(|| ext.strip_suffix(".hug.json"))
                .is_some_and(hug_render::public_identifier)
        {
            return Err(OCCUPIED.into());
        }
        if folded == "__init__.py"
            || ((stem == "hug" || stems.contains(stem))
                && (matches!(ext, "" | "py" | "hug.toml")
                    || matches!(ext.rsplit('.').next(), Some("pyc" | "pyd" | "pyi" | "so"))))
        {
            return Err(OCCUPIED.into());
        }
        if folded.ends_with(".py") {
            siblings.insert(name);
        }
    }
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
                    .is_some_and(|name| paths.iter().any(|path| name.eq_ignore_ascii_case(path)))
            })
        {
            return Err(IMPORT.into());
        }
        include((
            relative.with_extension("hug.toml"),
            snapshot.companion_bytes(),
        ));
        include((relative.to_owned(), Some(source)));
    }
    Ok(())
}

pub(super) fn check_typing(root: &Path, paths: &[&str]) -> Result<(), String> {
    if paths.iter().any(|p| p.eq_ignore_ascii_case("typing.py"))
        || fs::read_dir(root).map_err(|_| STALE)?.any(|entry| {
            entry
                .map(|item| {
                    let key = item.file_name().to_string_lossy().to_ascii_lowercase();
                    key == "typing" || key.starts_with("typing.")
                })
                .unwrap_or(true)
        })
    {
        return Err("Rename the local typing module before importing Literal.".into());
    }
    Ok(())
}

fn proposal(
    root: &Path,
    signature: &Signature,
    page: Option<&Page>,
    removing: bool,
) -> Result<(Transaction, Value), String> {
    let mut paths = vec![signature.path.as_str()];
    if let Some(page) = page {
        paths.push(&page.path);
    }
    let mut deps = Vec::new();
    check_siblings(root, &paths, removing, |input| deps.push(input))?;
    let stub = signature::generate(signature)?;
    if stub.source.starts_with("from typing import ") {
        check_typing(root, &paths)?;
    }
    let mut response = signature::describe(signature, &stub)?;
    response["settings"] = json!(signature.path);
    let mut changes = Vec::new();
    for path in &paths {
        // Fixed dependency order in both directions. A companion added to
        // either module invalidates the whole plan.
        deps.push((Path::new(path).with_extension("hug.toml"), None));
    }
    let mut change = |path: &str, source: String| {
        let data = Some(source.into_bytes());
        let (before, after) = if removing { (data, None) } else { (None, data) };
        changes.push(Change {
            path: path.into(),
            before,
            after,
        });
    };
    change(&signature.path, stub.source.clone());
    if let Some(entry) = page {
        let mut proposal = entry.plan(signature, &stub.source)?;
        let [layout] = proposal.pages.as_slice() else {
            return Err(REVIEW.into());
        };
        if proposal.files.len() != 1
            || layout.name != entry.name
            || layout.route.as_ref() != Some(&entry.route)
        {
            return Err(REVIEW.into());
        }
        let code = proposal.files.remove(&entry.path).ok_or(REVIEW)?;
        let mut review = vec![UNFINISHED.to_owned()];
        for (path, text) in [(&signature.path, &stub.source), (&entry.path, &code)] {
            for import in text
                .lines()
                .filter(|s| s.starts_with("import ") || s.starts_with("from "))
            {
                review.push(format!("{path} runs {import} when loaded."));
            }
        }
        review.append(&mut proposal.review);
        response["review"] = json!(review);
        response["page_file"] = json!(entry.path);
        response["page"] = crate::pages::page_model(layout);
        response["html"] = json!(hug_render::preview::page(layout));
        change(&entry.path, code);
    }
    if removing {
        changes.reverse();
    }
    Ok((Transaction::prepare(root, changes, deps)?, response))
}

fn review(
    response: &mut Value,
    tx: &Transaction,
    removing: bool,
    digest: &str,
) -> Result<(), String> {
    let mut files = Vec::new();
    let mut combined = String::new();
    for edit in tx.changes() {
        let path = edit.path.to_str().ok_or(STALE)?;
        let body = std::str::from_utf8(edit.before.as_ref().or(edit.after.as_ref()).ok_or(STALE)?)
            .map_err(|_| STALE)?;
        let (from, to, old, new) = if removing {
            (path, "/dev/null", body, "")
        } else {
            ("/dev/null", path, "", body)
        };
        let diff = similar::TextDiff::from_lines(old, new)
            .unified_diff()
            .header(from, to)
            .to_string();
        combined.push_str(&diff);
        files.push(json!({"path":path,"diff":diff}));
    }
    if files.len() > 1 {
        response["files"] = Value::Array(files);
        if removing {
            response["review"].as_array_mut().ok_or(STALE)?.insert(0,json!("Remove both unchanged modules and withdraw the route below. Check for external callers, links and dynamic imports first."));
        }
    } else {
        response["review"] = json!([if removing {
            "Remove the complete, unchanged module. Check for callers, including dynamic imports and uses outside this project."
        } else {
            UNFINISHED
        }]);
    }
    response["diff"] = json!(combined);
    response["digest"] = json!(digest);
    if removing {
        response["html"] = Value::Null;
    }
    Ok(())
}

impl Project {
    // Recognize byte-exact application sketches across sessions. Ordinary
    // function stubs have a handoff only for the last save in this session.
    // Drop the undo lock before reading files. A changed body, even one
    // that still raises NotImplementedError, is the author's own code.
    pub(super) fn unfinished_line(&self, id: usize, revision: &str) -> Option<usize> {
        if let Some(line) = self
            .sketch_line(id, revision)
            .or_else(|| self.function_line(id, revision))
        {
            return Some(line);
        }
        let (path, stub) = {
            let slot = self.stub_reversal.lock().ok()?;
            let entry = slot.as_ref().filter(|e| !e.redo && e.target == id)?;
            (
                self.root.join(&entry.signature.path),
                signature::generate(&entry.signature).ok()?,
            )
        };
        let current = Snapshot::read(&path).ok()?;
        (current.revision() == revision && current.source_bytes().ok()? == stub.source.as_bytes())
            .then(|| signature::body_line(&stub))
    }

    pub fn stub(
        &self,
        signature: Signature,
        page: Option<Page>,
        mode: Mode,
        digest: Option<String>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        let (tx, mut response) = proposal(&self.root, &signature, page.as_ref(), false)?;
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
        let page_target = if let Some(page) = &page {
            let opened = self.refresh_module(&self.root.join(&page.path), Some(&page.name))?;
            let index = opened["target"].as_u64().ok_or(STALE)? as usize;
            saved["function_target"] = json!(target);
            saved["target"] = json!(index);
            Some(index)
        } else {
            None
        };
        saved["reverse"] = json!(token);
        saved["redo"] = json!(false);
        saved["body_line"] = response["body_line"].take();
        *slot = Some(Reversal {
            signature,
            page,
            target,
            page_target,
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
        crate::transaction::begin_inverse(&mut entry.reviewed, digest.as_deref(), acknowledged)?;
        let removing = !entry.redo;
        let (tx, mut response) =
            proposal(&self.root, &entry.signature, entry.page.as_ref(), removing)?;
        if tx.digest() != entry.expected {
            return Err(STALE.into());
        }
        if digest.is_none() {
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
        }
        let next = token()?;
        let targets = self.targets.lock().map_err(|_| STALE)?;
        let matched = |index: usize, path: &str, name: &str| {
            targets
                .get(index)
                .filter(|t| {
                    t.source == self.root.join(path)
                        && t.name == name
                        && t.removed.load(Ordering::Relaxed) == entry.redo
                })
                .ok_or(STALE)
        };
        let function = matched(entry.target, &entry.signature.path, &entry.signature.name)?;
        let page = entry
            .page
            .as_ref()
            .map(|p| matched(entry.page_target.ok_or(STALE)?, &p.path, &p.name))
            .transpose()?;
        let inverse = tx.commit()?;
        function.removed.store(removing, Ordering::Relaxed);
        if let Some(t) = page {
            t.removed.store(removing, Ordering::Relaxed);
        }
        entry.expected = inverse.digest().to_owned();
        entry.redo = removing;
        entry.token = next;
        let selected = entry.page_target.unwrap_or(entry.target);
        let mut saved = json!({"target":(!removing).then_some(selected),"reverse":entry.token,"redo":entry.redo});
        if entry.page.is_some() {
            saved["function_target"] = json!((!removing).then_some(entry.target));
            saved["body_line"] = response["body_line"].take();
        }
        Ok(saved)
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
            .stub(signature("actions.py"), None, Mode::Preview, None, false)
            .unwrap();
        let review = project
            .stub(signature("actions.py"), None, Mode::Review, None, false)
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
                None,
                Mode::Save,
                Some(digest.clone()),
                false
            )
            .is_err());
        assert!(project
            .stub(
                signature("different.py"),
                None,
                Mode::Save,
                Some(digest.clone()),
                true
            )
            .is_err());
        let saved = project
            .stub(
                signature("actions.py"),
                None,
                Mode::Save,
                Some(digest),
                true,
            )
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
    fn handoff_tracks_the_reviewed_python_independently_of_presentation() {
        let (_dir, project) = empty();
        save(&project);
        let initial = project.open_target(0).unwrap();
        assert_eq!(initial["body_line"], 6);
        fs::write(
            project.root.join("actions.hug.toml"),
            "[calculate_shipping]\nbutton='Estimate'\n",
        )
        .unwrap();
        let styled = project.open_target(0).unwrap();
        assert_ne!(initial["revision"], styled["revision"]);
        assert_eq!(styled["body_line"], 6);
        assert!(project
            .unfinished_line(0, initial["revision"].as_str().unwrap())
            .is_none());

        // A similar placeholder in an author's edit is not a generated body.
        fs::write(
            project.root.join("actions.py"),
            format!("# pending implementation\n{SOURCE}"),
        )
        .unwrap();
        let changed = project.open_target(0).unwrap();
        assert!(changed.get("body_line").is_none());
        assert_eq!(changed["line"], 2);
    }

    #[test]
    fn restoring_stub_after_a_conflict_requires_another_undo_review() {
        let (_dir, project) = empty();
        let saved = save(&project);
        let key = saved["reverse"].as_str().unwrap();
        let digest = || {
            project.reverse_stub(key, None, false).unwrap()["digest"]
                .as_str()
                .unwrap()
                .to_owned()
        };
        let first = digest();
        let file = project.root.join("actions.py");
        fs::write(&file, "# external edit").unwrap();
        assert!(project
            .reverse_stub(key, Some(first.clone()), true)
            .is_err());
        fs::write(&file, SOURCE).unwrap();
        assert!(project.reverse_stub(key, Some(first), true).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), SOURCE);
        project.reverse_stub(key, Some(digest()), true).unwrap();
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
            ("actions.calculate_shipping.hug.json", "private fixture"),
            (
                "actions.calculate_shipping.examples.json",
                "malformed private fixture",
            ),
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
            "actions.calculate_shipping.examples.json",
            "ACTIONS.Calculate_Shipping.Examples.JSON",
            "ACTIONS.Calculate_Shipping.HUG.JSON",
            "actions.calculate_shipping.hug.json",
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
                    .stub(
                        signature("actions.py"),
                        None,
                        Mode::Save,
                        Some(digest),
                        true
                    )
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
            .stub(signature("actions.py"), None, Mode::Review, None, false)
            .is_err());
        assert!(!project.root.join("actions.py").exists());
    }

    #[test]
    fn example_companion_only_blocks_its_own_module() {
        let (_dir, project) = empty();
        fs::write(project.root.join("unrelated.home.examples.json"), "private").unwrap();
        fs::write(project.root.join("app.home.examples.json.bak"), "private").unwrap();
        fs::write(project.root.join("unrelated.home.hug.json"), "private").unwrap();
        fs::write(project.root.join("app.home.hug.json.bak"), "private").unwrap();
        check_page_module(&project.root, "app.py", false).unwrap();
        fs::write(project.root.join("app.home.examples.json"), "private").unwrap();
        for removing in [true, false] {
            let error = check_page_module(&project.root, "app.py", removing).unwrap_err();
            assert_eq!(error, OCCUPIED);
        }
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
                    .stub(signature(path), None, Mode::Review, None, false)
                    .is_err(),
                "{path}"
            );
        }
        assert_eq!(fs::read_dir(&project.root).unwrap().count(), 0);
    }

    fn page() -> Page {
        Page {
            path: "app.py".into(),
            name: "home".into(),
            route: "/shipping".into(),
            heading: "Shipping <quote>".into(),
        }
    }

    fn paired(project: &Project, mode: Mode, digest: Option<String>) -> Result<Value, String> {
        project.stub(signature("actions.py"), Some(page()), mode, digest, true)
    }

    fn prepare_pair(project: &Project) -> String {
        let plan = paired(project, Mode::Review, None).unwrap();
        assert_eq!(plan["page"]["name"], "home");
        assert_eq!(plan["files"][0]["path"], "actions.py");
        assert_eq!(plan["files"][1]["path"], "app.py");
        let html = plan["html"].as_str().unwrap();
        assert!(html.contains("Shipping &lt;quote&gt;") && !html.contains("<form"));
        let warnings = plan["review"].to_string();
        for required in [
            "GET and POST /shipping",
            "No access provider",
            "import hug",
            "from actions import calculate_shipping",
            "weight",
            "international",
            "NotImplementedError",
        ] {
            assert!(warnings.contains(required), "{required}: {warnings}");
        }
        let diff = plan["diff"].as_str().unwrap();
        assert!(diff.contains("+++ app.py") && diff.contains("+++ actions.py"));
        assert!(!project.root.join("app.py").exists());
        assert!(!project.root.join("actions.py").exists());
        plan["digest"].as_str().unwrap().into()
    }

    #[test]
    fn creation_and_inverse_review_both_modules_in_dependency_order() {
        let (_dir, project) = empty();
        let preview = paired(&project, Mode::Preview, None).unwrap();
        assert!(preview["digest"].is_null());
        let digest = prepare_pair(&project);
        let mut altered = page();
        altered.route = "/public".into();
        assert!(project
            .stub(
                signature("actions.py"),
                Some(altered),
                Mode::Save,
                Some(digest.clone()),
                true
            )
            .is_err());
        assert!(project
            .stub(
                signature("actions.py"),
                None,
                Mode::Save,
                Some(digest.clone()),
                true
            )
            .is_err());
        assert!(project
            .stub(
                signature("actions.py"),
                Some(page()),
                Mode::Save,
                Some(digest.clone()),
                false
            )
            .is_err());
        let mut saved = paired(&project, Mode::Save, Some(digest)).unwrap();
        assert_eq!(saved["target"], 1);
        assert_eq!(saved["function_target"], 0);
        assert_eq!(saved["body_line"], 6);
        assert_eq!(project.open_target(1).unwrap()["html"], preview["html"]);
        assert_eq!(
            fs::read_to_string(project.root.join("actions.py")).unwrap(),
            SOURCE
        );
        let original = fs::read(project.root.join("app.py")).unwrap();
        for deleting in [true, false] {
            let key = saved["reverse"].as_str().unwrap();
            let review = project.reverse_stub(key, None, false).unwrap();
            let paths = if deleting {
                ["app.py", "actions.py"]
            } else {
                ["actions.py", "app.py"]
            };
            for (file, path) in review["files"].as_array().unwrap().iter().zip(paths) {
                assert_eq!(file["path"], path);
                assert!(file["diff"].as_str().unwrap().contains(path));
            }
            assert_eq!(review["html"].is_null(), deleting);
            let digest = review["digest"].as_str().unwrap().to_owned();
            let next = project.reverse_stub(key, Some(digest), true).unwrap();
            assert!(project.reverse_stub(key, None, false).is_err());
            saved = next;
            assert_eq!(saved["target"].is_null(), deleting);
            assert_eq!(saved["function_target"].is_null(), deleting);
            for id in 0..2 {
                assert_eq!(project.target(id).is_err(), deleting);
            }
            for path in paths {
                assert_ne!(project.root.join(path).exists(), deleting);
            }
        }
        assert_eq!(saved["target"], 1);
        assert_eq!(saved["function_target"], 0);
        assert_eq!(fs::read(project.root.join("app.py")).unwrap(), original);
        assert_eq!(
            fs::read_to_string(project.root.join("actions.py")).unwrap(),
            SOURCE
        );
    }

    #[test]
    fn paired_save_and_removal_refuse_either_collision_or_a_new_consumer() {
        for target in [
            "actions.py",
            "app.py",
            "actions.hug.toml",
            "app.hug.toml",
            "links.py",
            "App.abi3.so",
            "app.pyi",
            "hug.so",
        ] {
            for undo in [false, true] {
                let (_dir, project) = empty();
                let digest = prepare_pair(&project);
                let undo = undo.then(|| {
                    let saved = paired(&project, Mode::Save, Some(digest.clone())).unwrap();
                    let key = saved["reverse"].as_str().unwrap().to_owned();
                    let review = project.reverse_stub(&key, None, false).unwrap();
                    (key, review["digest"].as_str().unwrap().to_owned())
                });
                let external = b"from app import home\n# hand edit\n";
                fs::write(project.root.join(target), external).unwrap();
                let remaining =
                    ["actions.py", "app.py"].map(|f| fs::read(project.root.join(f)).ok());
                if let Some((key, id)) = undo {
                    assert!(
                        project.reverse_stub(&key, Some(id), true).is_err(),
                        "{target}"
                    );
                } else {
                    assert!(
                        paired(&project, Mode::Save, Some(digest)).is_err(),
                        "{target}"
                    );
                }
                assert_eq!(fs::read(project.root.join(target)).unwrap(), external);
                assert_eq!(
                    remaining,
                    ["actions.py", "app.py"].map(|f| fs::read(project.root.join(f)).ok())
                );
            }
        }
    }

    #[test]
    fn paired_plan_rejects_confusing_paths_and_reports_typing_import() {
        let (_dir, project) = empty();
        let sig = || {
            serde_json::from_value(json!({"path":"actions.py","name":"ship","fields":[
            {"name":"delivery","kind":"str","nullable":false,"initial":{"kind":"required"},"choices":["normal","express"]}
        ]})).unwrap()
        };
        for path in [
            "../app.py",
            "HUG.py",
            "ACTIONS.py",
            "typing.py",
            "__init__.py",
            "sitecustomize.py",
        ] {
            let mut draft = page();
            draft.path = path.into();
            assert!(
                project
                    .stub(sig(), Some(draft), Mode::Review, None, false)
                    .is_err(),
                "{path}"
            );
        }
        let plan = project
            .stub(sig(), Some(page()), Mode::Review, None, false)
            .unwrap();
        assert!(plan["review"]
            .to_string()
            .contains("from typing import Literal"));
        assert_eq!(fs::read_dir(&project.root).unwrap().count(), 0);
    }

    #[test]
    fn interrupted_pair_requires_review_after_restart_and_preserves_manual_work() {
        const CHILD: &str = "GUIBUILDER_INTERRUPTED_PAIR_TEST";
        if let Some(direction) = std::env::var_os(CHILD) {
            let root = std::env::current_dir().unwrap().canonicalize().unwrap();
            assert!(root.starts_with(std::env::temp_dir().canonicalize().unwrap()));
            let (tx, _) = proposal(&root, &signature("actions.py"), Some(&page()), false).unwrap();
            let tx = if direction == "undo" {
                tx.commit().unwrap()
            } else {
                tx
            };
            tx.interrupt_after_first_file();
        }
        for direction in ["create", "undo"] {
            let (dir, project) = empty();
            let status=std::process::Command::new(std::env::current_exe().unwrap())
                .current_dir(dir.path()).env(CHILD,direction)
                .arg("editor::stub_save::tests::interrupted_pair_requires_review_after_restart_and_preserves_manual_work")
                .status().unwrap();
            assert_eq!(status.code(), Some(62));
            let root = &project.root;
            assert_eq!(fs::read_to_string(root.join("actions.py")).unwrap(), SOURCE);
            assert!(!root.join("app.py").exists());
            let restart = Project::discover(root).unwrap();
            let runner = std::sync::Mutex::new(crate::run::Runner::new(&root.join("unused")));
            let catalog = restart
                .handle(crate::editor::Action::Project, &runner)
                .unwrap();
            let folders = catalog["recovery"].as_array().unwrap();
            assert_eq!(folders.len(), 1);
            let folder = root.join(folders[0].as_str().unwrap());
            // Inspect only a fixture. Regenerate independently from trusted
            // choices in another project. Never install a file from the journal.
            let (_other, clean) = empty();
            let check = prepare_pair(&clean);
            paired(&clean, Mode::Save, Some(check)).unwrap();
            let expected = fs::read(clean.root.join("app.py")).unwrap();
            let slot = if direction == "undo" {
                "0.old"
            } else {
                "1.new"
            };
            assert_eq!(fs::read(folder.join(slot)).unwrap(), expected);
            let implemented = SOURCE.replace("raise NotImplementedError", "return weight * 1.25");
            fs::write(root.join("actions.py"), &implemented).unwrap();
            fs::write(folder.join("review.json"), b"../forged").unwrap();
            for action in [
                json!({"op":"run","target":0,"revision":"stale","approval":"none","trust":false}),
                json!({"op":"save","target":0,"revision":"stale","digest":"none","overrides":{}}),
            ] {
                assert_eq!(
                    restart
                        .handle(serde_json::from_value(action).unwrap(), &runner)
                        .unwrap_err(),
                    crate::transaction::RECOVERY
                );
            }
            let backup = tempfile::tempdir().unwrap();
            fs::copy(root.join("actions.py"), backup.path().join("actions.py")).unwrap();
            fs::rename(&folder, backup.path().join(folder.file_name().unwrap())).unwrap();
            // Simulate a person's decision to keep the implementation and
            // add only the missing, independently verified page.
            use std::io::Write;
            fs::File::create_new(root.join("app.py"))
                .unwrap()
                .write_all(&expected)
                .unwrap();
            let repaired = Project::discover(root).unwrap();
            assert_eq!(repaired.open_target(1).unwrap()["page"]["name"], "home");
            assert_eq!(
                fs::read_to_string(root.join("actions.py")).unwrap(),
                implemented
            );
            assert!(crate::transaction::pending(root, true).unwrap().is_empty());
        }
    }
}
