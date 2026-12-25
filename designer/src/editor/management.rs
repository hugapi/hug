//! Explicit application operations have a separate review path. Their
//! destinations and current text come only from a selected discovered page.
use super::{Project, Target, STALE};
use crate::{
    pages::{self, Mode},
    storage::Snapshot,
    transaction::{Change, Dependency, Transaction},
};
use hug_author::{Component, Intent, Workspace};
use hug_render::preview;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeSet,
    path::Path,
    sync::{atomic::Ordering, Arc},
};

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    Site {
        #[serde(deserialize_with = "Option::deserialize")]
        site: Option<hug_render::Site>,
    },
    Route {
        route: String,
    },
    Insert {
        parent: Vec<usize>,
        index: usize,
        component: Box<Component>,
        #[serde(default)]
        repeat: bool,
    },
    InsertSection {
        parent: Vec<usize>,
        index: usize,
        section: String,
    },
    SetSectionText {
        section: String,
        path: Vec<usize>,
        value: String,
    },
    SetComponentKey {
        path: Vec<usize>,
        key: String,
    },
    RepairField {
        baseline: String,
        binding: String,
        old: String,
        new: String,
    },
    Rename {
        name: String,
    },
    Duplicate {
        name: String,
        route: String,
    },
    Remove,
    MoveComponent {
        path: Vec<usize>,
        parent: Vec<usize>,
        index: usize,
    },
    RemoveComponent {
        path: Vec<usize>,
    },
    Connect {
        path: Vec<usize>,
        binding: Option<String>,
    },
    Attach {
        intent: Box<Intent>,
        actor: Option<hug_author::Target>,
    },
}

const CHECK: &str =
    "Review the selected Python module, its routes and access before applying this change.";
const ACCESS: &str =
    "Check the page's access provider and imports in Python before changing controls or connections.";
const MODULE: &str = "Choose an unambiguous standalone page in this project.";
fn name(path: &Path) -> Result<&str, String> {
    path.file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| MODULE.to_owned())
}

pub(super) fn inputs(
    source_path: &Path,
    snapshot: &Snapshot,
) -> Result<(Workspace, Vec<Dependency>), String> {
    let path = name(source_path)?;
    let directory = source_path.parent().ok_or(MODULE)?;
    let original = snapshot.source_bytes()?;
    let mut files = Workspace::from([(
        path.to_owned(),
        std::str::from_utf8(&original)
            .map_err(|_| MODULE)?
            .to_owned(),
    )]);
    let mut dependencies = vec![(
        Path::new(path).with_extension("hug.toml"),
        snapshot.companion_bytes(),
    )];
    // Include siblings for reference checks even when there is no
    // direct import from the page. Keep their contents on the server.
    let mut remaining = 16usize * 1024 * 1024;
    let mut siblings = BTreeSet::new();
    for entry in std::fs::read_dir(directory).map_err(|_| MODULE)? {
        let sibling = entry.map_err(|_| MODULE)?.path();
        if sibling != source_path && sibling.extension().is_some_and(|e| e == "py") {
            siblings.insert(sibling);
        }
    }
    for sibling in siblings {
        let file = name(&sibling)?;
        let source = Snapshot::read(&sibling)?;
        let bytes = source.source_bytes()?;
        remaining = remaining
            .checked_sub(bytes.len())
            .ok_or("Choose a smaller project for cross-file review.")?;
        files.insert(
            file.into(),
            std::str::from_utf8(&bytes).map_err(|_| MODULE)?.to_owned(),
        );
        dependencies.push((file.into(), Some(bytes)));
        dependencies.push((
            Path::new(file).with_extension("hug.toml"),
            source.companion_bytes(),
        ));
    }
    check_imports(directory, &files)?;
    Ok((files, dependencies))
}

// A package, native extension or alternate spelling can win import
// resolution. Never descend into a sibling directory or follow links.
pub(crate) fn check_imports(directory: &Path, files: &Workspace) -> Result<(), String> {
    let mut names: BTreeSet<_> = files
        .keys()
        .filter_map(|key| key.strip_suffix(".py"))
        .map(str::to_ascii_lowercase)
        .collect();
    names.insert("hug".to_owned());
    for entry in std::fs::read_dir(directory).map_err(|_| MODULE)? {
        let entry = entry.map_err(|_| MODULE)?;
        let label = entry.file_name();
        let file = label.to_string_lossy();
        let lower = file.to_ascii_lowercase();
        if lower == "__init__.py" || lower == "hug.py" || lower == "hug" {
            return Err(MODULE.into());
        }
        if names.contains(&lower) && !entry.file_type().map_err(|_| MODULE)?.is_file() {
            return Err(MODULE.into());
        }
        if let Some((stem, ext)) = lower.split_once('.') {
            if names.contains(stem)
                && (ext
                    .rsplit('.')
                    .next()
                    .is_some_and(|suffix| matches!(suffix, "so" | "pyd"))
                    || (ext == "py" && !files.contains_key(file.as_ref())))
            {
                return Err(MODULE.into());
            }
        }
    }
    Ok(())
}

// Workspace analysis needs all siblings to find references. Only currently
// selected, public catalog targets may be used for new form or table bindings.
fn visible(target: &hug_author::Target, directory: &Path, targets: &[Arc<Target>]) -> bool {
    targets.iter().any(|item| {
        !item.removed.load(Ordering::Relaxed)
            && item.name == target.name
            && item.source.parent() == Some(directory)
            && item
                .source
                .file_name()
                .is_some_and(|name| name == target.path.as_str())
    })
}

fn selectable(root: &Component, directory: &Path, targets: &[Arc<Target>]) -> bool {
    match root {
        Component::Column { children } | Component::Row { children } => {
            children.iter().all(|c| selectable(c, directory, targets))
        }
        Component::Table { target, .. } | Component::Form { target, .. } => {
            visible(target, directory, targets)
        }
        _ => true,
    }
}

fn guarded(
    files: &Workspace,
    path: &str,
    text: &str,
    name: &str,
) -> Result<Option<hug_source::ActorPageLayout>, String> {
    let mut pages = hug_source::pages_with_actor_in_workspace(Path::new(path), text, files)?
        .into_iter()
        .filter(|p| p.layout.name == name);
    let page = pages.next();
    if pages.next().is_some() {
        return Err(ACCESS.into());
    }
    Ok(page)
}

// Missing guarded layout evidence can also mean a computed provider or
// unresolved import. Only a separately verified public route can use connect.
fn provider(
    files: &Workspace,
    path: &str,
    page: &str,
) -> Result<Option<hug_author::Target>, String> {
    let text = &files[path];
    let mut routes = hug_author::routes::inspect(path, text)?
        .into_iter()
        .filter(|route| route.name == page);
    let protected = routes
        .next()
        .and_then(|route| route.provider_declared)
        .ok_or(ACCESS)?;
    if routes.next().is_some() {
        return Err(ACCESS.into());
    }
    if !protected {
        return Ok(None);
    }
    let actor = guarded(files, path, text, page)?.ok_or(ACCESS)?.actor;
    Ok(Some(hug_author::Target {
        name: actor.name,
        path: actor.path,
    }))
}

/// An address change can reveal a computed argument on the same line
/// as the path. Require a literal page or an existing, verified provider.
/// Hug permits unannotated providers on whole-page edits only.
fn check_route(files: &Workspace, path: &str, page: &hug_source::PageLayout) -> Result<(), String> {
    fn literal(node: &hug_source::LayoutNode) -> bool {
        node.kind != "opaque" && node.children.iter().all(literal)
    }
    if page.route_span.is_none()
        || (!literal(&page.root)
            && hug_source::ActorPageLayout::existing(
                Path::new(path),
                &files[path],
                files,
                &page.name,
            )?
            .is_none())
    {
        return Err(
            "Check the page body, decorator and provider in Python before changing the route."
                .into(),
        );
    }
    Ok(())
}

pub(super) fn preview_page(
    files: &Workspace,
    path: &str,
    focus: Option<&str>,
    site: Option<&hug_render::Site>,
    affected: &[String],
) -> Result<Value, String> {
    let Some(name) = focus else {
        return Ok(json!({"page":null,"html":null,"settings":path, "site":site}));
    };
    let text = files.get(path).ok_or(CHECK)?;
    let catalog = hug_source::section_catalog(Path::new(path), text, files)?;
    let provider = |name: &str| catalog.guarded.iter().find(|p| p.layout.name == name);
    let resolved = provider(name);
    let page = resolved
        .map(|p| &p.layout)
        .or_else(|| catalog.pages.iter().find(|p| p.name == name))
        .ok_or(CHECK)?;
    let default = hug_render::Site::default();
    let style = site.unwrap_or(&default);
    let mut budget = 16usize * 1024 * 1024;
    let mut render = |name: &str| -> Result<String, String> {
        let actor = provider(name).map(|p| &p.actor);
        let html = preview::page_from_catalog(&catalog, style, name, actor)?;
        budget = budget.checked_sub(html.len()).ok_or(
            "The combined previews exceed 16 MiB. Edit this section in Python and check each page.",
        )?;
        Ok(html)
    };
    let html = render(name)?;
    let mut others = Vec::new();
    for name in affected {
        others.push(json!({"name":name, "html":render(name)?}));
    }
    let mut value =
        json!({"page":page,"html":html,"settings":path, "site":site, "affected":others});
    if let Some(guarded) = resolved {
        let actor = &guarded.actor;
        let source = if actor.path == path {
            text
        } else {
            files.get(&actor.path).ok_or(ACCESS)?
        };
        let prefix = source.get(..actor.definition.start).ok_or(ACCESS)?;
        let line = 1 + prefix.replace("\r\n", "\n").matches(['\r', '\n']).count();
        value["actor"] = json!({"path":actor.path,"name":actor.name,"line":line});
    }
    Ok(value)
}

// One page per editor session. Keep source bytes in memory only. A catalog
// refresh replaces the Arc, invalidating a stale browser's selection.
pub(super) struct Baseline {
    target: Arc<Target>,
    revision: String,
    files: Workspace,
    issued: Option<(String, Vec<Repair>)>,
    review: Option<String>,
}

#[derive(Serialize)]
struct Repair {
    baseline: String,
    binding: String,
    function: String,
    old: String,
    choices: BTreeSet<String>,
    clear: bool,
    focus: bool,
}

impl Baseline {
    fn choices(&self, current: &Workspace) -> Result<Vec<Repair>, String> {
        use hug_author::ImpactKind::*;
        let path = name(&self.target.source)?;
        let page = &self.target.name;
        let report = hug_author::reconcile(&self.files, current);
        let relevant = report
            .impacts
            .iter()
            .filter(|impact| impact.path == path && impact.page.as_ref() == Some(page));
        if relevant.clone().any(|impact| impact.kind == Review)
            || !relevant
                .clone()
                .any(|impact| matches!(impact.kind, StaleFocus | StaleClear))
        {
            return Ok(vec![]);
        }
        // Impact names refer to actions. A form binding distinguishes two
        // placements of the same action, each with its own success options.
        let previous =
            hug_source::pages_in_workspace(Path::new(path), &self.files[path], &self.files)?
                .into_iter()
                .find(|p| &p.name == page)
                .ok_or(STALE)?;
        let mut nodes = vec![&previous.root];
        let mut result = Vec::new();
        while let Some(node) = nodes.pop() {
            nodes.extend(node.children.iter().rev());
            let (Some(binding), Some(function)) = (&node.binding, &node.target) else {
                continue;
            };
            if node.kind != "form" {
                continue;
            }
            let action = relevant
                .clone()
                .filter(|i| i.function.as_ref() == Some(function));
            let fields = |added: bool| {
                action
                    .clone()
                    .filter(|i| {
                        if added {
                            matches!(i.kind, Added { .. })
                        } else {
                            i.kind == Removed
                        }
                    })
                    .filter_map(|i| i.input.clone())
                    .collect::<BTreeSet<_>>()
            };
            let choices = fields(true);
            if choices.is_empty() {
                continue;
            }
            for old in fields(false) {
                let uses = |property| {
                    node.properties
                        .get(property)
                        .is_some_and(|p| p.value.split(", ").any(|field| field == old))
                };
                let clear = uses("clear_on_success");
                let focus = uses("focus_on_success");
                if clear || focus {
                    result.push(Repair {
                        baseline: self.revision.clone(),
                        binding: binding.clone(),
                        function: function.clone(),
                        old,
                        choices: choices.clone(),
                        clear,
                        focus,
                    });
                }
            }
        }
        Ok(result)
    }
}

impl Project {
    // The source projection checks the helper body and public binding.
    // Launch scope still controls which helpers can be chosen for a new use.
    fn visible_sections(&self, selected: &Target) -> Result<BTreeSet<String>, String> {
        let targets = self.targets.lock().map_err(|_| STALE)?;
        Ok(targets
            .iter()
            .filter(|item| {
                item.source == selected.source
                    && !item.removed.load(Ordering::Relaxed)
                    && item.surfaces.is_empty()
            })
            .map(|item| item.name.clone())
            .collect())
    }

    pub(super) fn open_target(&self, id: usize) -> Result<Value, String> {
        let target = self.target(id)?;
        let document = target.open()?;
        self.present_target(target, document)
    }

    // A layout save returns an opened document too. Keep the same selection
    // scope and revision evidence whichever path supplied the document.
    pub(super) fn present_target(
        &self,
        target: Arc<Target>,
        mut document: Value,
    ) -> Result<Value, String> {
        if let Some(routes) = document
            .get_mut("site_routes")
            .and_then(Value::as_array_mut)
        {
            let visible = self.visible_pages(&target)?;
            routes.retain(|row| {
                row["name"]
                    .as_str()
                    .is_some_and(|name| visible.contains(name))
            });
        }
        if let Some(sections) = document.get_mut("sections").and_then(Value::as_array_mut) {
            let visible = self.visible_sections(&target)?;
            let pages = self.visible_pages(&target)?;
            sections.retain(|s| {
                s["name"]
                    .as_str()
                    .is_some_and(|name| visible.contains(name))
            });
            for section in sections {
                if let Some(uses) = section.get_mut("uses").and_then(Value::as_array_mut) {
                    let total = uses.len();
                    uses.retain(|u| u["page"].as_str().is_some_and(|name| pages.contains(name)));
                    if total != uses.len() {
                        section["partial"] = json!(true);
                    }
                }
            }
        }
        let mut slot = self.page_baseline.lock().map_err(|_| STALE)?;
        let previous = slot.take().filter(|b| Arc::ptr_eq(&b.target, &target));
        if document.get("page").is_none() || document.get("actor").is_some() {
            return Ok(document);
        }
        let snapshot = Snapshot::read(&target.source)?;
        let Ok((revision, files)) = pages::workspace(&target.source, &snapshot) else {
            return Ok(document);
        };
        if document["revision"] != revision {
            return Err(STALE.into());
        }
        if files.values().map(String::len).sum::<usize>() > 16 * 1024 * 1024
            || check_imports(target.source.parent().ok_or(MODULE)?, &files).is_err()
        {
            return Ok(document);
        }
        if let Some(mut prior) = previous.filter(|b| b.revision != revision) {
            let choices = prior.choices(&files)?;
            if !choices.is_empty() {
                document["field_repairs"] = json!(choices);
                prior.issued = Some((revision, choices));
                prior.review = None;
                *slot = Some(prior);
                return Ok(document);
            }
        }
        // An opaque or guarded open never establishes the earlier public
        // provenance needed for a repair, even after a restart.
        if document["readonly"].is_null() {
            let module = name(&target.source)?;
            if let Ok(hints) = hug_author::connection_hints(&files, module, &target.name) {
                if !hints.is_empty() {
                    document["connection_hints"] = json!(hints);
                }
            }
            *slot = Some(Baseline {
                target,
                revision,
                files,
                issued: None,
                review: None,
            });
        }
        Ok(document)
    }

    pub fn manage(
        &self,
        id: usize,
        revision: &str,
        op: Operation,
        mode: Mode,
        digest: Option<String>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        let selected = self.target(id)?;
        let path = name(&selected.source)?;
        let directory = selected.source.parent().ok_or(MODULE)?;
        let snapshot = Snapshot::read(&selected.source)?;
        if pages::revision(&selected.source, &snapshot)? != revision {
            return Err(STALE.into());
        }
        let (mut files, dependencies) = inputs(&selected.source, &snapshot)?;
        let page = &selected.name;
        let catalog = hug_source::section_catalog(Path::new(path), &files[path], &files)?;
        let guarded = catalog.guarded.iter().find(|p| &p.layout.name == page);
        let layout = guarded
            .map(|p| &p.layout)
            .or_else(|| catalog.pages.iter().find(|p| &p.name == page))
            .ok_or(MODULE)?;
        let mut affected = Vec::new();
        // Hold the active repair selection through commit. Opening another
        // target in a second window must retire any earlier review.
        let mut slot = if matches!(op, Operation::RepairField { .. }) {
            Some(self.page_baseline.lock().map_err(|_| STALE)?)
        } else {
            None
        };
        let mut focus = Some(page.as_str());
        let proposal = match &op {
            Operation::Site { site } => {
                if !super::site_routes(&files, path)?.iter().any(|r| r.name == *page) {
                    return Err("Choose a verified composed page before editing the site.".into());
                }
                self.edit_site(&selected, &files, path, site.as_ref())
            }
            Operation::Route { route } => {
                check_route(&files, path, layout)?;
                hug_author::change_route(&files, path, page, route)
            }
            Operation::RepairField { baseline, binding, old, new } => {
                let prior = slot.as_deref().and_then(Option::as_ref)
                    .filter(|b| Arc::ptr_eq(&b.target, &selected) && b.revision == *baseline).ok_or(STALE)?;
                let (issued, choices) = prior.issued.as_ref().ok_or(STALE)?;
                if issued != revision || !choices.iter().any(|choice| {
                    choice.binding == *binding && choice.old == *old && choice.choices.contains(new)
                }) {
                    return Err(STALE.into());
                }
                let (current, direct) = pages::workspace(&selected.source, &snapshot)?;
                if current != revision || direct.iter().any(|(key,value)| files.get(key) != Some(value)) {
                    return Err(STALE.into());
                }
                hug_author::repair_field(&prior.files, &direct, path, page, binding, old, new)
            }
            Operation::Rename { name } => {
                focus = Some(name);
                hug_author::rename_page(&files, path, page, name)
            }
            Operation::Duplicate { name, route } => {
                focus = Some(name);
                hug_author::duplicate_page(&files, path, page, name, route)
            }
            Operation::Remove => {
                focus = None;
                hug_author::remove_page(&files, path, page)
            }
            Operation::InsertSection { parent, index, section } => {
                if !self.visible_sections(&selected)?.contains(section)
                    || !catalog.sections.iter().any(|s| s.name == *section)
                {
                    return Err("Open the whole module and choose a visible section in this file.".into());
                }
                // Only the opt-in catalog identifies providers on pages
                // already using sections. Hug verifies this match again.
                let actor = guarded.map(|p| hug_author::Target {
                    path: p.actor.path.clone(),
                    name: p.actor.name.clone(),
                });
                hug_author::insert_section(&files, path, page, parent, *index, section, actor.as_ref())
            }
            Operation::SetSectionText {section, path: indices, value} => {
                let visible = self.visible_pages(&selected)?;
                let helper = catalog.sections.iter().find(|s| s.name == *section).ok_or(CHECK)?;
                let users: BTreeSet<_> = helper.uses.iter().map(|u| u.page.clone()).collect();
                if !self.visible_sections(&selected)?.contains(section)
                    || !users.contains(page) || !users.is_subset(&visible)
                {
                    return Err("Reopen the module and review every page that uses this section.".into());
                }
                affected.extend(users.into_iter().filter(|name| name != page));
                hug_author::set_section_text(&files, path, section, indices, value)
            }
            Operation::SetComponentKey { path: indices, key } => {
                let actor = provider(&files, path, page)?;
                hug_author::set_component_key(&files, path, page, indices, key, actor.as_ref())
            }
            Operation::Insert { parent, index, component, repeat } => {
                if !selectable(component, directory, &self.targets.lock().map_err(|_| STALE)?) {
                    return Err("Reopen the full project and choose a visible function in this folder.".into());
                }
                let actor = provider(&files, path, page)?;
                let insert = if *repeat {
                    hug_author::insert_repeated_component
                } else {
                    hug_author::insert_component
                };
                insert(&files, path, page, parent, *index, component, actor.as_ref())
            }
            Operation::MoveComponent { path: indices, parent, index } => {
                let actor = provider(&files, path, page)?;
                hug_author::move_component(&files, path, page, indices, parent, *index, actor.as_ref())
            }
            Operation::RemoveComponent { path: indices } => {
                let actor = provider(&files, path, page)?;
                hug_author::remove_component(&files, path, page, indices, actor.as_ref())
            }
            Operation::Connect {
                path: indices,
                binding,
            } => match provider(&files, path, page)? {
                None => hug_author::connect(&files, path, page, indices, binding.as_deref()),
                Some(actor) => hug_author::connect_with_actor(
                    &files, path, page, indices, binding.as_deref(), &actor,
                ).map(|mut proposal| {
                    proposal.review.push(format!(
                        "The page retains {} from {}. Review access to the refreshed data independently.",
                        actor.name, actor.path
                    ));
                    proposal
                }),
            },
            Operation::Attach { intent, actor } => {
                let Intent::CreatePage {
                    path: entry,
                    name,
                    root,
                    ..
                } = intent.as_ref();
                if entry != path {
                    return Err(MODULE.into());
                }
                let targets = self.targets.lock().map_err(|_| STALE)?;
                if !selectable(root, directory, &targets)
                    || actor
                        .as_ref()
                        .is_some_and(|a| !visible(a, directory, &targets))
                {
                    return Err(
                        "Reopen the full project to select public functions from sibling modules."
                            .into(),
                    );
                }
                drop(targets);
                focus = Some(name);
                match actor {
                    Some(actor) => hug_author::attach_with_actor(&files, intent, actor),
                    None => hug_author::attach_page(&files, intent),
                }
            }
        }
        .map_err(|e| e.join(" "))?;
        if proposal.files.len() != 1 {
            return Err(CHECK.into());
        }
        let after = proposal.files.get(path).ok_or(CHECK)?;
        // A shorter replacement can fit while the original exceeds the
        // combined preview limit. Verify the inverse before offering a save.
        if matches!(op, Operation::SetSectionText { .. }) && !matches!(mode, Mode::Preview) {
            let prior = super::existing_site(&files, path)?;
            preview_page(&files, path, focus, prior.as_ref(), &affected)?;
        }
        // Check the proposed source, including when another operation removes
        // or moves a page that an existing navigation link still names.
        let before = files.insert(path.to_owned(), after.clone()).ok_or(CHECK)?;
        let site = super::existing_site(&files, path)?;
        let tx = Transaction::prepare(
            directory,
            vec![Change {
                path: path.into(),
                before: Some(before.as_bytes().to_vec()),
                after: Some(after.as_bytes().to_vec()),
            }],
            dependencies,
        )?;
        let expected = if let Some(prior) = slot.as_deref_mut().and_then(Option::as_mut) {
            // A second review retires the previous confirmation even after
            // another window restores identical old and current file bytes.
            if matches!(mode, Mode::Save) && prior.review.is_none() {
                return Err(CHECK.into());
            }
            if matches!(mode, Mode::Review) {
                prior.review = Some(super::reversal::nonce()?);
            }
            format!(
                "{:x}",
                Sha256::new()
                    .chain_update(b"repair_field")
                    .chain_update(&prior.revision)
                    .chain_update(revision)
                    .chain_update(tx.digest())
                    .chain_update(prior.review.as_deref().unwrap_or_default())
                    .finalize()
            )
        } else if matches!(
            op,
            Operation::Site { .. } | Operation::SetSectionText { .. }
        ) {
            // A shared edit can produce identical module bytes when reviewed
            // through two different pages. Bind approval to the chosen page.
            format!(
                "{:x}",
                Sha256::new()
                    .chain_update(if matches!(op, Operation::Site { .. }) {
                        "site"
                    } else {
                        "section"
                    })
                    .chain_update(page)
                    .chain_update([0])
                    .chain_update(revision)
                    .chain_update(tx.digest())
                    .finalize()
            )
        } else {
            tx.digest().to_owned()
        };
        if matches!(mode, Mode::Save) {
            if digest.as_deref() != Some(&expected) || !acknowledged {
                return Err(CHECK.into());
            }
            if matches!(op, Operation::SetSectionText { .. }) {
                preview_page(&files, path, focus, site.as_ref(), &affected)?;
            }
            return self.commit_management(&selected, focus, tx, proposal.review, affected);
        }
        let mut response = preview_page(&files, path, focus, site.as_ref(), &affected)?;
        response["name"] = json!(focus);
        if matches!(mode, Mode::Review) {
            response["review"] = json!(proposal.review);
            response["diff"] = json!(similar::TextDiff::from_lines(&before, after)
                .unified_diff()
                .context_radius(0)
                .to_string());
            response["digest"] = json!(expected);
        }
        Ok(response)
    }

    // Indices survive additions and removals. Another tab cannot silently
    // start editing a different target when its selected page disappears.
    pub(super) fn refresh_module(&self, path: &Path, focus: Option<&str>) -> Result<Value, String> {
        let available = hug_source::discover_file(path.parent().ok_or(MODULE)?, path)?;
        let mut targets = self.targets.lock().map_err(|_| STALE)?;
        let mut next = None;
        let mut visible = BTreeSet::new();
        for target in targets.iter().filter(|t| t.source == *path) {
            if !target.removed.swap(true, Ordering::Relaxed) {
                visible.insert(target.name.clone());
            }
        }
        for symbol in available
            .into_iter()
            .filter(|s| s.public && s.path == *path)
        {
            let requested = focus == Some(symbol.name.as_str());
            let index = targets
                .iter()
                .position(|t| t.source == *path && t.name == symbol.name);
            if !requested && !visible.contains(&symbol.name) {
                continue;
            }
            let target = Arc::new(Target::from(symbol));
            let index = if let Some(index) = index {
                targets[index] = target;
                index
            } else {
                targets.push(target);
                targets.len() - 1
            };
            if requested {
                next = Some(index);
            }
        }
        Ok(json!({"target":next}))
    }
}
