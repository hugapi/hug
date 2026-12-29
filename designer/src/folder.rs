//! Read-only first view of large folders. Never use a partial catalog to
//! authorize edits, imports or recovery. Opening the read-only picker
//! authorizes metadata only. A successful full scan replaces
//! browsing for this session and assigns the usual stable target IDs.
use crate::{
    editor::{Action, Project},
    library::display,
    run::Runner,
    transaction, Workspace,
};
use hug_source::adaptive;
use serde_json::{json, Value};
use std::{
    path::{Path, PathBuf},
    sync::{Arc, Mutex},
};

const LIMIT: usize = 256;
const EDIT: &str = "Open the full project before editing or running an application.";
const REFRESH: &str = "Refresh the project before browsing again.";

pub(super) struct Folder {
    root: PathBuf,
    project: Mutex<Option<Arc<Project>>>,
}

impl Folder {
    pub(super) fn open(path: &Path) -> Result<Workspace, String> {
        let root = path
            .canonicalize()
            .map_err(|_| "Select a readable project directory.")?;
        if !adaptive::has_many(&root, LIMIT)? {
            return Ok(Workspace::Project(Box::new(Project::discover(&root)?)));
        }
        Ok(Workspace::Folder(Self {
            root,
            project: Mutex::default(),
        }))
    }

    pub(super) fn handle(&self, action: Action, runner: &Mutex<Runner>) -> Result<Value, String> {
        // Stopping our child remains possible after the project moves.
        if matches!(action, Action::RunStatus | Action::Stop { .. }) {
            return picker(&self.root, action, runner);
        }
        let mut current = self
            .project
            .try_lock()
            .map_err(|_| "Project discovery is busy. Try again shortly.")?;
        if current.is_none() {
            if self.root.canonicalize().as_ref().ok() != Some(&self.root) {
                return Err(REFRESH.into());
            }
            match action {
                Action::ProjectBrowserReview { .. } | Action::ProjectBrowserStart { .. } => {
                    return picker(&self.root, action, runner)
                }
                Action::ProjectTree { module } => {
                    if !transaction::pending(&self.root, true)?.is_empty() {
                        return Ok(json!({"deferred":false}));
                    }
                    return self.browse(&module);
                }
                Action::ProjectSearch { query } => {
                    if !transaction::pending(&self.root, true)?.is_empty() {
                        return Err(transaction::RECOVERY.into());
                    }
                    let result = adaptive::search(&self.root, &query).map_err(|_| {
                        "Use 1 to 128 printable characters and check the selected directory."
                    })?;
                    let matches = result
                        .matches
                        .iter()
                        .map(|hit| {
                            json!({
                                "module":hit.module,"name":hit.name,
                                "signature":display(&hit.signature).unwrap_or_default(),
                                "doc":display(&hit.doc).unwrap_or_default()
                            })
                        })
                        .collect::<Vec<_>>();
                    return Ok(
                        json!({"matches":matches,"truncated":result.truncated,"skipped":result.skipped}),
                    );
                }
                Action::Project | Action::HistoryInfo => {
                    let project = Project::discover(&self.root)?;
                    *current = Some(Arc::new(project));
                }
                _ => return Err(EDIT.into()),
            }
        }
        let project = Arc::clone(current.as_ref().ok_or(EDIT)?);
        drop(current);
        project.handle(action, runner)
    }

    fn browse(&self, module: &str) -> Result<Value, String> {
        let catalog = adaptive::browse(&self.root, module).map_err(|_| {
            "Cannot browse this module. Check the public name, source and package layout."
        })?;
        let kind = catalog.selected.as_ref().map_or("project", |m| m.kind);
        let callables = catalog
            .callables
            .iter()
            .map(|call| {
                json!({
                    "name":call.name,"origin":call.origin,"evidence":call.evidence,
                    "authored_surfaces":adaptive::surfaces(call),
                    "signature":call.signature.as_deref().and_then(display),
                    "doc":display(&call.doc).unwrap_or_default()
                })
            })
            .collect::<Vec<_>>();
        let warnings = catalog
            .warnings
            .iter()
            .filter_map(|s| display(s))
            .collect::<Vec<_>>();
        Ok(
            json!({"deferred":true,"project_browser":true,"module":module,"module_kind":kind,"modules":catalog.modules,
            "callables":callables,"warnings":warnings}),
        )
    }
}

pub(crate) fn picker(root: &Path, action: Action, runner: &Mutex<Runner>) -> Result<Value, String> {
    let mut runner = runner
        .try_lock()
        .map_err(|_| "Another application operation is in progress. Try again shortly.")?;
    match action {
        Action::RunStatus => return runner.status(),
        Action::Stop { id } => return runner.stop(&id),
        _ => {}
    }
    if !transaction::pending(root, true)?.is_empty() {
        return Err(transaction::RECOVERY.into());
    }
    match action {
        Action::ProjectBrowserReview { package, surface } => {
            runner.browser_review(root, package, surface)
        }
        Action::ProjectBrowserStart {
            package,
            approval,
            trust,
        } => runner.browser_start(root, &package, &approval, trust),
        _ => Err(EDIT.into()),
    }
}
