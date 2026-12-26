//! Compose a reviewed library selection in the launcher's application directory.
//! The library catalog remains read-only, including project-local definitions.
use super::{Library, Plan};
use crate::{
    editor, library_workspace,
    transaction::{self, Change, ModuleNames, Transaction},
};
use hug_author::{Component, Intent, LibraryForm, Target, Workspace};
use hug_source::LayoutNode;
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, path::Path};

const STALE: &str = "The page or library changed. Review the selection again.";
const PROJECT: &str = "Open a separate application directory before adding a library function.";
const PLACE: &str = "Choose a fixed page with a verified layout and access settings.";

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Mode {
    Review,
    Save,
}

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "lowercase", deny_unknown_fields)]
enum Destination {
    New {
        path: String,
        page: String,
        title: String,
        route: String,
    },
    Insert {
        path: String,
        page: String,
        parent: Vec<usize>,
        index: usize,
    },
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Form {
    module: String,
    name: String,
    revision: String,
    types: BTreeMap<String, String>,
    action: String,
    binding: String,
    button: Option<String>,
    inspection: Option<String>,
    destination: Destination,
    mode: Mode,
    digest: Option<String>,
    #[serde(default)]
    acknowledged: bool,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Undo {
    token: String,
    digest: Option<String>,
    #[serde(default)]
    acknowledged: bool,
}

pub(super) struct History {
    inverse: Transaction,
    token: String,
    request: Form,
    plan: Plan,
    review: Vec<String>,
    redo: bool,
}

impl Form {
    fn location(&self) -> (&str, &str) {
        match &self.destination {
            Destination::New { path, page, .. } | Destination::Insert { path, page, .. } => {
                (path, page)
            }
        }
    }
    fn digest(&self, plan: &Plan, tx: &Transaction, review: &[String]) -> String {
        let mut hash = Sha256::new();
        serde_json::to_writer(
            &mut hash,
            &(
                tx.digest(),
                &plan.receipt,
                &self.revision,
                &self.inspection,
                self.location(),
                review,
            ),
        )
        .expect("string tuple");
        format!("{:x}", hash.finalize())
    }
}

fn placements(node: &LayoutNode, parent: &mut Vec<usize>, result: &mut Vec<Value>) {
    if !matches!(node.kind.as_str(), "row" | "column") {
        if parent.is_empty() {
            for (index, label) in ["Before page content", "After page content"]
                .iter()
                .enumerate()
            {
                result.push(json!({"parent":[],"index":index,"label":label}));
            }
        }
        return;
    }
    let group = parent
        .iter()
        .fold("Page".to_string(), |s, i| format!("{s}.{}", i + 1));
    for index in 0..=node.children.len() {
        result.push(json!({"parent":parent,"index":index,"label":format!("{group} · {} · position {}",node.kind,index+1)}));
    }
    for (i, child) in node.children.iter().enumerate() {
        parent.push(i);
        placements(child, parent, result);
        parent.pop();
    }
}

fn diff(tx: &Transaction) -> Result<String, String> {
    let c = &tx.changes()[0];
    let path = c.path.to_str().ok_or(STALE)?;
    let before = std::str::from_utf8(c.before.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
    let after = std::str::from_utf8(c.after.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
    Ok(similar::TextDiff::from_lines(before, after)
        .unified_diff()
        .context_radius(0)
        .header(
            if c.before.is_some() {
                path
            } else {
                "/dev/null"
            },
            if c.after.is_some() { path } else { "/dev/null" },
        )
        .to_string())
}

impl Library {
    pub(crate) fn with_project(mut self, path: &Path) -> Result<Self, String> {
        if !path.is_absolute() || !path.symlink_metadata().is_ok_and(|meta| meta.is_dir()) {
            return Err(PROJECT.into());
        }
        self.project = Some(path.canonicalize().map_err(|_| PROJECT)?);
        Ok(self)
    }
    fn directory(&self) -> Result<&Path, String> {
        let dir = self.project.as_deref().ok_or(PROJECT)?;
        if dir.canonicalize().map_err(|_| PROJECT)? != dir
            || (self.kind != "project" && dir.starts_with(&self.root))
        {
            return Err(PROJECT.into());
        }
        if !transaction::pending(dir, false)?.is_empty() {
            return Err(transaction::RECOVERY.into());
        }
        Ok(dir)
    }
    fn imports(&self, files: &Workspace, request: &Form, plan: &Plan) -> Result<Workspace, String> {
        let dir = self.directory()?;
        let (path, _) = request.location();
        let guard = |files: &Workspace, module: &str| {
            library_workspace::check(dir, &self.root, files, path, module, &self.kind)
        };
        let files = guard(files, &request.module)?;
        let (origin, _) = plan.origin.rsplit_once('.').ok_or(STALE)?;
        if origin == request.module {
            Ok(files)
        } else {
            guard(&files, origin)
        }
    }
    pub(crate) fn pages(&self) -> Result<Value, String> {
        let (files, _) = editor::workspace_inputs(self.directory()?)?;
        let mut pages = vec![];
        for (path, text) in &files {
            if !path
                .strip_suffix(".py")
                .is_some_and(hug_render::public_identifier)
                || path.strip_suffix(".py") == self.module.split('.').next()
            {
                continue;
            }
            let Ok(catalog) = hug_source::control_section_catalog(Path::new(path), text, &files)
            else {
                continue;
            };
            for page in &catalog.pages {
                let guarded = catalog.guarded.iter().find(|p| p.layout.name == page.name);
                let layout = guarded.map_or(page, |p| &p.layout);
                let Some(route) = layout.route.as_deref() else {
                    continue;
                };
                if layout.root.kind == "opaque"
                    || !hug_core::route::parameters(route).is_ok_and(|a| a.is_empty())
                {
                    continue;
                }
                let mut options = vec![];
                placements(&layout.root, &mut vec![], &mut options);
                pages.push(json!({"path":path,"page":layout.name,"route":route,"guarded":guarded.is_some(),"placements":options}));
            }
        }
        Ok(json!({"pages":pages}))
    }

    pub(crate) fn form(&self, request: Form, runner: &crate::run::Runner) -> Result<Value, String> {
        let root = self.directory()?;
        let (plan, catalog) = self.selection(
            &request.module,
            &request.name,
            &request.revision,
            &request.types,
        )?;
        let receipt = request
            .inspection
            .as_deref()
            .map(|token| runner.inspection_receipt(token, &plan))
            .transpose()?;
        let (files, mut deps) = editor::workspace_inputs(root)?;
        let (path, page) = request.location();
        let workspace = self.imports(&files, &request, &plan)?;
        let library = LibraryForm {
            catalog: &catalog,
            kind: &self.kind,
            function: &request.name,
            action: &request.action,
            types: &request.types,
        };
        let component = Component::Form {
            target: Target {
                path: path.into(),
                name: request.action.clone(),
            },
            binding: request.binding.clone(),
            button: request.button.clone(),
            clear_on_success: vec![],
            focus_on_success: None,
        };
        let mut proposal = match &request.destination {
            Destination::New { title, route, .. } => {
                let intent = Intent::CreatePage {
                    path: path.into(),
                    name: page.into(),
                    route: route.clone(),
                    root: Component::Column {
                        children: vec![
                            Component::Heading {
                                text: title.clone(),
                                level: 1,
                            },
                            component,
                        ],
                    },
                };
                match receipt {
                    Some(bytes) => hug_author::plan_inspected_library(
                        &workspace, &intent, &library, bytes, None,
                    ),
                    None => hug_author::plan_library(&workspace, &intent, &library, None),
                }
            }
            Destination::Insert { parent, index, .. } => {
                if !files.contains_key(path) {
                    return Err(PLACE.into());
                }
                let actor = editor::provider(&workspace, path, page)?;
                match receipt {
                    Some(bytes) => hug_author::insert_inspected_library(
                        &workspace,
                        path,
                        page,
                        parent,
                        *index,
                        &component,
                        &library,
                        bytes,
                        actor.as_ref(),
                    ),
                    None => hug_author::insert_library(
                        &workspace,
                        path,
                        page,
                        parent,
                        *index,
                        &component,
                        &library,
                        actor.as_ref(),
                    ),
                }
            }
        }
        .map_err(|errors| errors.join(" "))?;
        if proposal.files.len() != 1 {
            return Err(STALE.into());
        }
        if let Some(advice) = catalog
            .callables
            .iter()
            .find(|call| call.name == request.name)
            .and_then(super::scalar_guidance)
        {
            proposal.review.push(advice.into());
        }
        let next = proposal.files.remove(path).ok_or(STALE)?;
        let mut candidate = files.clone();
        let previous = candidate.insert(path.into(), next.clone());
        let site = hug_author::existing_site(&candidate, path)?;
        let mut preview = editor::preview_page(
            &Default::default(),
            &candidate,
            path,
            Some(page),
            site.as_ref(),
            &[],
        )?;
        if !preview["page"]["route"].as_str().is_some_and(|route| {
            hug_core::route::parameters(route).is_ok_and(|params| params.is_empty())
        }) {
            return Err(PLACE.into());
        }
        if let Some(actor) = preview.get("actor") {
            proposal.review.push(format!(
                "Keep the page provider {} in {}. The library function receives no account.",
                actor["name"], actor["path"]
            ));
        } else {
            proposal.review.push("This page has no access guard. Anyone who can reach it can submit the form and see the result.".into());
        }
        proposal.review.push("Starting the app imports Python code. Check its effects and stop other running copies before saving.".into());
        deps.retain(|(file, _)| file != Path::new(path));
        let change = Change {
            path: path.into(),
            before: previous.map(String::into_bytes),
            after: Some(next.into_bytes()),
        };
        let tx = Transaction::prepare(root, vec![change], deps)?
            .with_modules(ModuleNames::new(candidate.keys()));
        let digest = request.digest(&plan, &tx, &proposal.review);
        if matches!(request.mode, Mode::Review) {
            return Ok(
                json!({"digest":digest,"review":proposal.review,"diff":diff(&tx)?,"file":path,"page":page,"html":preview["html"].take(),"guarded":preview.get("actor").is_some(),"layout":preview["page"].take(),"site":preview["site"].take(),"sections":preview["sections"].take()}),
            );
        }
        if !request.acknowledged || request.digest.as_deref() != Some(&digest) {
            return Err(STALE.into());
        }
        let mut history = self.history.lock().map_err(|_| STALE)?;
        let token = crate::run::nonce()?;
        if self.plan(
            &request.module,
            &request.name,
            &request.revision,
            &request.types,
        )? != plan
        {
            return Err(STALE.into());
        }
        self.imports(&files, &request, &plan)?;
        let inverse = tx.commit()?;
        let response = json!({"reverse":token,"file":path,"page":page});
        *history = Some(Box::new(History {
            inverse,
            request,
            plan,
            token,
            review: proposal.review,
            redo: false,
        }));
        Ok(response)
    }

    pub(crate) fn undo(&self, undo: Undo) -> Result<Value, String> {
        let mut history = self.history.lock().map_err(|_| STALE)?;
        let item = history
            .as_ref()
            .filter(|h| h.token == undo.token)
            .ok_or(STALE)?;
        let request = &item.request;
        let (path, page) = request.location();
        let (files, _) = editor::workspace_inputs(self.directory()?)?;
        item.inverse.verify_current()?;
        if self.plan(
            &request.module,
            &request.name,
            &request.revision,
            &request.types,
        )? != item.plan
        {
            return Err(STALE.into());
        }
        self.imports(&files, request, &item.plan)?;
        let review = if item.redo {
            item.review.clone()
        } else {
            vec!["Remove the library form and restore the exact previous application files. This does not reverse effects from running Python.".to_owned()]
        };
        let digest = request.digest(&item.plan, &item.inverse, &review);
        if !undo.acknowledged && undo.digest.is_none() {
            return Ok(
                json!({"diff":diff(&item.inverse)?,"review":review,"digest":digest,"file":path,"page":page}),
            );
        }
        if !undo.acknowledged || undo.digest.as_deref() != Some(&digest) {
            return Err(STALE.into());
        }
        let token = crate::run::nonce()?;
        let response = json!({"reverse":token,"file":path,"page":page});
        let mut item = history.take().ok_or(STALE)?;
        item.inverse = item.inverse.commit()?;
        item.redo = !item.redo;
        item.token = token;
        *history = Some(item);
        Ok(response)
    }
}
