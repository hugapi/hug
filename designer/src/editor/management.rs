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
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeSet,
    path::Path,
    sync::{atomic::Ordering, Arc},
};

mod detach;
mod fields;
pub(super) use fields::Baseline;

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
        #[serde(default)]
        arguments: std::collections::BTreeMap<String, String>,
    },
    SetSectionArgument {
        path: Vec<usize>,
        parameter: String,
        value: String,
    },
    ParameterizeSection {
        section: String,
        path: Vec<usize>,
        parameter: String,
    },
    SetSectionText {
        section: String,
        path: Vec<usize>,
        value: String,
    },
    CopyComponent {
        path: Vec<usize>,
        parent: Vec<usize>,
        index: usize,
    },
    DetachSection {
        path: Vec<usize>,
    },
    ExtractSection {
        path: Vec<usize>,
        name: String,
    },
    SetDisplay {
        path: Vec<usize>,
        property: String,
        #[serde(deserialize_with = "Option::deserialize")]
        value: Option<String>,
    },
    SetImage {
        path: Vec<usize>,
        image_path: String,
        alt: String,
    },
    SetLink {
        path: Vec<usize>,
        label: String,
        destination: String,
    },
    SetTableFilters {
        path: Vec<usize>,
        filters: Vec<String>,
    },
    SetTableOptions {
        path: Vec<usize>,
        columns: Vec<String>,
        page_size: u8,
        #[serde(deserialize_with = "Option::deserialize")]
        refresh_every: Option<u32>,
    },
    SetSuccessDestination {
        path: Vec<usize>,
        #[serde(deserialize_with = "Option::deserialize")]
        destination: Option<String>,
    },
    SetRowEdit {
        path: Vec<usize>,
        #[serde(deserialize_with = "Option::deserialize")]
        edit: Option<hug_author::RowEdit>,
    },
    SetFormSuccess {
        path: Vec<usize>,
        clear_on_success: Vec<String>,
        #[serde(deserialize_with = "Option::deserialize")]
        focus_on_success: Option<String>,
    },
    SetComponentKey {
        path: Vec<usize>,
        key: String,
    },
    RepairFormSection {
        section: String,
        old: String,
        new: String,
    },
    RepairFields {
        baseline: String,
        choices: Vec<fields::Selection>,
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
    SetTableEvents {
        path: Vec<usize>,
        refresh: Vec<String>,
        #[serde(deserialize_with = "Option::deserialize")]
        invalidate: Option<String>,
    },
    Connect {
        path: Vec<usize>,
        binding: Option<String>,
    },
    Attach {
        intent: Box<Intent>,
        #[serde(default)]
        filters: Vec<super::filters::Selection>,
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
    let files = Workspace::from([(
        path.to_owned(),
        std::str::from_utf8(&original)
            .map_err(|_| MODULE)?
            .to_owned(),
    )]);
    let dependencies = vec![(
        Path::new(path).with_extension("hug.toml"),
        snapshot.companion_bytes(),
    )];
    siblings(directory, Some(source_path), files, dependencies)
}

pub(crate) fn workspace_inputs(directory: &Path) -> Result<(Workspace, Vec<Dependency>), String> {
    siblings(directory, None, Workspace::new(), Vec::new())
}

fn siblings(
    directory: &Path,
    source_path: Option<&Path>,
    mut files: Workspace,
    mut dependencies: Vec<Dependency>,
) -> Result<(Workspace, Vec<Dependency>), String> {
    // Include siblings for reference checks even when there is no
    // direct import from the page. Keep their contents on the server.
    let mut remaining = 16usize * 1024 * 1024;
    let mut siblings = BTreeSet::new();
    for entry in std::fs::read_dir(directory).map_err(|_| MODULE)? {
        let sibling = entry.map_err(|_| MODULE)?.path();
        if Some(sibling.as_path()) != source_path && sibling.extension().is_some_and(|e| e == "py")
        {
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
    let imports = crate::transaction::ModuleNames::new(files.keys());
    for entry in std::fs::read_dir(directory).map_err(|_| MODULE)? {
        let entry = entry.map_err(|_| MODULE)?;
        if !imports.unambiguous(&entry.file_name(), || {
            entry.file_type().is_ok_and(|kind| kind.is_file())
        }) {
            return Err(MODULE.into());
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

fn link_destinations<'a>(root: &'a Component, paths: &mut BTreeSet<&'a str>) {
    match root {
        Component::Column { children } | Component::Row { children } => {
            for child in children {
                link_destinations(child, paths);
            }
        }
        Component::Link { path, .. } => {
            paths.insert(path);
        }
        _ => (),
    }
}

// A call is a leaf. Revisit its definition in the same snapshot
// before trusting links in a copied parent or detached use.
fn placement_links<'a>(
    root: &'a hug_source::LayoutNode,
    sections: &'a [hug_source::Section],
    destinations: &mut BTreeSet<&'a str>,
) -> Result<(), String> {
    let mut todo = vec![root];
    while let Some(node) = todo.pop() {
        match node.kind.as_str() {
            "section" => {
                let name = &node.properties.get("section").ok_or(CHECK)?.value;
                let shared = sections.iter().find(|s| s.name == *name).ok_or(CHECK)?;
                placement_links(&shared.root, &[], destinations)?;
            }
            "link" => {
                destinations.insert(&node.properties.get("path").ok_or(CHECK)?.value);
            }
            _ => todo.extend(&node.children),
        }
    }
    Ok(())
}

fn visible_links(node: &Value, routes: &BTreeSet<String>) -> bool {
    if node["kind"] == "link" {
        return node["properties"]["path"]["value"]
            .as_str()
            .is_some_and(|path| routes.contains(path));
    }
    node["children"]
        .as_array()
        .is_none_or(|items| items.iter().all(|child| visible_links(child, routes)))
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
pub(crate) fn provider(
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

// Visible pages alone omit other claims, including parameterized API routes.
// Check both sides of the selected registration without exposing other routes.
fn check_address(
    claims: &[hug_author::routes::Route],
    name: &str,
    address: &str,
) -> Result<(), String> {
    let own = claims
        .iter()
        .position(|r| r.name == name && r.path == address && !r.asset_prefix)
        .ok_or(CHECK)?;
    hug_author::routes::check_page(address, &claims[..own])
        .and_then(|()| hug_author::routes::check_page(address, &claims[own + 1..]))
        .map_err(|_| "Choose a page whose address does not overlap another route.".into())
}

/// An address change can reveal a computed argument on the same line
/// as the path. Require a literal page or an existing, verified provider.
/// hug permits unannotated providers on whole-page edits only.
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

// Return only the helpers used on this page. A review never needs
// docstrings, definitions from unrelated helpers, or other call sites.
fn model(
    catalog: &hug_source::TableSectionCatalog,
    site: Option<&hug_render::Site>,
    name: &str,
    visible: &BTreeSet<String>,
    budget: &mut usize,
) -> Result<Value, String> {
    let guarded = catalog.guarded.iter().find(|p| p.layout.name == name);
    let page = guarded
        .map(|p| &p.layout)
        .or_else(|| catalog.pages.iter().find(|p| p.name == name))
        .ok_or(CHECK)?;
    let sections = catalog
        .sections
        .iter()
        .chain(
            catalog
                .tables
                .iter()
                .filter(|t| guarded.is_some() || !t.reader.receives_actor)
                .map(|t| &t.section),
        )
        .chain(
            catalog
                .forms
                .iter()
                .filter(|f| guarded.is_some() || !f.writer.receives_actor)
                .map(|f| &f.section),
        )
        .filter(|s| visible.contains(&s.name))
        .filter_map(|s| {
            let uses: Vec<_> = s
                .uses
                .iter()
                .filter(|u| u.page == name)
                .map(|u| json!({"page":u.page,"path":u.path}))
                .collect();
            (!uses.is_empty())
                .then(|| json!({"name":s.name, "root":pages::section_model(&s.root), "uses":uses}))
        })
        .collect::<Vec<_>>();
    let mut result = json!({"page":pages::page_model(page),"site":site,"sections":sections,"guarded":guarded.is_some()});
    let html = preview::page_from_table_catalog(
        catalog,
        site.unwrap_or(&hug_render::Site::default()),
        name,
        guarded.map(|p| &p.actor),
    )?;
    *budget = budget
        .checked_sub(html.len() + result.to_string().len())
        .ok_or(
            "The combined previews exceed 16 MiB. Edit this section in Python and check each page.",
        )?;
    result["html"] = Value::String(html);
    Ok(result)
}

pub(crate) fn preview_page(
    visible: &BTreeSet<String>,
    files: &Workspace,
    path: &str,
    focus: Option<&str>,
    site: Option<&hug_render::Site>,
    affected: &[(String, String)],
) -> Result<Value, String> {
    let Some(name) = focus else {
        return Ok(json!({"page":null,"html":null,"settings":path, "site":site}));
    };
    let text = files.get(path).ok_or(CHECK)?;
    let catalog = hug_source::control_section_catalog(Path::new(path), text, files)?;
    let resolved = catalog.guarded.iter().find(|p| p.layout.name == name);
    let mut budget = 16usize * 1024 * 1024;
    let mut value = model(&catalog, site, name, visible, &mut budget)?;
    let mut others = Vec::new();
    for (file, name) in affected.iter().filter(|(file, _)| file == path) {
        let mut sibling = model(&catalog, site, name, visible, &mut budget)?;
        sibling["name"] = json!(name);
        sibling["file"] = json!(file);
        others.push(sibling);
    }
    for group in affected.chunk_by(|a, b| a.0 == b.0) {
        let file = &group[0].0;
        if file == path {
            continue;
        }
        let other = hug_source::control_section_catalog(
            Path::new(file),
            files.get(file).ok_or(CHECK)?,
            files,
        )?;
        let other_site = super::existing_site(files, file)?.unwrap_or_default();
        for (_, name) in group {
            if other.guarded.iter().any(|p| p.layout.name == *name) {
                return Err(ACCESS.into());
            }
            // Cross-file repairs never grant access to another module's helper catalog.
            let mut sibling = model(
                &other,
                Some(&other_site),
                name,
                &BTreeSet::new(),
                &mut budget,
            )?;
            sibling["name"] = json!(name);
            sibling["file"] = json!(file);
            others.push(sibling);
        }
    }
    value["settings"] = json!(path);
    value["affected"] = Value::Array(others);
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

// A page copy keeps local bindings intact. A component copy has to
// recreate them, so only a single self-contained writer edge can move
// with each table. The author planner checks membership and remaps it.
#[derive(Default)]
struct CopyReview<'a> {
    success: BTreeSet<&'a str>,
    notes: Vec<String>,
}

impl<'a> CopyReview<'a> {
    fn inspect(
        &mut self,
        root: &'a hug_source::LayoutNode,
        text: &str,
        sections: &BTreeSet<String>,
        component: bool,
        destinations: &mut BTreeSet<&'a str>,
    ) -> Result<(), String> {
        let mut pending = vec![root];
        while let Some(node) = pending.pop() {
            let props = &node.properties;
            match node.kind.as_str() {
                "section" | "table_section" | "form_section" => {
                    if !sections.contains(&props.get("section").ok_or(CHECK)?.value) {
                        return Err("Open the full module to copy a shared section.".into());
                    }
                    if node.kind != "section" {
                        return Err("Review shared readers and writers in Python before copying this layout.".into());
                    }
                }
                "table" => {
                    if props.contains_key("notify_peers") {
                        return Err(
                            "Review the audience before copying shared notices in Python.".into(),
                        );
                    }
                    if component {
                        for key in ["refresh_on", "invalidate_on"] {
                            if let Some(edge) = props.get(key) {
                                // The normalized event hides a one-item tuple.
                                if text
                                    .get(edge.span.start..edge.span.end)
                                    .ok_or(CHECK)?
                                    .contains(',')
                                {
                                    return Err("Copy tables with grouped events in Python.".into());
                                }
                            }
                        }
                    } else {
                        self.notes.push("Opening the new page makes an additional read for this table. Check access to the shared reader.".into());
                        if let Some(interval) = props.get("refresh_every") {
                            self.notes.push(format!(
                                "The new page also polls every {} seconds.",
                                interval.value
                            ));
                        }
                    }
                }
                "form" => {
                    super::creation::check_lookups(node.form_fields())?;
                    if let Some(route) = props.get("navigate_on_success") {
                        destinations.insert(&route.value);
                        self.success.insert(&route.value);
                    }
                }
                _ => (),
            }
            if component
                && (node.library_target.is_some()
                    || node.row_edit.is_some()
                    || matches!(node.kind.as_str(), "opaque" | "actor_text"))
            {
                return Err("Review library bindings, row edits and dynamic content in Python before copying.".into());
            }
            pending.extend(&node.children);
        }
        Ok(())
    }
}

// Mirror the live renderer's placement check on the reparsed proposal.
// An explicit container key starts a separate namespace, so a bare page
// placement must never match the suffix of a nested control ID.
fn check_table_result(
    text: &str,
    file: &str,
    page: &str,
    mut node: &hug_source::LayoutNode,
    path: &[usize],
) -> Result<(), String> {
    for &index in path {
        if node.properties.contains_key("key") {
            return Ok(());
        }
        node = node.children.get(index).ok_or(CHECK)?;
    }
    if node.kind != "table" {
        return Err(CHECK.into());
    }
    let key = node
        .properties
        .get("key")
        .map(|p| p.value.as_str())
        .or(node.target.as_deref())
        .ok_or(CHECK)?;
    let layers = hug_source::adaptive::appearance::placements(text, file, page)
        .map_err(|_| "Check hug.layout.toml before editing this table.")?;
    if layers.get(key).is_some_and(|layer| {
        layer.result.is_some() && (layer.columns != node.fields || node.row_edit.is_some())
    }) {
        return Err(
            "Reset this table’s result view before changing column order or enabling row editing."
                .into(),
        );
    }
    Ok(())
}

impl Project {
    // The source projection checks the helper body and public binding.
    // Launch scope still controls which helpers can be chosen for a new use.
    pub(super) fn visible_sections(&self, selected: &Target) -> Result<BTreeSet<String>, String> {
        self.sections_in(&selected.source)
    }

    pub(super) fn sections_in(&self, source: &Path) -> Result<BTreeSet<String>, String> {
        let targets = self.targets.lock().map_err(|_| STALE)?;
        Ok(targets
            .iter()
            .filter(|item| {
                item.source == source
                    && !item.removed.load(Ordering::Relaxed)
                    && item.surfaces.is_empty()
            })
            .map(|item| item.name.clone())
            .collect())
    }

    pub(super) fn open_target(&self, id: usize) -> Result<Value, String> {
        let target = self.target(id)?;
        let mut document = target.open()?;
        if let Some(line) = document["revision"]
            .as_str()
            .and_then(|revision| self.unfinished_line(id, revision))
        {
            document["body_line"] = json!(line);
        }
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
            let all = routes.len();
            let in_scope = |row: &Value| {
                row["name"]
                    .as_str()
                    .is_some_and(|name| visible.contains(name))
            };
            routes.retain(in_scope);
            let restricted = routes.len() != all;
            if let Some(incoming) = document
                .get_mut("incoming_navigation")
                .and_then(Value::as_array_mut)
            {
                let helpers = self.visible_sections(&target)?;
                incoming.retain(|edge| {
                    in_scope(edge)
                        && edge
                            .get("section")
                            .is_none_or(|s| s.as_str().is_some_and(|name| helpers.contains(name)))
                });
            }
            if restricted && document.get("website").is_some() {
                document.as_object_mut().unwrap().remove("website");
                document["website_error"] = json!(super::website::SCOPE);
            }
        }
        let routes = document["site_routes"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(|row| row["route"].as_str().map(str::to_owned))
            .collect();
        if let Some(sections) = document.get_mut("sections").and_then(Value::as_array_mut) {
            let visible = self.visible_sections(&target)?;
            let pages = self.visible_pages(&target)?;
            sections.retain(|s| {
                s["name"]
                    .as_str()
                    .is_some_and(|name| visible.contains(name))
                    && visible_links(&s["root"], &routes)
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
        if document.get("page").is_some() {
            // Include only this page and its ancestors. Parse errors could
            // disclose unrelated page names or values from other scopes.
            let layers = crate::transaction::read_layout(&self.root).and_then(|bytes| {
                let file = target.source.strip_prefix(&self.root).map_err(|_| STALE)?;
                let file = file
                    .to_str()
                    .ok_or(STALE)?
                    .replace(std::path::MAIN_SEPARATOR, "/");
                let text =
                    std::str::from_utf8(bytes.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
                let layers =
                    hug_source::adaptive::appearance::cascade(text, &file, Some(&target.name))?;
                super::page_styles::placement_appearance(&mut document, text, &file, &target.name)?;
                if document["page"]["root"]["kind"]
                    .as_str()
                    .is_some_and(|kind| kind != "opaque")
                {
                    document["layout_revision"] =
                        json!(super::page_styles::stamp(bytes.as_deref()));
                }
                Ok::<_, String>(layers)
            });
            match layers {
                Ok(layers) => document["appearance"] = json!(layers),
                Err(_) => {
                    document["appearance_error"] = json!(
                    "Cannot verify hug.layout.toml. The comparison omits its appearance settings."
                )
                }
            }
        }
        let mut slot = self.page_baseline.lock().map_err(|_| STALE)?;
        let previous = slot.take().filter(|b| Arc::ptr_eq(&b.target, &target));
        if document.get("page").is_none() || document.get("actor").is_some() {
            return Ok(document);
        }
        let snapshot = Snapshot::read(&target.source)?;
        let Ok((revision, mut files)) = pages::workspace(&target.source, &snapshot) else {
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
            if prior
                .present(self, &mut files, &revision, &mut document)
                .unwrap_or(false)
            {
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
            *slot = Baseline::capture(self, target, revision, files);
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
        let catalog = hug_source::control_section_catalog(Path::new(path), &files[path], &files)?;
        let guarded = catalog.guarded.iter().find(|p| &p.layout.name == page);
        let layout = guarded
            .map(|p| &p.layout)
            .or_else(|| catalog.pages.iter().find(|p| &p.name == page))
            .ok_or(MODULE)?;
        if layout
            .route
            .as_deref()
            .is_some_and(|path| !hug_source::literal_route(path))
        {
            return Err("Edit a parameterized page in Python.".into());
        }
        // The planner sees the entire module. A restricted launch may
        // choose only destinations offered in this editor session.
        let mut destinations = BTreeSet::new();
        let mut copy = CopyReview::default();
        match &op {
            Operation::SetLink { destination, .. }
            | Operation::SetSuccessDestination {
                destination: Some(destination),
                ..
            } => {
                destinations.insert(destination.as_str());
            }
            Operation::CopyComponent { .. } | Operation::Duplicate { .. } => {
                let mut source = &layout.root;
                if let Operation::CopyComponent { path, .. } = &op {
                    for &index in path {
                        source = source.children.get(index).ok_or(CHECK)?;
                    }
                }
                placement_links(source, &catalog.sections, &mut destinations)?;
                copy.inspect(
                    source,
                    &files[path],
                    &self.visible_sections(&selected)?,
                    matches!(op, Operation::CopyComponent { .. }),
                    &mut destinations,
                )?;
            }
            Operation::Route { .. } => {
                placement_links(&layout.root, &catalog.sections, &mut destinations)?;
            }
            Operation::InsertSection { section, .. }
            | Operation::SetSectionText { section, .. }
            | Operation::ParameterizeSection { section, .. } => {
                if let Some(shared) = catalog.sections.iter().find(|s| s.name == *section) {
                    placement_links(&shared.root, &[], &mut destinations)?;
                }
            }
            Operation::ExtractSection { path, .. }
            | Operation::DetachSection { path }
            | Operation::SetSectionArgument { path, .. }
            | Operation::MoveComponent { path, .. } => {
                let mut source = &layout.root;
                for &index in path {
                    source = source.children.get(index).ok_or(CHECK)?;
                }
                placement_links(source, &catalog.sections, &mut destinations)?;
            }
            Operation::Insert { component, .. } => link_destinations(component, &mut destinations),
            Operation::Attach { intent, .. } => {
                let Intent::CreatePage { root, .. } = intent.as_ref();
                link_destinations(root, &mut destinations);
            }
            _ => (),
        }
        if !destinations.is_empty() {
            let visible = self.visible_pages(&selected)?;
            let routes = super::site_routes(&files, path)?;
            let claims = hug_author::routes::inspect(path, &files[path])?;
            for route in routes {
                if visible.contains(&route.name) && destinations.contains(route.route.as_str()) {
                    check_address(&claims, &route.name, &route.route)?;
                    if copy.success.contains(route.route.as_str()) {
                        if guarded.is_some() || route.guarded || route.name == *page {
                            return Err(
                                "Success navigation requires two distinct public pages.".into()
                            );
                        }
                        copy.notes.push(format!("After a successful submission Flutter opens {}. Check destination reads. A failed visit never retries the write.", route.route));
                    }
                    destinations.remove(route.route.as_str());
                }
            }
            if !destinations.is_empty() {
                return Err(
                    "Open the full file and choose an existing page in this module.".into(),
                );
            }
        }
        let mut affected = Vec::new();
        // Hold the active repair selection through commit. Opening another
        // target in a second window must retire any earlier review.
        let mut slot = if matches!(
            op,
            Operation::RepairField { .. } | Operation::RepairFields { .. }
        ) {
            Some(self.page_baseline.lock().map_err(|_| STALE)?)
        } else {
            None
        };
        let shared_edit = matches!(
            op,
            Operation::SetSectionText { .. }
                | Operation::ParameterizeSection { .. }
                | Operation::RepairFormSection { .. }
        );
        let mut focus = Some(page.as_str());
        let mut proposal = match &op {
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
            Operation::RepairField { .. } | Operation::RepairFields { .. } => {
                let prior = slot.as_deref().and_then(Option::as_ref)
                    .filter(|b| Arc::ptr_eq(&b.target, &selected)).ok_or(STALE)?;
                Ok(prior.propose(self,revision,&files,&op,&mut affected)?)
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
            Operation::RepairFormSection {section,old,new} => {
                // Stale field names can hide the whole helper from the old catalog.
                // Verify the complete proposed audience before exposing any previews.
                if !self.visible_sections(&selected)?.contains(section) {
                    return Err("Open the full module and choose a visible form helper.".into());
                }
                let visible = self.visible_pages(&selected)?;
                let plan = hug_author::repair_form_section(&files,path,section,old,new)
                    .map_err(|errors|errors.join(" "))?;
                if !plan.pages.iter().any(|p| &p.name == page)
                    || plan.pages.iter().any(|p| !visible.contains(&p.name)) {
                    return Err("Open the full module on a page that uses this form.".into());
                }
                affected.extend(plan.pages.iter().filter(|p| &p.name != page)
                    .map(|p|(path.to_owned(),p.name.clone())));
                Ok(plan)
            }
            Operation::InsertSection { parent, index, section, arguments } => {
                let form = catalog.forms.iter().find(|f| f.section.name == *section);
                let table = catalog.tables.iter().any(|t| t.section.name == *section);
                if !self.visible_sections(&selected)?.contains(section)
                    || form.is_none() && !table && !catalog.sections.iter().any(|s| s.name == *section)
                {
                    return Err("Open the whole module and choose a visible section in this file.".into());
                }
                // Only the opt-in catalog identifies providers on pages
                // already using sections. hug verifies this match again.
                let actor = guarded.map(|p| hug_author::Target {
                    path: p.actor.path.clone(),
                    name: p.actor.name.clone(),
                });
                let insert = if let Some(form) = form {
                    // The call itself is a leaf. Check the helper's verified body.
                    if actor.is_none() {
                        super::creation::check_public_forms(&form.section.root)?;
                    }
                    hug_author::insert_form_section
                } else if table { hug_author::insert_table_section } else { hug_author::insert_section_with_args };
                insert(
                    &files, path, page, parent, *index, section, arguments, actor.as_ref()
                )
            }
            Operation::SetSectionArgument { path: placement, parameter, value } => {
                // Resolve a use from this page only. The client cannot choose a
                // different definition by supplying a helper name or a span.
                let visible = self.visible_sections(&selected)?;
                let matches = |s: &hug_source::Section| visible.contains(&s.name)
                    && s.uses.iter().any(|u| u.page == *page && u.path == *placement && u.arguments.contains_key(parameter));
                let table = catalog.tables.iter().any(|t| matches(&t.section));
                let form = catalog.forms.iter().any(|f| matches(&f.section));
                if !form && !table && !catalog.sections.iter().any(matches) {
                    return Err("Open the module and choose a visible section input on this page.".into());
                }
                let actor = guarded.map(|p| hug_author::Target {
                    path: p.actor.path.clone(), name: p.actor.name.clone(),
                });
                let edit = if form { hug_author::set_form_section_argument } else if table { hug_author::set_table_section_argument } else { hug_author::set_section_argument };
                edit(
                    &files, path, page, placement, parameter, value, actor.as_ref()
                )
            }
            Operation::SetSectionText {section, path: indices, ..}
            | Operation::ParameterizeSection {section, path: indices, ..} => {
                let visible = self.visible_pages(&selected)?;
                let helper = catalog.sections.iter().find(|s| s.name == *section).ok_or(CHECK)?;
                let users: BTreeSet<_> = helper.uses.iter().map(|u| u.page.clone()).collect();
                if !self.visible_sections(&selected)?.contains(section)
                    || !users.contains(page) || !users.is_subset(&visible)
                {
                    return Err("Reopen the module and review every page that uses this section.".into());
                }
                affected.extend(users.into_iter().filter(|name| name != page).map(|name|(path.to_owned(),name)));
                match &op {
                    Operation::SetSectionText { value, .. } =>
                        hug_author::set_section_text(&files, path, section, indices, value),
                    Operation::ParameterizeSection { parameter, .. } =>
                        hug_author::parameterize_section(&files, path, section, indices, parameter),
                    _ => unreachable!(),
                }
            }
            Operation::SetImage { path: indices, image_path, alt } => {
                let actor = provider(&files, path, page)?;
                hug_author::set_image(&files, path, page, indices, image_path, alt, actor.as_ref())
            }
            Operation::SetLink { path: indices, label, destination } => {
                let actor = provider(&files, path, page)?;
                hug_author::set_link(&files, path, page, indices, label, destination, actor.as_ref())
            }
            Operation::SetTableFilters{path:indices,filters}=>{
                let actor=provider(&files,path,page)?;
                hug_author::set_table_filters(&files,path,page,indices,filters,actor.as_ref()).map(|mut p|{
                    if let Some(actor)=actor{
                        p.review.push(format!("Keep {} from {}. Check access for every selection, including URLs edited by hand.",actor.name,actor.path));
                    }
                    p
                })
            }
            Operation::SetTableOptions { path: indices, columns, page_size, refresh_every } => {
                let actor = provider(&files, path, page)?;
                hug_author::set_table_options(&files, path, page, indices, columns, *page_size, *refresh_every, actor.as_ref()).map(|mut proposal| {
                    if let Some(actor) = actor {
                        proposal.review.push(format!(
                            "The page retains {} from {}. Check access to the reader on each refresh.",
                            actor.name, actor.path
                        ));
                    }
                    proposal
                })
            }
            Operation::SetSuccessDestination { path: indices, destination } => {
                if provider(&files, path, page)?.is_some() {
                    return Err("Choose a public page for navigation after success.".into());
                }
                hug_author::set_success_destination(&files, path, page, indices, destination.as_deref(), None)
            }
            Operation::SetRowEdit { path: indices, edit } => {
                let actor = provider(&files, path, page)?;
                hug_author::set_row_edit(&files, path, page, indices, edit.as_ref(), actor.as_ref())
            }
            Operation::SetFormSuccess { path: indices, clear_on_success, focus_on_success } => {
                let actor = provider(&files, path, page)?;
                hug_author::set_form_success(&files, path, page, indices, clear_on_success, focus_on_success.as_deref(), actor.as_ref()).map(|mut proposal| {
                    if let Some(actor) = actor {
                        proposal.review.push(format!(
                            "The page retains {} from {}. Check which inputs may remain visible after success.",
                            actor.name, actor.path
                        ));
                    }
                    proposal
                })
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
            Operation::CopyComponent { path: indices, parent, index } => {
                let actor = provider(&files, path, page)?;
                hug_author::copy_component(&files, path, page, indices, parent, *index, actor.as_ref())
            }
            Operation::DetachSection { path: indices } => {
                let visible = self.visible_sections(&selected)?;
                Ok(detach::detach(&files, path, layout, &catalog, indices, &visible)?)
            }
            Operation::ExtractSection { path: indices, name } => {
                if provider(&files, path, page)?.is_some() {
                    return Err("Keep protected wording inside the guarded page.".into());
                }
                hug_author::extract_section(&files,path,page,indices,name,None)
            }
            Operation::MoveComponent { path: indices, parent, index } => {
                let actor = provider(&files, path, page)?;
                hug_author::move_component(&files, path, page, indices, parent, *index, actor.as_ref())
            }
            Operation::RemoveComponent { path: indices } => {
                let actor = provider(&files, path, page)?;
                hug_author::remove_component(&files, path, page, indices, actor.as_ref())
            }
            Operation::SetDisplay {path: indices, property, value} => {
                let actor = provider(&files, path, page)?;
                let change = if property == "text" {
                    crate::layout::Edit::Text {
                        path: indices.clone(),
                        value: value.clone().ok_or("Enter text for this heading or paragraph.")?,
                    }
                } else {
                    crate::layout::Edit::SetDisplay {
                        path: indices.clone(), property: property.clone(), value: value.clone(),
                    }
                };
                let (next, updated, _) = crate::layout::apply_in(
                    &files, Path::new(path), &files[path], page, &[change], actor.as_ref(),
                )?;
                if next == files[path] {
                    return Err("Choose different text, a caption or a heading level.".into());
                }
                let effect = match (property.as_str(), value.is_some()) {
                    ("text", true) => "Change the selected text",
                    ("button", false) => "Restore the action’s default caption",
                    ("button", true) => "Set the action’s caption",
                    ("level", false) => "Restore the default heading level (1)",
                    _ => "Set the heading level",
                };
                let mut review = vec![format!(
                    "{effect} on {page}{indices:?}. Actions, links and access settings stay unchanged."
                )];
                if let Some(actor) = actor {
                    review.push(format!("The page retains {} from {}.", actor.name, actor.path));
                }
                Ok(hug_author::Proposal {
                    files: Workspace::from([(path.to_owned(), next)]),
                    pages: vec![updated],
                    review,
                })
            }
            Operation::SetTableEvents {path: indices, refresh, invalidate} => {
                let actor = provider(&files, path, page)?;
                hug_author::set_table_events(
                    &files, path, page, indices, refresh, invalidate.as_deref(), actor.as_ref(),
                ).map(|mut proposal| {
                    if let Some(actor) = actor {
                        proposal.review.push(format!(
                            "The page retains {} from {}. Review access to the data independently.",
                            actor.name, actor.path
                        ));
                    }
                    proposal
                })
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
            Operation::Attach { intent, actor,filters } => {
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
                }.and_then(|p|super::filters::apply(&files,intent,actor.as_ref(),p,filters))
            }
        }
        .map_err(|e| e.join(" "))?;
        // Resolve the exact added subtree in the planner's final projection.
        // A repeated insertion may also have pinned keys on older controls.
        let root = |name: &str| {
            proposal
                .pages
                .iter()
                .find(|p| p.name == name)
                .map(|p| &p.root)
                .ok_or(CHECK)
        };
        match &op {
            Operation::Insert { parent, index, .. } if guarded.is_none() => {
                let mut added = root(page)?;
                for &at in parent.iter().chain(std::iter::once(index)) {
                    added = added.children.get(at).ok_or(CHECK)?;
                }
                super::creation::check_public_forms(added)?;
            }
            Operation::Attach {
                intent,
                actor: None,
                ..
            } => {
                let Intent::CreatePage { name, .. } = intent.as_ref();
                super::creation::check_public_forms(root(name)?)?;
            }
            _ => (),
        }
        proposal.review.extend(copy.notes);
        if !proposal.files.contains_key(path)
            || (proposal.files.len() != 1 && !matches!(op, Operation::RepairFields { .. }))
        {
            return Err(CHECK.into());
        }
        let visible = self.visible_sections(&selected)?;
        // A shorter replacement can fit while the original exceeds the
        // combined preview limit. Verify the inverse before offering a save.
        if (shared_edit || matches!(op, Operation::RepairFields { .. }))
            && !matches!(mode, Mode::Preview)
        {
            let prior = super::existing_site(&files, path)?;
            preview_page(&visible, &files, path, focus, prior.as_ref(), &affected)?;
        }
        // Check the proposed source, including when another operation removes
        // or moves a page that an existing navigation link still names.
        let tx = group(
            directory,
            &mut files,
            dependencies,
            proposal.files.into_iter(),
        )?;
        let site = super::existing_site(&files, path)?;
        let mut table_layout = None;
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
        } else if shared_edit || matches!(op, Operation::Site { .. }) {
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
        } else if let Operation::SetTableOptions { path: indices, .. }
        | Operation::SetRowEdit { path: indices, .. } = &op
        {
            // The layout belongs to the project, even when the Python
            // transaction is rooted in a nested module directory. Recheck
            // on Save and invalidate approval even for a new or removed map.
            let layout = crate::transaction::read_layout(&self.root)?;
            if let Some(bytes) = layout.as_deref() {
                let file = selected
                    .source
                    .strip_prefix(&self.root)
                    .map_err(|_| STALE)?
                    .to_str()
                    .ok_or(STALE)?
                    .replace(std::path::MAIN_SEPARATOR, "/");
                check_table_result(
                    std::str::from_utf8(bytes).map_err(|_| STALE)?,
                    &file,
                    page,
                    root(page)?,
                    indices,
                )?;
            }
            let stamp = super::page_styles::stamp(layout.as_deref());
            table_layout = Some(stamp.clone());
            format!(
                "{:x}",
                Sha256::new()
                    .chain_update(b"table_result")
                    .chain_update(tx.digest())
                    .chain_update(stamp)
                    .finalize()
            )
        } else {
            tx.digest().to_owned()
        };
        if matches!(mode, Mode::Save) {
            if digest.as_deref() != Some(&expected) || !acknowledged {
                return Err(CHECK.into());
            }
            if shared_edit || matches!(op, Operation::RepairFields { .. }) {
                preview_page(&visible, &files, path, focus, site.as_ref(), &affected)?;
            }
            return self.commit_management(
                &selected,
                focus,
                (tx, table_layout),
                proposal.review,
                affected,
                &op,
            );
        }
        let mut response = preview_page(&visible, &files, path, focus, site.as_ref(), &affected)?;
        response["name"] = json!(focus);
        if matches!(mode, Mode::Review) {
            response["review"] = json!(proposal.review);
            diffs(&mut response, &tx)?;
            response["digest"] = json!(expected);
        }
        Ok(response)
    }

    // Indices survive additions and removals. Another tab cannot silently
    // start editing a different target when its selected page disappears.
    pub(super) fn refresh_module(&self, path: &Path, focus: Option<&str>) -> Result<Value, String> {
        self.refresh_with_helper(path, focus, None)
    }
    // Newly authored helpers are addressable alongside the selected page.
    // Keep the same scope on undo and redo without listing unrelated symbols.
    pub(super) fn refresh_with_helper(
        &self,
        path: &Path,
        focus: Option<&str>,
        helper: Option<&str>,
    ) -> Result<Value, String> {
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
            if !requested && helper != Some(symbol.name.as_str()) && !visible.contains(&symbol.name)
            {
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

/// Rebuild the same ordered dependency set at review, save, undo and redo.
/// A participating source is a change. Its companion remains a dependency.
pub(super) fn group(
    directory: &Path,
    files: &mut Workspace,
    mut deps: Vec<Dependency>,
    updates: impl Iterator<Item = (String, String)>,
) -> Result<Transaction, String> {
    let mut changes = Vec::new();
    for (file, next) in updates {
        let before = files.insert(file.clone(), next.clone()).ok_or(CHECK)?;
        changes.push(Change {
            path: file.into(),
            before: Some(before.into_bytes()),
            after: Some(next.into_bytes()),
        });
    }
    deps.retain(|(path, _)| !changes.iter().any(|change| *path == change.path));
    // All operations here replace existing files. The complete sibling
    // set must still be valid under the lock, including for an inverse.
    Transaction::prepare(directory, changes, deps)
        .map(|tx| tx.with_modules(crate::transaction::ModuleNames::new(files.keys())))
}

pub(super) fn diffs(response: &mut Value, tx: &Transaction) -> Result<(), String> {
    let mut combined = String::new();
    let mut files = Vec::new();
    let multiple = tx.changes().len() > 1;
    for edit in tx.changes() {
        let path = edit.path.to_str().ok_or(CHECK)?;
        fn text(bytes: &Option<Vec<u8>>) -> Result<&str, String> {
            std::str::from_utf8(bytes.as_deref().ok_or(CHECK)?).map_err(|_| CHECK.into())
        }
        let diff = similar::TextDiff::from_lines(text(&edit.before)?, text(&edit.after)?);
        let mut unified = diff.unified_diff();
        unified.context_radius(0);
        if multiple {
            unified.header(path, path);
        }
        let value = unified.to_string();
        combined.push_str(&value);
        files.push(json!({"path":path,"diff":value}));
    }
    response["diff"] = json!(combined);
    if multiple {
        response["files"] = Value::Array(files);
    }
    Ok(())
}

#[cfg(test)]
mod copy_tests {
    use super::*;
    use std::fs;

    const BOARD: &str = r#"import hug

def save(text: str): pass
def recent(): return []

@hug.page("/")
def home():
    writer = hug.form(save)
    feed = hug.table(recent, columns=["text"], refresh_on=writer.success, refresh_every=30)
    return hug.row(hug.column(feed, writer))
"#;

    fn copy() -> Value {
        json!({"kind":"copy_component","path":[0],"parent":[],"index":1})
    }

    fn duplicate() -> Value {
        json!({"kind":"duplicate","name":"second","route":"/two"})
    }

    fn review(source: &str, restricted: bool, operation: Value) -> Result<Value, String> {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("app.py");
        fs::write(&file, source).unwrap();
        let project = if restricted {
            Project::one(&file, "home").unwrap()
        } else {
            Project::file(&file).unwrap()
        };
        let id = project
            .targets
            .lock()
            .unwrap()
            .iter()
            .position(|t| t.name == "home")
            .unwrap();
        let opened = project.open_target(id).unwrap();
        let rev = opened["revision"].as_str().unwrap();
        let op = serde_json::from_value(operation).unwrap();
        let result = project.manage(id, rev, op, Mode::Review, None, false);
        assert_eq!(fs::read_to_string(file).unwrap(), source);
        result
    }

    const BOOKS: &str = r#"import hug

def marker():
    return hug.heading("Reader")

def save(title: str): pass

@hug.page("/")
def home():
    return hug.column(hug.link("Book", "/books/7"), hug.form(save, navigate_on_success="/books/7"))

@hug.page("/books/7")
def book():
    return hug.column(marker())

@hug.get("/books/{book_id}")
def lookup(book_id: int): return book_id
"#;

    #[test]
    fn copied_destinations_must_not_overlap_dynamic_registrations() {
        let mut writer = copy();
        writer["path"] = json!([1]);
        let unrelated = BOOKS.replace("/books/{book_id}", "/other/{book_id}");
        let sibling =
            format!("{unrelated}\n@hug.page('/other/7')\ndef other(): return hug.text('Other')\n");
        for op in [copy(), writer, duplicate()] {
            let error = review(BOOKS, false, op.clone()).unwrap_err();
            assert!(
                error.contains("overlap") && !error.contains("book_id"),
                "{op}"
            );
            review(&sibling, false, op.clone()).unwrap();
            review(&unrelated, false, op).unwrap();
        }
    }

    #[test]
    fn detach_requires_unique_route_ownership() {
        let source = BOOKS
            .replace("def home():", "def index():")
            .replace("def book():", "def home():");
        let op = json!({"kind":"detach_section","path":[0]});
        assert!(review(&source, false, op.clone()).is_err());
        let unrelated = source.replace("/books/{book_id}", "/other/{book_id}");
        review(&unrelated, false, op).unwrap();
    }

    const LOOKUPS: &str = r#"from typing import Annotated
import hug

projects = dangerous()
ProjectID = Annotated[int, hug.Reference(projects, label='title', owner='_owner')]

def save(project: ProjectID) -> int:
    return project

def reply(title: str) -> str:
    return title

def identify(request) -> str:
    raise PermissionError

@hug.page("/")
def home():
    return hug.column(hug.row(hug.text("Existing")))
"#;

    fn form(name: &str) -> Value {
        json!({"kind":"form","target":{"path":"app.py","name":name},"binding":"writer","clear_on_success":[]})
    }

    fn attach(name: &str) -> Value {
        json!({"kind":"attach","intent":{"kind":"create_page","path":"app.py","name":"added","route":"/added",
            "root":{"kind":"column","children":[form(name)]}}})
    }

    fn insert(name: &str) -> Value {
        json!({"kind":"insert","parent":[0],"index":1,"component":{"kind":"column","children":[form(name)]}})
    }

    #[test]
    fn link_in_a_section_checks_the_destination_before_insertion_or_extraction() {
        let text = r#"import hug

def menu():
    return hug.column(hug.link("Book", "/books/7"))

@hug.page("/")
def home():
    return hug.column(hug.column(hug.link("Book", "/books/7")))

@hug.page("/books/7")
def book():
    return hug.column(hug.text("Book"))
"#;
        let overlap =
            format!("{text}\n@hug.get('/books/{{number}}')\ndef api(number: int): return number\n");
        for op in [
            json!({"kind":"insert_section","parent":[],"index":1,"section":"menu"}),
            json!({"kind":"extract_section","path":[0],"name":"actions"}),
        ] {
            review(text, false, op.clone()).unwrap();
            assert!(review(text, true, op.clone()).is_err());
            assert!(review(&overlap, false, op).is_err());
        }
    }

    #[test]
    fn only_new_public_form_placements_require_lookup_review() {
        let existing = LOOKUPS.replace("hug.text(\"Existing\")", "hug.form(save)");
        let mut repeat = insert("save");
        repeat["repeat"] = json!(true);
        for (source, op) in [
            (LOOKUPS, attach("save")),
            (LOOKUPS, insert("save")),
            (existing.as_str(), repeat),
        ] {
            let err = review(source, false, op).unwrap_err();
            assert!(err.contains("record lookups"), "{err}");
            assert!(!err.contains("_owner"));
        }
        for op in [insert("reply"), attach("reply")] {
            review(&existing, false, op).unwrap();
        }
        let mut guarded = attach("save");
        guarded["actor"] = json!({"path":"app.py","name":"identify"});
        review(LOOKUPS, false, guarded).unwrap();
        let protected = LOOKUPS.replace(
            "@hug.page(\"/\")\ndef home():",
            "@hug.page('/', provide={'_actor': identify})\ndef home(*, _actor):",
        );
        review(&protected, false, insert("save")).unwrap();
    }

    #[test]
    fn public_helper_placement_checks_the_selected_definition() {
        let source = LOOKUPS.replace(
            "@hug.page",
            r#"def entry():
    return hug.column(hug.heading("Entry", level=2), hug.form(save, key="entry"))

@hug.page"#,
        );
        let op = json!({"kind":"insert_section","parent":[0],"index":1,"section":"entry"});
        let err = review(&source, false, op.clone()).unwrap_err();
        assert!(err.contains("record lookups"), "{err}");
        let ordinary = source.replace("hug.form(save", "hug.form(reply");
        review(&ordinary, false, op).unwrap();
    }

    #[test]
    fn refuse_duplicating_reference_searches_and_private_lookup_requirements() {
        for parameter in ["ProjectID", "Draft"] {
            let source = format!(
                r#"from dataclasses import dataclass
from typing import Annotated
import hug

projects = dangerous()
ProjectID = Annotated[int, hug.Reference(projects, label='title', owner='_owner')]

@dataclass
class Draft:
    project: ProjectID

def save(title: {parameter}) -> int:
    return 1

@hug.page("/")
def home():
    return hug.column(hug.form(save))
"#
            );
            for operation in [copy(), duplicate()] {
                let error = review(&source, false, operation).unwrap_err();
                assert!(error.contains("record lookups"), "{error}");
                assert!(!error.contains("_owner"));
            }
        }
    }

    #[test]
    fn copy_remaps_only_internal_events_and_reports_additional_reads() {
        for key in ["refresh_on", "invalidate_on"] {
            let board = BOARD.replace("refresh_on", key);
            let response = review(&board, false, copy()).unwrap();
            let diff = response["diff"].as_str().unwrap();
            assert!(diff.contains("hug.column(feed_copy, writer_copy, key=\"column_copy\")"));
            assert!(diff.contains(&format!("{key}=writer_copy.success")));
            assert!(!diff
                .lines()
                .any(|line| line.starts_with('-') && line.contains("writer.success")));
            for result in [response, review(&board, false, duplicate()).unwrap()] {
                let notes = result["review"].to_string();
                assert!(
                    notes.contains("additional read") && notes.contains("30 seconds"),
                    "{notes}"
                );
            }
            let mut table_only = copy();
            table_only["path"] = json!([0, 0]);
            assert!(review(&board, false, table_only).is_err());
        }
    }

    #[test]
    fn refuse_tuple_even_when_normalized_to_one_writer() {
        let source = BOARD.replace("writer.success", "(writer.success,)");
        assert!(review(&source, false, copy())
            .unwrap_err()
            .contains("grouped events"));
    }

    #[test]
    fn success_destination_requires_visible_public_page_in_both_copy_modes() {
        let source = BOARD.replace("form(save)", "form(save, navigate_on_success='/done')")
            + "\n@hug.page('/done')\ndef done():\n    return hug.text('Done')\n";
        for op in [copy(), duplicate()] {
            assert!(review(&source, true, op.clone())
                .unwrap_err()
                .contains("full file"));
            let result = review(&source, false, op).unwrap();
            assert!(result["review"].to_string().contains("Flutter opens /done"));
        }
    }

    #[test]
    fn copy_rejects_row_corrections_and_guarded_success_navigation() {
        let source = BOARD
            .replace("save(text: str)", "save(code: int, revision: int, text: str)")
            .replace(r#"columns=["text"]"#,
                "columns=['code','revision','text'], edit=writer.from_row(identity='code', revision='revision', fields={'text':'text'})");
        assert!(review(&source, false, copy())
            .unwrap_err()
            .contains("row edits"));

        let source = BOARD.replace("form(save)", "form(save, navigate_on_success='/done')")
            + r#"
def identify(request) -> str: raise PermissionError

@hug.page('/done', provide={'_actor': identify})
def done(*, _actor):
    return hug.text('Protected')
"#;
        for op in [copy(), duplicate()] {
            assert!(review(&source, false, op).is_err());
        }
    }

    #[test]
    fn shared_helpers_cannot_be_copied_across_restricted_scope() {
        for body in [
            "hug.heading('Intro')",
            "hug.column(hug.heading('Entry', level=2), hug.form(save, key='entry'))",
        ] {
            let source = format!("import hug\ndef save(text: str): pass\ndef intro():\n    return {body}\n\n@hug.page('/')\ndef home():\n    return hug.column(intro(), hug.text('Other'))\n");
            for op in [copy(), duplicate()] {
                assert!(review(&source, true, op.clone())
                    .unwrap_err()
                    .contains("full module"));
                assert_eq!(
                    review(&source, false, op).is_ok(),
                    !body.contains("hug.form")
                );
            }
        }
    }
}

#[cfg(test)]
mod mapped_table_tests {
    use super::*;
    use std::fs;

    const SOURCE: &str = r#"import hug
from pathlib import Path
Path(__file__).with_suffix('.imported').touch()

def correct(entry: int, revision: int, title: str): pass
def recent(): return []

@hug.page("/")
def home():
    editor = hug.form(correct)
    return hug.column(editor, hug.table(recent, columns=['entry','revision','title'], page_size=20))
"#;
    const MAPPING: &str = r#"[appearance."app.py:home/recent"]
version=1
rules={}
columns=["entry","revision","title"]
result={shared={kind="table"}}
"#;
    fn options(columns: &[&str]) -> Operation {
        Operation::SetTableOptions {
            path: vec![1],
            columns: columns.iter().map(|c| c.to_string()).collect(),
            page_size: 10,
            refresh_every: None,
        }
    }
    fn edit() -> Operation {
        Operation::SetRowEdit {
            path: vec![1],
            edit: Some(hug_author::RowEdit {
                form: "editor".into(),
                identity: "entry".into(),
                revision: "revision".into(),
                fields: [("title".into(), "title".into())].into(),
            }),
        }
    }

    #[test]
    fn mapped_columns_and_correction_are_checked_on_review_and_save() {
        for key in ["recent", "history"] {
            let dir = tempfile::tempdir().unwrap();
            let root = dir.path().canonicalize().unwrap();
            let file = root.join("app.py");
            let layout = root.join("hug.layout.toml");
            let source = if key == "recent" {
                SOURCE.to_owned()
            } else {
                SOURCE.replace("page_size=20", "page_size=20, key='history'")
            };
            fs::write(&file, &source).unwrap();
            let project = Project::one(&file, "home").unwrap();
            let doc = project.open_target(0).unwrap();
            let revision = doc["revision"].as_str().unwrap();
            let review = |op| project.manage(0, revision, op, Mode::Review, None, false);
            let save = |op, digest| project.manage(0, revision, op, Mode::Save, Some(digest), true);
            let reorder = || options(&["entry", "title", "revision"]);
            let resize = || options(&["entry", "revision", "title"]);
            let old = review(reorder()).unwrap();
            review(edit()).unwrap();
            let mapping = MAPPING.replace("/recent", &format!("/{key}"));
            fs::write(&layout, &mapping).unwrap();
            for op in [edit(), reorder()] {
                assert!(review(op).unwrap_err().contains("Reset this table"));
            }
            assert!(save(reorder(), old["digest"].as_str().unwrap().to_owned())
                .unwrap_err()
                .contains("Reset this table"));
            let first = review(resize()).unwrap();
            fs::write(&layout, format!("{mapping}# changed after review\n")).unwrap();
            assert!(save(resize(), first["digest"].as_str().unwrap().to_owned()).is_err());
            assert_eq!(fs::read_to_string(&file).unwrap(), source);
            let next = review(resize()).unwrap();
            let saved = save(resize(), next["digest"].as_str().unwrap().to_owned()).unwrap();
            assert!(fs::read_to_string(&file).unwrap().contains("page_size=10"));
            assert_eq!(
                project.open_target(0).unwrap()["placement_results"][key]["shared"]["kind"],
                "table"
            );
            let token = saved["reverse"].as_str().unwrap();
            let undo = project.reverse(token, None, false).unwrap();
            project
                .reverse(
                    token,
                    Some(undo["digest"].as_str().unwrap().to_owned()),
                    true,
                )
                .unwrap();
            assert_eq!(fs::read_to_string(&file).unwrap(), source);
            assert_eq!(
                fs::read_to_string(&layout).unwrap(),
                format!("{mapping}# changed after review\n")
            );
            assert!(!root.join("app.imported").exists());
        }
    }

    #[test]
    fn table_history_rechecks_project_layout_before_review_and_confirmation() {
        for (relative, correction) in [("app.py", false), ("pkg/app.py", true)] {
            let dir = tempfile::tempdir().unwrap();
            let root = dir.path().canonicalize().unwrap();
            let file = root.join(relative);
            fs::create_dir_all(file.parent().unwrap()).unwrap();
            fs::write(&file, SOURCE).unwrap();
            let layout = root.join("hug.layout.toml");
            let mapping = MAPPING.replace("app.py", relative);
            let project = Project::discover(&root).unwrap();
            let id = project
                .targets
                .lock()
                .unwrap()
                .iter()
                .position(|t| t.name == "home")
                .unwrap();
            let doc = project.open_target(id).unwrap();
            let revision = doc["revision"].as_str().unwrap();
            let op = || {
                if correction {
                    edit()
                } else {
                    options(&["entry", "title", "revision"])
                }
            };
            let review = project
                .manage(id, revision, op(), Mode::Review, None, false)
                .unwrap();
            let saved = project
                .manage(
                    id,
                    revision,
                    op(),
                    Mode::Save,
                    Some(review["digest"].as_str().unwrap().into()),
                    true,
                )
                .unwrap();
            let changed = fs::read_to_string(&file).unwrap();
            let mut token = saved["reverse"].as_str().unwrap().to_owned();
            for redo in [false, true] {
                let before = if redo { SOURCE } else { &changed };
                let review = project.reverse(&token, None, false).unwrap();
                let new_layout = if redo {
                    mapping.clone()
                } else {
                    mapping.replace(r#""revision","title""#, r#""title","revision""#)
                };
                fs::write(&layout, &new_layout).unwrap();
                assert!(project
                    .reverse(
                        &token,
                        Some(review["digest"].as_str().unwrap().into()),
                        true
                    )
                    .is_err());
                assert!(project.reverse(&token, None, false).is_err());
                assert_eq!(fs::read_to_string(&file).unwrap(), before);
                assert_eq!(fs::read_to_string(&layout).unwrap(), new_layout);
                fs::remove_file(&layout).unwrap();
                let review = project.reverse(&token, None, false).unwrap();
                let result = project
                    .reverse(
                        &token,
                        Some(review["digest"].as_str().unwrap().into()),
                        true,
                    )
                    .unwrap();
                token = result["reverse"].as_str().unwrap().to_owned();
                assert_eq!(
                    fs::read_to_string(&file).unwrap(),
                    if redo { &changed } else { SOURCE }
                );
            }
        }
    }
}
