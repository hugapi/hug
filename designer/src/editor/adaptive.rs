//! Link hug's import-free application model to the editor's stable target IDs.
//! A card is a preview. Its presence grants no permission to run a function.
use super::{creation::diff, reversal::nonce, Project, Target, STALE};
use crate::transaction::{self, Transaction};
use hug_source::adaptive::settings;
use hug_source::{adaptive, Symbol};
use serde_json::{json, Value};
use std::{
    collections::BTreeMap,
    path::Path,
    sync::{atomic::Ordering, Arc},
};

pub(super) struct Overview {
    model: adaptive::Model,
    preference: String,
    warning: Option<String>,
    order: Vec<String>,
    search: BTreeMap<(std::path::PathBuf, String), (String, String)>,
}

impl Overview {
    // Use the same scan as the project picker. Retain no implementation,
    // example payloads, private inputs or absolute paths in the overview.
    pub(super) fn build(root: &Path, symbols: &mut [Symbol]) -> Option<Self> {
        if symbols.len() < 2
            || symbols
                .iter()
                .any(|s| s.authored_surfaces.contains(&"page"))
        {
            return None;
        }
        let modules: std::collections::BTreeSet<_> = symbols.iter().map(|s| &s.path).collect();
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
        for (symbol, relative) in symbols.iter_mut().zip(paths) {
            symbol.path = relative;
        }
        let bytes = transaction::read_layout(root);
        let planned = bytes.and_then(|data| {
            let text =
                std::str::from_utf8(data.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
            Self::relative(symbols, text)
        });
        let planned = planned.or_else(|problem| {
            let mut fallback = Self::relative(symbols, "")?;
            fallback.warning = Some(format!(
                "Showing automatic layout. Check hug.layout.toml before running. {problem}"
            ));
            Ok::<Self, String>(fallback)
        });
        for symbol in symbols {
            symbol.path = root.join(&symbol.path);
        }
        planned.ok()
    }

    fn relative(symbols: &[Symbol], text: &str) -> Result<Self, String> {
        let model = settings::project_with_settings(symbols, text)?;
        let (layout, order) = settings::preferences(text)?;
        let preference = layout.unwrap_or_else(|| "auto".into());
        let mut search = BTreeMap::new();
        for symbol in symbols {
            let relative = symbol.path.clone();
            if symbol.public && !symbol.name.starts_with('_') {
                let fields = symbol
                    .fields
                    .iter()
                    .map(|f| match &f.annotation {
                        Some(ty) => format!("{}: {ty}", f.name),
                        None => f.name.clone(),
                    })
                    .collect::<Vec<_>>()
                    .join(", ");
                search.insert(
                    (relative, symbol.name.clone()),
                    (
                        format!("({fields})").chars().take(1024).collect(),
                        symbol.doc.chars().take(512).collect(),
                    ),
                );
            }
        }
        Ok(Self {
            model,
            search,
            preference,
            warning: None,
            order,
        })
    }

    pub(super) fn describe(&self, root: &Path, targets: &[Arc<Target>]) -> Option<Value> {
        let mut ids = BTreeMap::new();
        for (id, target) in targets.iter().enumerate() {
            if target.removed.load(Ordering::Relaxed) {
                continue;
            }
            let path = target.source.strip_prefix(root).ok()?;
            if ids.insert((path, target.name.as_str()), id).is_some() {
                return None;
            }
        }
        // After a creation or removal, use the ordinary picker until a
        // fresh scan can establish the new membership and precedence.
        if ids.len() != self.model.entries.len() {
            return None;
        }
        let mut entries = Vec::new();
        for item in &self.model.entries {
            let id = ids.remove(&(item.path.as_path(), item.name.as_str()))?;
            let (signature, doc) = if item.eligible {
                let value = self.search.get(&(item.path.clone(), item.name.clone()))?;
                (value.0.as_str(), value.1.as_str())
            } else {
                ("", "")
            };
            entries.push(json!({
                "target":id, "file":item.path.to_str()?, "name":item.name,
                "eligible":item.eligible, "reason":item.reason, "cost":item.cost,
                "signature":signature, "doc":doc
            }));
        }
        let order = entries
            .iter()
            .take(self.order.len())
            .map(|e| &e["target"])
            .collect::<Vec<_>>();
        Some(
            json!({"layout":self.model.layout,"entries":entries,"preference":self.preference,
            "warning": self.warning,"order":order,"editable":self.model.entries.iter().filter(|e| e.eligible).count() >= 2}),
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
    pub(super) fn arrange(
        &self,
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
            if review.layout != layout || review.order != order {
                return Err(STALE.into());
            }
            state.inverse = Some(review.tx.commit()?);
            state.reviewed = None;
            state.redo = false;
            return Ok(json!({"saved":true}));
        }
        let files = transaction::layout_sources(&self.root)?;
        let mut symbols = Vec::new();
        for (path, bytes) in &files {
            if path.extension().is_some_and(|ext| ext == "py") {
                if hug_source::has_page_declaration(&self.root.join(path)).map_err(|_| STALE)? {
                    return Err("Use the authored page layout.".into());
                }
                let text =
                    std::str::from_utf8(bytes.as_deref().ok_or(STALE)?).map_err(|_| STALE)?;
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
        let candidate =
            settings::plan(&symbols, text, (layout != "auto").then_some(layout), &keys)?;
        if candidate == text {
            return Err("There are no project layout changes to save.".into());
        }
        let adaptive = Overview::relative(&symbols, &candidate)?
            .describe(&self.root, &targets)
            .ok_or(STALE)?;
        if adaptive["editable"] != true {
            return Err("Choose a project with at least two eligible forms.".into());
        }
        let tx = Transaction::layout(&self.root, before, Some(candidate.into_bytes()), files)?;
        let token = nonce()?;
        let response = json!({"adaptive":adaptive,"diff":diff(&tx)?,"digest":token});
        state.pending = Some(Review {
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
