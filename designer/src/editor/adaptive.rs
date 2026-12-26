//! Bind hug's static layout model to the editor's stable target IDs.
//! A scope is an identity from the scan, never a client-supplied file to open.
use super::{creation::diff, reversal::nonce, Project, Target, STALE};
use crate::transaction::{self, Transaction};
use hug_source::{
    adaptive::{self, settings},
    Symbol,
};
use serde_json::{json, Value};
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
    search: BTreeMap<(PathBuf, String), (String, String)>,
    module: Option<String>,
}

fn slash(path: &Path) -> Option<String> {
    Some(path.to_str()?.replace(std::path::MAIN_SEPARATOR, "/"))
}

impl Overview {
    pub(super) fn build(root: &Path, symbols: &mut [Symbol], directory: bool) -> Option<Self> {
        if symbols.len() < 2
            || symbols
                .iter()
                .any(|s| s.authored_surfaces.contains(&"page"))
        {
            return None;
        }
        let modules: BTreeSet<_> = symbols.iter().map(|s| &s.path).collect();
        if modules
            .iter()
            .any(|path| hug_source::has_page_declaration(path).unwrap_or(true))
        {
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
                        if package != PROJECT && !package.ends_with(".py") {
                            *scopes.entry(package.into()).or_default() += count;
                        }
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
        Self {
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
        )
        .ok()
    }

    fn view(
        &self,
        root: &Path,
        targets: &[Arc<Target>],
        scope: &str,
        fallback: bool,
    ) -> Result<Value, String> {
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
            Ok::<_, String>((model, origins, layout, order))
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
        let order = entries
            .iter()
            .take(order.len())
            .map(|e| &e["target"])
            .collect::<Vec<_>>();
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
        Ok(
            json!({"layout":model.layout,"entries":entries,"preference":preference.as_deref().unwrap_or(if scope==PROJECT {"auto"}else{"inherit"}),
            "warning":warning,"scope":scope,"scopes":scopes,"origins":origins,"order":order,"editable":self.module.is_none() && count>=2}),
        )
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

struct Review {
    scope: String,
    token: String,
    layout: String,
    order: Vec<usize>,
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
    pub(super) fn adaptive_scope(&self, scope: &str) -> Result<Value, String> {
        if !self.scope.recursive() {
            return Err(MISSING.into());
        }
        let targets = self.targets.lock().map_err(|_| STALE)?;
        let overview = self.overview.lock().map_err(|_| STALE)?;
        let mut view = overview
            .as_ref()
            .ok_or(MISSING)?
            .view(&self.root, &targets, scope, true)?;
        view["history"] = json!(self.arrangement.lock().map_err(|_| STALE)?.history());
        Ok(json!({"adaptive":view}))
    }

    pub(super) fn arrange(
        &self,
        scope: &str,
        layout: &str,
        order: &[usize],
        digest: Option<String>,
    ) -> Result<Value, String> {
        if !self.scope.recursive() {
            return Err("Open the project folder to change the application layout.".into());
        }
        let targets = self.targets.lock().map_err(|_| STALE)?;
        let mut state = self.arrangement.lock().map_err(|_| STALE)?;
        if let Some(token) = digest {
            if !state
                .pending
                .as_ref()
                .is_some_and(|review| review.token == token)
            {
                return Err(STALE.into());
            }
            let review = state.pending.take().ok_or(STALE)?;
            if review.scope != scope || review.layout != layout || review.order != order {
                return Err(STALE.into());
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
        let files = transaction::layout_sources(&self.root)?;
        let mut symbols = Vec::new();
        for (path, bytes) in &files {
            if path.extension().is_some_and(|ext| ext == "py") {
                let text =
                    std::str::from_utf8(bytes.as_deref().ok_or(STALE)?).map_err(|_| STALE)?;
                if hug_source::has_page_declaration_from_text(path, text).map_err(|_| STALE)? {
                    return Err("Use the authored page layout.".into());
                }
                symbols.extend(hug_source::symbols_from_text(path, text).map_err(|_| STALE)?);
            }
        }
        if symbols
            .iter()
            .any(|s| s.authored_surfaces.contains(&"page"))
        {
            return Err("Use the authored page layout.".into());
        }
        let keys = order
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
        let preference = match layout {
            "inherit" if scope != PROJECT => None,
            "auto" if scope == PROJECT => None,
            "auto" | "stack" | "grid" | "sidebar" => Some(layout),
            _ => return Err("Select a layout or reset to the inherited setting.".into()),
        };
        let candidate = settings::plan_scope(&symbols, text, scope, preference, &keys)?;
        if candidate == text {
            return Err("There are no project layout changes to save.".into());
        }
        let adaptive = Overview::relative(&symbols, Ok(candidate.clone()), None)
            .view(&self.root, &targets, scope, false)?;
        if adaptive["editable"] != true {
            return Err("Choose a project with at least two eligible forms.".into());
        }
        let tx = Transaction::layout(&self.root, before, Some(candidate.into_bytes()), files)?;
        let token = nonce()?;
        let response = json!({"adaptive":adaptive,"diff":diff(&tx)?,"digest":token});
        state.pending = Some(Review {
            scope: scope.into(),
            token,
            layout: layout.into(),
            order: order.to_vec(),
            tx,
        });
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
