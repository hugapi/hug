//! Create a new module only from hug's pure, typed proposal. No project
//! content supplied by the client is interpreted as Python or a disk path.
use super::stub_save::check_page_module;
use crate::{
    editor::{self, Project},
    history::{Direction, History as Store},
    pages::Mode,
    storage::Snapshot,
    transaction::{Change, Dependency, Transaction},
};
use hug_author::{Component, Intent, Workspace};
use hug_render::preview;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use similar::TextDiff;
use std::{
    collections::BTreeSet,
    path::{Path, PathBuf},
    sync::atomic::Ordering,
};

mod connected;
mod promotion;
pub use promotion::Promotion;

const STALE: &str =
    "The selected functions or the new file changed. Review the latest project before saving.";
const UNKNOWN: &str = "Select public functions in Python modules beside the new page.";
const INVALID: &str = "Check the proposed Python module and route.";
const REVIEW: &str = "Review the exact file and acknowledge its imports and access before saving.";

// Preserve the public page receipt format while binding a provider to
// every subsequent preview, review, undo and redo of a guarded page.
#[derive(serde::Deserialize, serde::Serialize)]
#[serde(untagged, deny_unknown_fields)]
pub(super) enum Draft {
    Public(Intent),
    Promoted {
        intent: Intent,
        promotion: Promotion,
    },
    Connected {
        intent: Intent,
        siblings: Vec<Intent>,
        navigation: Vec<(String, String)>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        include_controls: bool,
    },
    Configured {
        intent: Intent,
        actor: Option<hug_author::Target>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        filters: Vec<super::filters::Selection>,
    },
}
impl Draft {
    fn page(&self) -> &Intent {
        match self {
            Self::Public(intent)
            | Self::Promoted { intent, .. }
            | Self::Configured { intent, .. }
            | Self::Connected { intent, .. } => intent,
        }
    }
}
pub struct History {
    inverse: Transaction,
    pub target: usize,
    siblings: Vec<usize>,
    removing: bool,
    intent: Draft,
    remember: bool,
    reviewed: Option<String>,
}

impl History {
    fn verify(
        &self,
        project: &Project,
    ) -> Result<(hug_author::Proposal, Transaction, Option<Store>), String> {
        let targets = project.targets.lock().map_err(|_| STALE)?;
        for id in std::iter::once(&self.target).chain(&self.siblings) {
            let target = targets.get(*id).ok_or(STALE)?;
            if target.retired_by_scan || target.removed.load(Ordering::Relaxed) == self.removing {
                return Err(STALE.into());
            }
        }
        drop(targets);
        let (proposal, fresh) = project
            .candidate(&self.intent, self.removing)
            .map_err(|_| STALE)?;
        if fresh.digest() != self.inverse.digest() {
            return Err(STALE.into());
        }
        let Intent::CreatePage { path, .. } = self.intent.page();
        check_page_module(&project.root, path, self.removing)?;
        let store = if self.remember {
            let store = project.store()?.ok_or(STALE)?;
            store.load::<Draft>()?.ok_or(STALE)?.verify(&fresh)?;
            Some(store)
        } else {
            None
        };
        Ok((proposal, fresh, store))
    }

    fn remember(&mut self, store: Option<Store>, response: &mut Value) {
        if store.is_some_and(|store| store.record(&self.inverse, &self.intent).is_err()) {
            self.remember = false;
            response["history_warning"] = json!("The project change was saved. Restart history could not be updated. Check private storage or forget the previous record.");
        }
    }
}

// Only the verified declarations in this proposal enter the editor catalog.
// Recreate dormant entries from the same bytes when restoring redo after a restart.
fn generated(
    source: &Path,
    text: &str,
    pages: &[hug_source::PageLayout],
) -> Result<Vec<editor::Target>, String> {
    let symbols = hug_source::symbols_from_text(source, text)?;
    if symbols.is_empty()
        || symbols.len() != pages.len()
        || symbols
            .iter()
            .zip(pages)
            .any(|(s, p)| !s.public || s.name != p.name)
    {
        return Err(INVALID.into());
    }
    Ok(symbols.into_iter().map(editor::Target::from).collect())
}

pub(super) fn register(
    targets: &mut Vec<std::sync::Arc<editor::Target>>,
    pages: Vec<editor::Target>,
    dormant: bool,
) -> (usize, Vec<usize>) {
    let mut ids = Vec::with_capacity(pages.len());
    for page in pages {
        page.removed.store(dormant, Ordering::Relaxed);
        let id = targets
            .iter()
            .position(|t| t.source == page.source && t.name == page.name);
        let page = std::sync::Arc::new(page);
        if let Some(id) = id {
            targets[id] = page;
            ids.push(id);
        } else {
            ids.push(targets.len());
            targets.push(page);
        }
    }
    (ids.remove(0), ids)
}

// A lookup can expose collection labels or require a separate owner
// check, even though its public parameter looks like an integer.
pub(super) fn check_lookups(fields: &[hug_source::StaticField]) -> Result<(), String> {
    for field in fields {
        if field.reference {
            return Err("Review record lookups and their access requirements in Python before adding this form.".into());
        }
        check_lookups(&field.item_fields)?;
    }
    Ok(())
}

pub(super) fn check_public_forms(root: &hug_source::LayoutNode) -> Result<(), String> {
    if root.kind == "form" {
        check_lookups(root.form_fields())?;
    }
    for child in &root.children {
        check_public_forms(child)?;
    }
    Ok(())
}

fn sources(node: &Component, names: &mut BTreeSet<(String, String)>) {
    match node {
        Component::Column { children } | Component::Row { children } => {
            for child in children {
                sources(child, names);
            }
        }
        Component::Form { target, .. } | Component::Table { target, .. } => {
            names.insert((target.path.clone(), target.name.clone()));
        }
        _ => (),
    }
}

pub(super) fn diff(tx: &Transaction) -> Result<String, String> {
    diff_with_context(tx, 3)
}

pub(super) fn diff_with_context(tx: &Transaction, lines: usize) -> Result<String, String> {
    let mut result = String::new();
    for change in tx.changes() {
        let before = std::str::from_utf8(change.before.as_deref().unwrap_or_default())
            .map_err(|_| INVALID)?;
        let after = std::str::from_utf8(change.after.as_deref().unwrap_or_default())
            .map_err(|_| INVALID)?;
        let path = change.path.to_str().ok_or(INVALID)?;
        result.push_str(
            &TextDiff::from_lines(before, after)
                .unified_diff()
                .context_radius(if path == crate::transaction::LAYOUT {
                    0
                } else {
                    lines
                })
                .header(
                    if change.before.is_some() {
                        path
                    } else {
                        "/dev/null"
                    },
                    if change.after.is_some() {
                        path
                    } else {
                        "/dev/null"
                    },
                )
                .to_string(),
        );
    }
    Ok(result)
}

impl Project {
    // Limit discovery to visible, directly selectable sibling functions.
    // Revalidate the current binding and body shape with the shared planner.
    pub(super) fn actors(&self) -> Result<Value, String> {
        let targets = self.targets.lock().map_err(|_| STALE)?.clone();
        let mut files = std::collections::BTreeMap::new();
        let mut actors = Vec::new();
        for (target, t) in targets.iter().enumerate() {
            if t.removed.load(Ordering::Relaxed)
                || t.source.parent() != Some(&self.root)
                || t.fields != ["request"]
                || !t.surfaces.is_empty()
            {
                continue;
            }
            let Some(file) = t.source.file_name().and_then(|n| n.to_str()) else {
                continue;
            };
            if !files.contains_key(file) {
                let Ok(source) = Snapshot::read(&t.source)
                    .and_then(|s| s.source_bytes())
                    .and_then(|b| String::from_utf8(b).map_err(|_| UNKNOWN.into()))
                else {
                    continue;
                };
                let Ok(eligible) = hug_author::actor_candidates(Path::new(file), &source) else {
                    continue;
                };
                files.insert(file, eligible);
            }
            if let Some(line) = files[file].get(&t.name) {
                actors.push(json!({"target":target,"file":file,"name":t.name,"line":line}));
            }
        }
        Ok(Value::Array(actors))
    }
    pub(super) fn suggest_page(
        &self,
        path: &str,
        name: &str,
        route: &str,
        ids: &[usize],
    ) -> Result<Value, String> {
        if ids.is_empty() || ids.len() > 512 {
            return Err("Choose between 1 and 512 functions.".into());
        }
        let mut selected = Vec::with_capacity(ids.len());
        let mut names = BTreeSet::new();
        for id in ids {
            let item = self.target(*id)?;
            if item.source.parent() != Some(&self.root) {
                return Err(UNKNOWN.into());
            }
            let file = item
                .source
                .file_name()
                .and_then(|v| v.to_str())
                .ok_or(UNKNOWN)?;
            let target = hug_author::Target {
                path: file.into(),
                name: item.name.clone(),
            };
            names.insert((target.path.clone(), target.name.clone()));
            selected.push(target);
        }
        let (files, _) = self.inputs(names)?;
        editor::check_imports(&self.root, &files)?;
        let batch = hug_author::propose(&files, path, name, route, &selected)
            .map_err(|errors| errors.join(" "))?;
        if let Some(intent) = batch.intent.as_ref() {
            self.candidate(&Draft::Public(intent.clone()), false)?;
        }
        Ok(json!(batch))
    }

    fn workspace(
        &self,
        root: &Component,
        draft: &Draft,
    ) -> Result<(Workspace, Vec<Dependency>), String> {
        let mut names = BTreeSet::new();
        sources(root, &mut names);
        if let Draft::Connected { siblings, .. } = draft {
            for Intent::CreatePage { root, .. } in siblings {
                sources(root, &mut names);
            }
        }
        if let Draft::Configured {
            actor: Some(actor), ..
        } = draft
        {
            names.insert((actor.path.clone(), actor.name.clone()));
        }
        self.inputs(names)
    }
    fn inputs(
        &self,
        names: BTreeSet<(String, String)>,
    ) -> Result<(Workspace, Vec<Dependency>), String> {
        let mut remaining = 16usize * 1024 * 1024;
        let mut inputs = Workspace::new();
        let mut dependencies = Vec::new();
        let targets = self.targets.lock().map_err(|_| STALE)?;
        for (path, name) in names {
            if Path::new(&path).file_name().and_then(|v| v.to_str()) != Some(path.as_str()) {
                return Err(UNKNOWN.into());
            }
            let t = targets
                .iter()
                .find(|t| {
                    t.name == name
                        && !t.removed.load(Ordering::Relaxed)
                        && t.source.parent() == Some(&self.root)
                        && t.source.file_name().is_some_and(|s| s == path.as_str())
                })
                .ok_or(UNKNOWN)?;
            if inputs.contains_key(&path) {
                continue;
            }
            let snapshot = Snapshot::read(&t.source)?;
            let bytes = snapshot.source_bytes()?;
            remaining = remaining
                .checked_sub(bytes.len())
                .ok_or("Choose fewer source files for this page.")?;
            let text = String::from_utf8(bytes).map_err(|_| UNKNOWN)?;
            let relative = PathBuf::from(&path);
            dependencies.push((
                relative.with_extension("hug.toml"),
                snapshot.companion_bytes(),
            ));
            dependencies.push((relative, Some(text.as_bytes().to_vec())));
            inputs.insert(path, text);
        }
        Ok((inputs, dependencies))
    }

    // A trusted launch can supply a directory. Recording a page still
    // requires a separate affirmative choice when saving.
    fn store(&self) -> Result<Option<Store>, String> {
        std::env::var_os("HUG_DESIGNER_HISTORY_DIR")
            .or_else(|| std::env::var_os("GUIBUILDER_HISTORY_DIR"))
            .map(|path| Store::open(&self.root, Path::new(&path)))
            .transpose()
    }

    fn candidate(
        &self,
        intent: &Draft,
        removing: bool,
    ) -> Result<(hug_author::Proposal, Transaction), String> {
        let Intent::CreatePage {
            path, name, root, ..
        } = intent.page();
        let site = intent.site()?;
        let (inputs, deps) = self.workspace(root, intent)?;
        editor::check_imports(&self.root, &inputs)?;
        // Do not follow project links or inspect package contents. Local
        // modules or packages can otherwise shadow the proposed imports.
        for entry in std::fs::read_dir(&self.root).map_err(|_| STALE)? {
            let file = entry.map_err(|_| STALE)?.file_name();
            let file = file.to_string_lossy();
            if ["hug", "hug.py", "__init__.py"]
                .iter()
                .any(|key| file.eq_ignore_ascii_case(key))
                || inputs.keys().chain(std::iter::once(path)).any(|key| {
                    file.eq_ignore_ascii_case(key.trim_end_matches(".py"))
                        || (file.eq_ignore_ascii_case(key)
                            && ((key == path && !removing) || file != *key))
                })
            {
                return Err("Choose a standalone project and a new, unambiguous file name. Check for an existing module, package or local copy of hug.".into());
            }
        }
        let mut proposal = match intent {
            Draft::Configured {
                intent,
                actor,
                filters,
            } => {
                let initial = match actor {
                    Some(actor) => hug_author::plan_with_actor(&inputs, intent, actor),
                    None => hug_author::plan(&inputs, intent),
                };
                initial.and_then(|p| {
                    super::filters::apply(&inputs, intent, actor.as_ref(), p, filters)
                })
            }
            Draft::Public(intent) | Draft::Promoted { intent, .. } => {
                hug_author::plan(&inputs, intent)
            }
            Draft::Connected {
                intent, siblings, ..
            } => connected::plan(&inputs, intent, siblings, site.as_ref().ok_or(INVALID)?),
        }
        .map_err(|errors| errors.join(" "))?;
        if !matches!(intent, Draft::Configured { actor: Some(_), .. }) {
            for page in &proposal.pages {
                check_public_forms(&page.root)?;
            }
        }
        let page = proposal.pages.first().ok_or(INVALID)?;
        if site.is_none() && proposal.pages.len() != 1 {
            return Err(INVALID.into());
        }
        if proposal.files.len() != 1 || &page.name != name || inputs.contains_key(path) {
            return Err(INVALID.into());
        }
        let text = proposal.files.get(path).ok_or(INVALID)?;
        let tx = Transaction::prepare(
            &self.root,
            vec![Change {
                path: path.into(),
                before: removing.then(|| text.as_bytes().to_vec()),
                after: (!removing).then(|| text.as_bytes().to_vec()),
            }],
            deps,
        )?;
        if let Draft::Promoted { intent, promotion } = intent {
            let tx = tx.bind_layout()?;
            let mapping = promotion.check(
                &self.root,
                &inputs,
                intent,
                &tx,
                removing,
                &mut proposal.review,
            )?;
            let tx = if let Some(bytes) = mapping {
                tx.with_promotion_layout(bytes)?
            } else {
                tx
            };
            return Ok((proposal, tx));
        }
        Ok((proposal, tx))
    }

    pub(super) fn create(
        &self,
        intent: Draft,
        mode: Mode,
        digest: Option<String>,
        acknowledged: bool,
        remember: bool,
    ) -> Result<Value, String> {
        let Intent::CreatePage { path, name, .. } = intent.page();
        let (proposal, tx) = self.candidate(&intent, false)?;
        if !matches!(mode, Mode::Preview) {
            check_page_module(&self.root, path, false)?;
        }
        let page = proposal.pages.first().ok_or(INVALID)?;
        if matches!(mode, Mode::Save) {
            if !acknowledged || digest.as_deref() != Some(tx.digest()) {
                return Err(REVIEW.into());
            }
            // Same order for creation and reversal: session history,
            // optional private history directory, then project writer.
            let mut history = self.history.lock().map_err(|_| STALE)?;
            let store = if remember {
                Some(self.store()?.ok_or(
                    "Configure a private history directory before requesting restart history.",
                )?)
            } else {
                None
            };
            let pages = generated(
                &self.root.join(path),
                proposal.files.get(path).ok_or(INVALID)?,
                &proposal.pages,
            )?;
            let mut targets = self.targets.lock().map_err(|_| STALE)?;
            let inverse = tx.commit()?;
            let (target, siblings) = register(&mut targets, pages, false);
            drop(targets);
            let mut response = json!({"target":target});
            let mut entry = History {
                inverse,
                target,
                siblings,
                removing: true,
                intent,
                remember,
                reviewed: None,
            };
            entry.remember(store, &mut response);
            *history = Some(entry);
            return Ok(response);
        }
        let mut response = json!({"page":crate::pages::page_model(page),"html":preview::page(page),"settings":path,"name":name,"line":page.line});
        if let Some(site) = intent.site()? {
            response["html"] = json!(preview::page_with_site(page, &site)?);
            response["pages"] = json!(proposal
                .pages
                .iter()
                .map(crate::pages::page_model)
                .collect::<Vec<_>>());
            response["site"] = json!(site);
        }
        if matches!(mode, Mode::Review) {
            response["history_available"] = json!(matches!(self.store(), Ok(Some(_))));
            response["review"] = json!(proposal.review);
            response["digest"] = json!(tx.digest());
            response["diff"] = json!(diff(&tx)?);
        }
        Ok(response)
    }

    pub fn history_info(&self) -> Result<Value, String> {
        let mut slot = self.history.lock().map_err(|_| STALE)?;
        if let Some(entry) = slot.as_ref() {
            entry.verify(self)?;
        } else {
            let Some(store) = self.store()? else {
                return Ok(json!({}));
            };
            let Some(receipt) = store.load::<Draft>()? else {
                return Ok(json!({}));
            };
            let removing = receipt.direction == Direction::Undo;
            // Treat every stored value as untrusted. Resolve through the
            // original selection, then re-plan before exposing any metadata.
            let (proposal, inverse) = self
                .candidate(&receipt.intent, removing)
                .map_err(|_| STALE)?;
            receipt.verify(&inverse)?;
            let Intent::CreatePage { path, .. } = receipt.intent.page();
            check_page_module(&self.root, path, removing)?;
            let source = self.root.join(path);
            let mut targets = self.targets.lock().map_err(|_| STALE)?;
            let (target, siblings) = if removing {
                // Reject undo if even one of the routes falls outside this launch.
                let mut ids = Vec::new();
                for page in &proposal.pages {
                    let id = targets
                        .iter()
                        .position(|t| {
                            t.source == source
                                && t.name == page.name
                                && !t.retired_by_scan
                                && !t.removed.load(Ordering::Relaxed)
                        })
                        .ok_or(STALE)?;
                    ids.push(id);
                }
                (ids.remove(0), ids)
            } else {
                let pages = generated(
                    &source,
                    proposal.files.get(path).ok_or(STALE)?,
                    &proposal.pages,
                )?;
                if targets.iter().any(|t| {
                    t.source == source && (t.retired_by_scan || !t.removed.load(Ordering::Relaxed))
                }) {
                    return Err(STALE.into());
                }
                register(&mut targets, pages, true)
            };
            *slot = Some(History {
                inverse,
                target,
                siblings,
                removing,
                intent: receipt.intent,
                remember: true,
                reviewed: None,
            });
        }
        let entry = slot.as_ref().ok_or(STALE)?;
        Ok(json!({"target":entry.target,"removing":entry.removing}))
    }

    pub fn forget_history(&self) -> Result<Value, String> {
        let mut slot = self.history.lock().map_err(|_| STALE)?;
        if let Some(store) = self.store()? {
            store.forget()?;
        }
        *slot = None;
        Ok(json!({}))
    }

    // An undo is itself a source change. Resolve dependencies and collisions
    // again for both the review and save, including after a restart.
    pub fn history(&self, target: usize, digest: Option<String>) -> Result<Value, String> {
        let mut slot = self.history.lock().map_err(|_| STALE)?;
        let entry = slot.as_mut().filter(|h| h.target == target).ok_or(STALE)?;
        crate::transaction::begin_inverse(
            &mut entry.reviewed,
            digest.as_deref(),
            digest.is_some(),
        )?;
        let (mut proposal, fresh, store) = entry.verify(self)?;
        if digest.is_some() {
            let removed = entry.removing;
            let targets = self.targets.lock().map_err(|_| STALE)?;
            entry.inverse = fresh.commit()?;
            entry.removing = !removed;
            for id in std::iter::once(&target).chain(&entry.siblings) {
                targets
                    .get(*id)
                    .ok_or(STALE)?
                    .removed
                    .store(removed, Ordering::Relaxed);
            }
            drop(targets);
            let mut response = json!({"removed":removed,"target":target});
            entry.remember(store, &mut response);
            Ok(response)
        } else {
            // A receipt or an old tab's approval is never a fresh review.
            let mut nonce = [0; 16];
            getrandom::fill(&mut nonce).map_err(|_| REVIEW)?;
            let digest = format!(
                "{:x}",
                Sha256::new()
                    .chain_update(nonce)
                    .chain_update(fresh.digest())
                    .finalize()
            );
            let Intent::CreatePage { path, .. } = entry.intent.page();
            let page = proposal.pages.first().ok_or(STALE)?;
            let summary = if !entry.siblings.is_empty() {
                if entry.removing {
                    "Remove this entire file, all listed routes and their navigation. Check links and callers outside this folder."
                } else {
                    "Restore every listed page and its public navigation. Check the import and all routes before running."
                }
            } else if entry.removing {
                "Remove this entire file and its route. The notes below describe the current page. Check links and callers outside this folder, including dynamic imports."
            } else {
                "Restore the page and its route. Check the imports, access and effects before running the application."
            };
            proposal.review.insert(0, summary.into());
            let review = json!({
                "target": target, "removing": entry.removing, "digest": digest,
                "diff": diff(&fresh)?, "settings": path, "review": proposal.review,
                "html": (!entry.removing).then(|| preview::page(page)),
            });
            entry.reviewed = Some(digest);
            Ok(review)
        }
    }
}
