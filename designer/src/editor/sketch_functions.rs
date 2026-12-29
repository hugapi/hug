//! Several independently sketched forms can share one new Python module.
//! The editor supplies typed signatures, never import lines or function bodies.
use super::{
    creation,
    reversal::nonce,
    signature::{self, Signature},
    stub_save, Project, Target, STALE,
};
use crate::{
    pages::Mode,
    storage::Snapshot,
    transaction::{begin_inverse, Change, Transaction},
};
use serde_json::{json, Value};
use std::{collections::BTreeSet, path::Path, sync::atomic::Ordering};

const REVIEW: &str = "Review all sketched functions together and confirm the exact Python change.";
const IMPORT: &str = "from typing import Literal\n\n\n";

#[derive(Default)]
pub(super) struct State {
    pending: Option<(String, String)>,
    history: Option<History>,
}

struct History {
    ids: Vec<usize>,
    expected: String,
    removing: bool,
    reviewed: Option<String>,
}

struct Proposal {
    tx: Transaction,
    functions: Vec<Target>,
    imports: bool,
}

impl Proposal {
    fn review(&self, removing: bool, digest: &str) -> Result<Value, String> {
        let mut notes = vec![if removing {
            "Remove this entire unchanged module. Check for callers, including dynamic imports and uses outside this project."
        } else {
            "Create one new Python module. Review all public functions, annotations and defaults. Each raises NotImplementedError until you implement it. No route or permission is added."
        }];
        if self.imports {
            notes.push("Loading this module imports Literal from typing.");
        }
        Ok(json!({"diff":creation::diff(&self.tx)?,"review":notes,"digest":digest}))
    }
}

fn propose(root: &Path, signatures: &[Signature], removing: bool) -> Result<Proposal, String> {
    if !(2..=16).contains(&signatures.len()) {
        return Err("Choose between two and sixteen functions.".into());
    }
    let path = &signatures[0].path;
    let mut names = BTreeSet::new();
    if !signatures
        .iter()
        .all(|s| &s.path == path && names.insert(s.name.as_str()))
    {
        return Err("Use one new module and a distinct public name for every function.".into());
    }
    let mut dependencies = Vec::new();
    stub_save::check_siblings(root, &[path], removing, |item| dependencies.push(item))?;
    let mut imports = false;
    let mut source = String::new();
    for (i, signature) in signatures.iter().enumerate() {
        let stub =
            signature::generate(signature).map_err(|e| format!("Function {}. {e}", i + 1))?;
        let definition = if let Some(body) = stub.source.strip_prefix(IMPORT) {
            imports = true;
            body
        } else {
            &stub.source
        };
        if !definition.starts_with("def ") {
            return Err(REVIEW.into());
        }
        if i > 0 {
            source.push_str("\n\n");
        }
        source.push_str(definition);
    }
    if imports {
        if names.contains("Literal") {
            return Err("Choose function names distinct from the shared Literal import.".into());
        }
        stub_save::check_typing(root, &[path])?;
        source.insert_str(0, IMPORT);
    }
    let symbols = hug_source::symbols_from_text(&root.join(path), &source)?;
    if symbols.len() != signatures.len()
        || symbols.iter().zip(signatures).any(|(symbol, s)| {
            !symbol.public || symbol.name != s.name || symbol.placeholder_line.is_none()
        })
    {
        return Err("Check the generated functions together in one module.".into());
    }
    let data = Some(source.into_bytes());
    let (before, after) = if removing { (data, None) } else { (None, data) };
    let tx = Transaction::sketched_functions(
        root,
        Change {
            path: path.into(),
            before,
            after,
        },
        dependencies,
    )?;
    Ok(Proposal {
        tx,
        functions: symbols.into_iter().map(Target::from).collect(),
        imports,
    })
}

impl Project {
    pub(super) fn sketch_functions(
        &self,
        signatures: &[Signature],
        mode: Mode,
        digest: Option<&str>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        if !self.scope.recursive() {
            return Err("Open a project directory to create functions.".into());
        }
        let mut state = self.functions.lock().map_err(|_| STALE)?;
        let pending = state.pending.take();
        match mode {
            Mode::Review if digest.is_none() && !acknowledged => {
                let plan = propose(&self.root, signatures, false)?;
                let token = nonce()?;
                let review = plan.review(false, &token)?;
                state.pending = Some((token, plan.tx.digest().to_owned()));
                Ok(review)
            }
            Mode::Save if acknowledged => {
                let (_, expected) = pending
                    .filter(|(token, _)| Some(token.as_str()) == digest)
                    .ok_or(REVIEW)?;
                let plan = propose(&self.root, signatures, false)?;
                if plan.tx.digest() != expected {
                    return Err(STALE.into());
                }
                let mut targets = self.targets.lock().map_err(|_| STALE)?;
                let inverse = plan.tx.commit()?;
                let (first, rest) = creation::register(&mut targets, plan.functions, false);
                let ids = std::iter::once(first).chain(rest).collect::<Vec<_>>();
                let response = json!({"saved":true,"targets":ids});
                state.history = Some(History {
                    ids,
                    expected: inverse.digest().to_owned(),
                    removing: true,
                    reviewed: None,
                });
                Ok(response)
            }
            _ => Err(REVIEW.into()),
        }
    }

    pub(super) fn reverse_functions(
        &self,
        signatures: &[Signature],
        digest: Option<&str>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        let mut state = self.functions.lock().map_err(|_| STALE)?;
        let history = state.history.as_mut().ok_or(STALE)?;
        begin_inverse(&mut history.reviewed, digest, acknowledged)?;
        let removing = history.removing;
        let plan = propose(&self.root, signatures, removing)?;
        if history.expected != plan.tx.digest() || history.ids.len() != plan.functions.len() {
            return Err(STALE.into());
        }
        let targets = self.targets.lock().map_err(|_| STALE)?;
        for (&index, expected) in history.ids.iter().zip(&plan.functions) {
            let target = targets.get(index).ok_or(STALE)?;
            if target.name != expected.name
                || target.source != expected.source
                || target.retired_by_scan
                || target.removed.load(Ordering::Relaxed) == removing
            {
                return Err(STALE.into());
            }
        }
        if digest.is_none() {
            let token = nonce()?;
            let mut review = plan.review(removing, &token)?;
            review["removing"] = json!(removing);
            history.reviewed = Some(token);
            return Ok(review);
        }
        let inverse = plan.tx.commit()?;
        for id in &history.ids {
            targets[*id].removed.store(removing, Ordering::Relaxed);
        }
        history.expected = inverse.digest().to_owned();
        history.removing = !removing;
        Ok(json!({"removed":removing,"targets":history.ids}))
    }

    // Another function in the same module may already be implemented.
    // Locate the remaining placeholders in the current, reviewed revision.
    pub(super) fn function_line(&self, id: usize, revision: &str) -> Option<usize> {
        {
            let state = self.functions.lock().ok()?;
            let history = state.history.as_ref()?;
            if !history.removing || !history.ids.contains(&id) {
                return None;
            }
        }
        let item = self.target(id).ok()?;
        let current = Snapshot::read(&item.source).ok()?;
        if current.revision() != revision {
            return None;
        }
        let bytes = current.source_bytes().ok()?;
        let symbols =
            hug_source::symbols_from_text(&item.source, std::str::from_utf8(&bytes).ok()?).ok()?;
        let mut matching = symbols.iter().filter(|s| s.public && s.name == item.name);
        let line = matching.next()?.placeholder_line?;
        matching.next().is_none().then_some(line)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{editor::Action, run::Runner};
    use std::{fs, sync::Mutex};

    fn request() -> Value {
        let flavor = json!({"name":"color","kind":"str","nullable":false,
            "initial":{"kind":"required"},"choices":["Blue","Green"]});
        json!({"op":"sketch_functions","mode":"review","signatures":[
            {"path":"actions.py","name":"estimate","fields":[
                {"name":"units","kind":"int","nullable":false,"initial":{"kind":"required"}}
            ],"result":"float"},
            {"path":"actions.py","name":"mix","fields":[flavor],"result":"str"},
            {"path":"actions.py","name":"display","fields":[flavor]}
        ]})
    }

    fn api(project: &Project, payload: &Value) -> Result<Value, String> {
        project.handle(
            serde_json::from_value::<Action>(payload.clone()).unwrap(),
            &Mutex::new(Runner::new(&project.root.join("unused"))),
        )
    }

    fn approval(project: &Project, payload: &Value) -> (Value, Value) {
        let review = api(project, payload).unwrap();
        let mut approve = payload.clone();
        if approve["op"] == "sketch_functions" {
            approve["mode"] = json!("save");
        }
        approve["acknowledged"] = json!(true);
        approve["digest"] = review["digest"].clone();
        (review, approve)
    }

    fn inverse() -> Value {
        json!({"op":"sketch_functions_undo","signatures":request()["signatures"]})
    }

    #[test]
    fn one_exact_change_all_targets_share_import_and_survive_undo_redo() {
        let folder = tempfile::tempdir().unwrap();
        let root = folder.path();
        let original = "def before(): return 9\n";
        fs::write(root.join("other.py"), original).unwrap();
        let project = Project::discover(root).unwrap();
        let old = project.open_target(0).unwrap();
        let file = root.join("actions.py");
        let (review, save) = approval(&project, &request());
        assert!(review["review"].to_string().contains("NotImplementedError"));
        assert!(!file.exists());
        let diff = review["diff"].as_str().unwrap();
        assert!(diff.starts_with("--- /dev/null\n+++ actions.py\n"));
        let expected: String = diff
            .split_inclusive('\n')
            .skip(3)
            .map(|s| s.strip_prefix('+').unwrap())
            .collect();
        assert_eq!(expected.matches(IMPORT).count(), 1);
        assert_eq!(expected.matches("raise NotImplementedError").count(), 3);
        let result = api(&project, &save).unwrap();
        let ids = json!([1, 2, 3]);
        assert_eq!(result, json!({"saved":true,"targets":ids}));
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
        assert!(api(&project, &save).is_err());
        for (index, line) in expected
            .lines()
            .enumerate()
            .filter_map(|(i, s)| s.contains("raise NotImplementedError").then_some(i + 1))
            .enumerate()
        {
            let opened = project.open_target(index + 1).unwrap();
            assert_eq!(opened["body_line"], line);
            assert_eq!(opened["name"], request()["signatures"][index]["name"]);
        }
        assert_eq!(project.open_target(0).unwrap(), old);
        let (undo, apply) = approval(&project, &inverse());
        assert_eq!(undo["removing"], true);
        assert_eq!(
            api(&project, &apply).unwrap(),
            json!({"removed":true,"targets":ids})
        );
        assert!(!file.exists());
        assert!(api(&project, &apply).is_err());
        for id in 1..=3 {
            assert!(project.open_target(id).is_err());
        }
        assert_eq!(project.open_target(0).unwrap(), old);
        let (redo, apply) = approval(&project, &inverse());
        assert_eq!(redo["removing"], false);
        assert_eq!(redo["diff"], review["diff"]);
        assert_eq!(
            api(&project, &apply).unwrap(),
            json!({"removed":false,"targets":ids})
        );
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
        assert_eq!(fs::read_to_string(root.join("other.py")).unwrap(), original);
        for id in 1..=3 {
            assert!(project.open_target(id).is_ok());
        }
    }

    #[test]
    fn implemented_sibling_preserved_and_remaining_handoffs_follow_current_lines() {
        let folder = tempfile::tempdir().unwrap();
        let project = Project::discover(folder.path()).unwrap();
        let (_, save) = approval(&project, &request());
        api(&project, &save).unwrap();
        let (_, undo) = approval(&project, &inverse());
        let path = folder.path().join("actions.py");
        let source = fs::read_to_string(&path).unwrap();
        let revised = source.replacen(
            "raise NotImplementedError",
            "# Implemented\n    return units * 1.25",
            1,
        );
        fs::write(&path, &revised).unwrap();
        assert!(api(&project, &undo).is_err());
        assert!(api(&project, &inverse()).is_err());
        assert_eq!(fs::read_to_string(path).unwrap(), revised);
        assert!(project.open_target(0).unwrap()["body_line"].is_null());
        let line = revised
            .lines()
            .position(|line| line.contains("NotImplementedError"))
            .unwrap()
            + 1;
        assert_eq!(project.open_target(1).unwrap()["body_line"], line);
    }

    #[test]
    fn require_current_complete_approval_and_check_collisions_at_every_step() {
        let folder = tempfile::tempdir().unwrap();
        let root = folder.path();
        let project = Project::discover(root).unwrap();
        let file = root.join("actions.py");
        let (_, mut changed) = approval(&project, &request());
        changed["signatures"][2]["name"] = json!("changed");
        assert!(api(&project, &changed).is_err());
        changed["signatures"][2]["name"] = json!("display");
        assert!(api(&project, &changed).is_err());
        let (_, mut denied) = approval(&project, &request());
        denied["acknowledged"] = json!(false);
        assert!(api(&project, &denied).is_err());
        let (_, old) = approval(&project, &request());
        let (_, save) = approval(&project, &request());
        assert!(api(&project, &old).is_err());
        assert!(!file.exists());
        fs::write(&file, "# Occupied").unwrap();
        assert!(api(&project, &save).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), "# Occupied");
        fs::remove_file(&file).unwrap();
        let (_, save) = approval(&project, &request());
        fs::write(root.join("typing.py"), "raise RuntimeError").unwrap();
        assert!(api(&project, &save).is_err());
        assert!(api(&project, &request()).is_err());
        fs::remove_file(root.join("typing.py")).unwrap();
        let (_, save) = approval(&project, &request());
        api(&project, &save).unwrap();
        let (_, undo) = approval(&project, &inverse());
        fs::write(root.join("app.py"), "from actions import mix\n").unwrap();
        assert!(api(&project, &undo).is_err());
        assert!(file.exists());
    }

    #[test]
    fn layout_edits_conflict_without_removing_source_or_overwriting_layout() {
        let folder = tempfile::tempdir().unwrap();
        let root = folder.path();
        let project = Project::discover(root).unwrap();
        let layout = root.join("hug.layout.toml");
        let (_, save) = approval(&project, &request());
        fs::write(&layout, "# current").unwrap();
        assert!(api(&project, &save).is_err());
        let (_, save) = approval(&project, &request());
        api(&project, &save).unwrap();
        let (_, undo) = approval(&project, &inverse());
        fs::write(&layout, "# hand edit").unwrap();
        assert!(api(&project, &undo).is_err());
        assert!(root.join("actions.py").exists());
        assert_eq!(fs::read_to_string(layout).unwrap(), "# hand edit");
    }

    #[test]
    fn disallow_mixed_paths_repeated_names_shadowing_or_non_directory_scope() {
        let folder = tempfile::tempdir().unwrap();
        let root = folder.path();
        let project = Project::discover(root).unwrap();
        for (pointer, value) in [
            ("/signatures", json!([])),
            ("/signatures", json!([request()["signatures"][0]])),
            (
                "/signatures",
                json!(vec![request()["signatures"][0].clone(); 17]),
            ),
            ("/signatures/1/name", json!("estimate")),
            ("/signatures/0/name", json!("Literal")),
            ("/signatures/2/path", json!("../other.py")),
            ("/signatures/1/path", json!("other.py")),
            ("/signatures/1/fields/0/choices", json!(["Blue", "Blue"])),
            ("/mode", json!("preview")),
        ] {
            let mut payload = request();
            *payload.pointer_mut(pointer).unwrap() = value;
            assert!(api(&project, &payload).is_err(), "{pointer}");
        }
        assert_eq!(fs::read_dir(root).unwrap().count(), 0);
        let file = root.canonicalize().unwrap().join("main.py");
        fs::write(&file, "def intro(): return 1\n").unwrap();
        assert!(api(&Project::file(&file).unwrap(), &request()).is_err());
    }
}
