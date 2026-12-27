//! Bind hug's static layout model to the editor's stable target IDs.
//! A scope is an identity from the scan, never a client-supplied file to open.
mod canvas;
use super::{creation::diff, rescan::Scope, reversal::nonce, Project, Target, STALE};
use crate::storage::Snapshot;
use crate::transaction::{self, Transaction};
use hug_source::{
    adaptive::{self, settings, visual},
    Symbol,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::{Path, PathBuf},
    sync::{atomic::Ordering, Arc},
};

const PROJECT: &str = "project";
const MISSING: &str = "Choose a listed package or module. Refresh the project if it changed.";

pub(super) struct Overview {
    model: adaptive::Model,
    settings: Result<String, String>,
    scopes: BTreeMap<String, usize>,
    scope_revision: String,
    search: BTreeMap<(PathBuf, String), (String, String)>,
    module: Option<String>,
}

fn slash(path: &Path) -> Option<String> {
    Some(path.to_str()?.replace(std::path::MAIN_SEPARATOR, "/"))
}

// A private or unexported page can be the only declaration in a file.
// Collect its presence in the same parse as the public function list.
pub(super) fn scan(root: &Path) -> Result<(Vec<Symbol>, bool), String> {
    let mut symbols = Vec::new();
    let mut page = false;
    for path in
        adaptive::files(root).map_err(|_| "Cannot list the project. Check file permissions.")?
    {
        let (items, declared) = adaptive::module(&path).map_err(|_| {
            let file = path.strip_prefix(root).ok().and_then(Path::to_str)
                .filter(|name| !name.chars().any(char::is_control))
                .unwrap_or("the selected source");
            format!("Cannot index {file}. Check Python syntax, duplicate definitions and permissions, or use hug design FILE.py to open a different file.")
        })?;
        symbols.extend(items);
        page |= declared;
    }
    Ok((symbols, page))
}

impl Overview {
    pub(super) fn build(
        root: &Path,
        symbols: &mut [Symbol],
        directory: bool,
        page: bool,
    ) -> Option<Self> {
        if symbols.is_empty() || page {
            return None;
        }
        let paths = symbols
            .iter()
            .map(|s| s.path.strip_prefix(root).ok().map(Path::to_owned))
            .collect::<Option<Vec<_>>>()?;
        let module = if directory {
            None
        } else {
            Some(slash(&paths[0])?)
        };
        for (symbol, relative) in symbols.iter_mut().zip(paths) {
            symbol.path = relative;
        }
        let text = transaction::read_layout(root).and_then(|data| {
            String::from_utf8(data.unwrap_or_default())
                .map_err(|_| "Check the encoding of hug.layout.toml.".to_string())
        });
        let overview = Self::relative(symbols, text, module);
        for symbol in symbols {
            symbol.path = root.join(&symbol.path);
        }
        Some(overview)
    }

    // Retain the discovery order, not the sorted order of a previous view.
    // Never retain raw signatures, defaults, example values or implementations.
    fn relative(
        symbols: &[Symbol],
        settings: Result<String, String>,
        module: Option<String>,
    ) -> Self {
        let model = adaptive::project(symbols);
        let mut scopes = BTreeMap::new();
        let mut search = BTreeMap::new();
        for (symbol, entry) in symbols
            .iter()
            .filter(|s| s.public && !s.name.starts_with('_'))
            .zip(&model.entries)
        {
            if let Some(file) = slash(&entry.path) {
                let count = usize::from(entry.eligible);
                if module.is_none() {
                    *scopes.entry(PROJECT.into()).or_default() += count;
                    for (i, _) in file.match_indices('/') {
                        let package = &file[..i];
                        *scopes.entry(settings::package_scope(package)).or_default() += count;
                    }
                }
                *scopes.entry(file).or_default() += count;
            }
            if entry.eligible {
                let fields = symbol
                    .fields
                    .iter()
                    .map(|f| match &f.annotation {
                        Some(ty)
                            if ty
                                .chars()
                                .all(|c| c.is_alphanumeric() || "_[] |,.".contains(c)) =>
                        {
                            format!("{}: {ty}", f.name)
                        }
                        _ => f.name.clone(),
                    })
                    .collect::<Vec<_>>()
                    .join(", ");
                search.insert(
                    (symbol.path.clone(), symbol.name.clone()),
                    (
                        format!("({fields})").chars().take(1024).collect(),
                        symbol
                            .doc
                            .chars()
                            .take(512)
                            .filter(|c| !c.is_control())
                            .collect(),
                    ),
                );
            }
        }
        // Cache identity for public navigation labels and counts only. Never
        // use it to validate source edits or to authorize an application run.
        let mut hash = Sha256::new();
        for (path, count) in &scopes {
            hash.update(path.as_bytes());
            hash.update([0]);
            hash.update((*count as u64).to_le_bytes());
        }
        Self {
            scope_revision: format!("{:x}", hash.finalize()),
            model,
            settings,
            scopes,
            search,
            module,
        }
    }

    pub(super) fn describe(&self, root: &Path, targets: &[Arc<Target>]) -> Option<Value> {
        self.view(
            root,
            targets,
            self.module.as_deref().unwrap_or(PROJECT),
            true,
            None,
            true,
        )
        .ok()
    }

    fn view(
        &self,
        root: &Path,
        targets: &[Arc<Target>],
        scope: &str,
        fallback: bool,
        scope_revision: Option<&str>,
        include_canvas: bool,
    ) -> Result<Value, String> {
        if scope_revision.is_some_and(|id| id != self.scope_revision) {
            return Err(MISSING.into());
        }
        let count = *self.scopes.get(scope).ok_or(MISSING)?;
        let mut ids = BTreeMap::new();
        for (id, target) in targets.iter().enumerate() {
            if target.removed.load(Ordering::Relaxed) {
                continue;
            }
            let path = target.source.strip_prefix(root).map_err(|_| STALE)?;
            if ids.insert((path, target.name.as_str()), id).is_some() {
                return Err(STALE.into());
            }
        }
        if ids.len() != self.model.entries.len()
            || self
                .model
                .entries
                .iter()
                .any(|e| !ids.contains_key(&(e.path.as_path(), e.name.as_str())))
        {
            return Err(STALE.into());
        }
        let resolve = |text: &str| {
            let (model, origins) =
                settings::resolve_model(self.model.clone(), text, scope, self.module.is_some())?;
            let (layout, order) = settings::scope_preferences(text, scope)?;
            let pinned = model
                .entries
                .iter()
                .take(order.len())
                .map(|item| {
                    ids.get(&(item.path.as_path(), item.name.as_str()))
                        .copied()
                        .ok_or(STALE)
                })
                .collect::<Result<Vec<_>, _>>()?;
            // A one-file folder launches the module. Show its effective
            // organization, keeping the parent's own editable order separate.
            if !scope.ends_with(".py") {
                if let Some(first) = model
                    .entries
                    .first()
                    .filter(|first| model.entries.iter().all(|item| item.path == first.path))
                {
                    let file = slash(&first.path).ok_or(STALE)?;
                    if settings::organization(text, &file)? != settings::Organization::default() {
                        let (model, origins) =
                            settings::resolve_model(self.model.clone(), text, &file, false)?;
                        return Ok((model, origins, layout, pinned));
                    }
                }
            }
            Ok::<_, String>((model, origins, layout, pinned))
        };
        let mut warning = None;
        let (model, origins, preference, order) = match self
            .settings
            .as_deref()
            .map_err(Clone::clone)
            .and_then(resolve)
        {
            Ok(data) => data,
            Err(error) if fallback => {
                warning = Some(format!(
                    "Showing automatic layout. Check hug.layout.toml before running. {error}"
                ));
                resolve("")?
            }
            Err(error) => return Err(error),
        };
        let mut entries = Vec::new();
        for item in &model.entries {
            let id = ids
                .remove(&(item.path.as_path(), item.name.as_str()))
                .ok_or(STALE)?;
            let (signature, doc) = if item.eligible {
                let value = self
                    .search
                    .get(&(item.path.clone(), item.name.clone()))
                    .ok_or(STALE)?;
                (value.0.as_str(), value.1.as_str())
            } else {
                ("", "")
            };
            entries.push(json!({"target":id,"file":item.path.to_str().ok_or(STALE)?,"name":item.name,
                "eligible":item.eligible,"reason":item.reason,"cost":item.cost,"signature":signature,"doc":doc}));
        }
        let sections = (origins.organization != settings::Organization::default())
            .then(|| adaptive::sections(&model, &origins.organization));
        let run_scope = model.entries.first().and_then(|first| {
            if count == 0
                || sections.as_ref().is_some_and(Vec::is_empty)
                || warning.is_some()
                || model.entries.iter().any(|item| item.path != first.path)
                || targets.iter().any(|t| {
                    !t.removed.load(Ordering::Relaxed)
                        && !t.surfaces.is_empty()
                        && t.source.strip_prefix(root).ok() == Some(first.path.as_path())
                })
            {
                return None;
            }
            let file = slash(&first.path)?;
            let stem = file.strip_suffix(".py")?;
            (!stem.contains('.') && !stem.split('/').any(|part| part.starts_with('_')))
                .then_some(file)
        });
        let default = if scope == PROJECT { "auto" } else { "inherit" };
        let mut view = json!({
            "layout": model.layout, "entries":entries,
            "preference": preference.as_deref().unwrap_or(default),
            "warning":warning, "scope":scope, "scope_revision":self.scope_revision, "origins":origins,
            "order":order, "editable":self.module.is_none() && count>=2, "run_scope":run_scope
        });
        // Keep the project's own layout controls intact. The canvas always
        // describes the exact module the user can review and run.
        if include_canvas {
            if let Some(file) = &run_scope {
                let text = self.settings.as_deref().map_err(Clone::clone)?;
                match canvas::describe(root, file, targets, text, fallback) {
                    Ok(canvas) => {
                        if canvas.get("unfinished").is_some() {
                            view["run_scope"] = Value::Null;
                        }
                        view["visual"] = canvas;
                    }
                    Err(error) if fallback => {
                        view["visual_warning"] = json!(error);
                        view["run_scope"] = Value::Null;
                    }
                    Err(error) => return Err(error),
                }
            }
        }
        if let Some(sections) = sections {
            view["sections"] = json!(sections);
        }
        if scope_revision.is_none() {
            let scopes = self
                .scopes
                .iter()
                .map(|(path, count)| {
                    let kind = if path == PROJECT {
                        "project"
                    } else if path.ends_with(".py") {
                        "module"
                    } else {
                        "package"
                    };
                    json!({"scope":path,"kind":kind,"count":count})
                })
                .collect::<Vec<_>>();
            view["scopes"] = Value::Array(scopes);
        }
        Ok(view)
    }
}
// Keep the exact transaction server-side. Approval is single-use.
// Commit verifies every input again under lock.
#[derive(Default)]
pub(super) struct State {
    pending: Option<Review>,
    inverse: Option<Transaction>,
    reviewed: Option<String>,
    redo: bool,
}

#[derive(serde::Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Edit {
    scope: Option<String>,
    layout: String,
    order: Vec<usize>,
    organization: Option<settings::Organization>,
    visual: Option<visual::Design>,
    visual_revision: Option<String>,
    digest: Option<String>,
}

struct Review {
    token: String,
    edit: Box<Edit>,
    tx: Transaction,
}

impl State {
    pub(super) fn history(&self) -> Option<&'static str> {
        self.inverse
            .as_ref()
            .map(|_| if self.redo { "redo" } else { "undo" })
    }
}

impl Project {
    pub(super) fn module_functions(&self, scope: &str) -> Result<Vec<String>, String> {
        let targets = self.targets.lock().map_err(|_| STALE)?;
        let overview = self.overview.lock().map_err(|_| STALE)?;
        let selected = overview.as_ref().ok_or(MISSING)?;
        if !scope.ends_with(".py") || !selected.scopes.contains_key(scope) {
            return Err(MISSING.into());
        }
        let (model, origins) = settings::resolve_model(
            selected.model.clone(),
            selected.settings.as_deref().map_err(Clone::clone)?,
            scope,
            selected.module.is_some(),
        )?;
        let current: BTreeSet<_> = targets
            .iter()
            .filter(|t| !t.removed.load(Ordering::Relaxed))
            .map(|t| (t.source.as_path(), t.name.as_str()))
            .collect();
        let names: Vec<_> = adaptive::sections(&model, &origins.organization)
            .into_iter()
            .flat_map(|s| s.names)
            .collect();
        for item in model.entries.into_iter().filter(|item| item.eligible) {
            if !current.contains(&(self.root.join(&item.path).as_path(), item.name.as_str())) {
                return Err(STALE.into());
            }
        }
        if names.is_empty() {
            return Err(MISSING.into());
        }
        Ok(names)
    }

    pub(super) fn adaptive_scope(
        &self,
        scope: &str,
        scope_revision: Option<&str>,
    ) -> Result<Value, String> {
        if !self.scope.recursive() {
            return Err(MISSING.into());
        }
        let targets = self.targets.lock().map_err(|_| STALE)?;
        let overview = self.overview.lock().map_err(|_| STALE)?;
        let mut view = overview.as_ref().ok_or(MISSING)?.view(
            &self.root,
            &targets,
            scope,
            true,
            scope_revision,
            true,
        )?;
        view["history"] = json!(self.arrangement.lock().map_err(|_| STALE)?.history());
        Ok(json!({"adaptive":view}))
    }

    pub(super) fn arrange(&self, mut edit: Box<Edit>) -> Result<Value, String> {
        let scope = edit.scope.as_deref().unwrap_or(PROJECT);
        let targets = self.targets.lock().map_err(|_| STALE)?;
        let mut state = self.arrangement.lock().map_err(|_| STALE)?;
        if let Some(token) = edit.digest.take() {
            if !state.pending.as_ref().is_some_and(|r| r.token == token) {
                return Err(STALE.into());
            }
            let review = state.pending.take().ok_or(STALE)?;
            if review.edit != edit {
                return Err(STALE.into());
            }
            if let Some(revision) = &edit.visual_revision {
                canvas::verify(&self.root, scope, revision)?;
            }
            state.inverse = Some(review.tx.commit()?);
            state.reviewed = None;
            state.redo = false;
            return Ok(json!({"saved":true}));
        }
        let known = self.overview.lock().map_err(|_| STALE)?;
        if !known.as_ref().is_some_and(|o| o.scopes.contains_key(scope)) {
            return Err(MISSING.into());
        }
        drop(known);
        if edit.visual.is_some() != edit.visual_revision.is_some() {
            return Err(STALE.into());
        }
        let selected = if let Some(revision) = &edit.visual_revision {
            let module = canvas::reviewed(&self.root, scope)?;
            if module.revision != *revision {
                return Err(STALE.into());
            }
            Some(Snapshot::read(&module.path)?)
        } else {
            None
        };
        let mut files = match &self.scope {
            Scope::Directory => transaction::layout_sources(&self.root)?,
            Scope::File(file) if selected.is_some() && *file == self.root.join(scope) => {
                let source = selected.as_ref().ok_or(STALE)?.source_bytes()?;
                vec![(PathBuf::from(scope), Some(source))]
            }
            _ => return Err("Open the project folder to change the application layout.".into()),
        };
        let mut symbols = Vec::new();
        for (path, bytes) in &files {
            if path.extension().is_some_and(|ext| ext == "py") {
                let text =
                    std::str::from_utf8(bytes.as_deref().ok_or(STALE)?).map_err(|_| STALE)?;
                let (items, page) = adaptive::module_from_text(path, text).map_err(|_| STALE)?;
                if page {
                    return Err("Use the authored page layout.".into());
                }
                symbols.extend(items);
            }
        }
        let keys = edit
            .order
            .iter()
            .map(|&id| {
                let target = targets
                    .get(id)
                    .filter(|t| !t.removed.load(Ordering::Relaxed))
                    .ok_or(STALE)?;
                let file = target
                    .source
                    .strip_prefix(&self.root)
                    .map_err(|_| STALE)?
                    .to_str()
                    .ok_or(STALE)?;
                Ok::<String, String>(format!(
                    "{}:{}",
                    file.replace(std::path::MAIN_SEPARATOR, "/"),
                    target.name
                ))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let before = transaction::read_layout(&self.root)?;
        let text = std::str::from_utf8(before.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
        let layout = edit.layout.as_str();
        let preference = match layout {
            "inherit" if scope != PROJECT => None,
            "auto" if scope == PROJECT => None,
            "auto" | "stack" | "grid" | "sidebar" => Some(layout),
            _ => return Err("Select a layout or reset to the inherited setting.".into()),
        };
        let candidate = match &edit.organization {
            Some(org) if scope.ends_with(".py") && self.scope.recursive() => {
                settings::plan_module(&symbols, text, scope, preference, &keys, org)?
            }
            _ if !self.scope.recursive() => {
                let org = match &edit.organization {
                    Some(value) => value.clone(),
                    None => settings::organization(text, scope)?,
                };
                settings::plan_file(&symbols, text, scope, preference, &keys, &org)?
            }
            Some(_) => return Err("Choose a module to group or hide functions.".into()),
            None => settings::plan_scope(&symbols, text, scope, preference, &keys)?,
        };
        let candidate = match &edit.visual {
            Some(design) => visual::plan(&symbols, &candidate, scope, design)?,
            None => candidate,
        };
        if candidate == text {
            return Err("There are no project layout changes to save.".into());
        }
        let module = (!self.scope.recursive()).then(|| scope.to_owned());
        let adaptive = Overview::relative(&symbols, Ok(candidate.clone()), module).view(
            &self.root,
            &targets,
            scope,
            false,
            None,
            selected.is_some(),
        )?;
        if adaptive["sections"].as_array().is_some_and(Vec::is_empty) {
            return Err("Keep at least one visible function in this module.".into());
        }
        if let Some(revision) = &edit.visual_revision {
            if adaptive["visual"]["revision"] != *revision {
                return Err(STALE.into());
            }
        } else if adaptive["editable"] != true {
            return Err("Choose a project with at least two eligible forms.".into());
        }
        let after = Some(candidate.into_bytes());
        let tx = if self.scope.recursive() {
            if let Some(snapshot) = selected {
                files.push((
                    Path::new(scope).with_extension("hug.toml"),
                    snapshot.companion_bytes(),
                ));
            }
            Transaction::layout(&self.root, before, after, files)?
        } else {
            let (_, source) = files.pop().ok_or(STALE)?;
            Transaction::module_layout(
                &self.root,
                Path::new(scope),
                before,
                after,
                source.ok_or(STALE)?,
                selected.ok_or(STALE)?.companion_bytes(),
            )?
        };
        let token = nonce()?;
        let response = json!({"adaptive":adaptive,"diff":diff(&tx)?,"digest":token});
        state.pending = Some(Review { token, edit, tx });
        Ok(response)
    }

    pub(super) fn reverse_arrangement(&self, digest: Option<String>) -> Result<Value, String> {
        let mut state = self.arrangement.lock().map_err(|_| STALE)?;
        transaction::begin_inverse(&mut state.reviewed, digest.as_deref(), digest.is_some())?;
        let tx = state.inverse.as_mut().ok_or(STALE)?;
        if digest.is_some() {
            tx.commit_in_place()?;
            state.redo = !state.redo;
            state.pending = None;
            return Ok(json!({"saved":true}));
        }
        tx.verify_current()?;
        let token = nonce()?;
        let response = json!({"diff":diff(tx)?,"digest":token});
        state.reviewed = Some(token);
        Ok(response)
    }
}
