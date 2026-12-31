//! Editing is opt-in and scoped to a discovered literal page. There is no
//! endpoint for submitting Python source or offsets from a client.
use crate::{layout, storage::Snapshot};
use hug_render::preview;
use hug_source::{pages_from_text, PageLayout};
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use similar::TextDiff;
use std::path::{Path, PathBuf};

mod incoming;
mod watch;
pub(crate) use watch::Watch;

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    Preview,
    Review,
    Save,
}

// The same exact sibling bytes inform inspection, preview and commit.
// Only direct Python files in this directory may participate.
struct Sources {
    files: std::collections::BTreeMap<String, String>,
    dependencies: Vec<crate::transaction::Dependency>,
    revision: String,
    ambiguous: bool,
}
impl Sources {
    fn load(path: &Path, snapshot: &Snapshot, source: &str) -> Result<Self, String> {
        let imports = hug_source::local_imports(source, local_name(path)?)?;
        Self::with_imports(path, snapshot, &imports)
    }
    fn with_imports(path: &Path, snapshot: &Snapshot, imports: &[PathBuf]) -> Result<Self, String> {
        let module = local_name(path)?;
        let root = path.parent().ok_or("Missing project directory.")?;
        let mut files = std::collections::BTreeMap::new();
        let mut dependencies = Vec::new();
        let mut hash = Sha256::new().chain_update(snapshot.revision());
        let mut remaining = 16usize * 1024 * 1024;
        let mut ambiguous = false;
        let mut packages = std::collections::BTreeSet::new();
        for input in imports {
            if input.components().count() != 1 || input == module {
                continue;
            }
            let full = root.join(input);
            if !full
                .try_exists()
                .map_err(|_| "Check sibling permissions.")?
            {
                // A new package or namespace directory can shadow a previously
                // missing direct module even when there are no other siblings.
                match full.with_extension("").symlink_metadata() {
                    Ok(info) if info.is_dir() => {
                        packages.insert(
                            input
                                .file_stem()
                                .and_then(|s| s.to_str())
                                .ok_or("Use a UTF-8 package name.")?
                                .to_owned(),
                        );
                    }
                    Ok(info) => ambiguous |= !info.is_file(),
                    Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
                    Err(_) => return Err("Check sibling permissions.".into()),
                }
                continue;
            }
            let sibling = Snapshot::read(&full)?;
            let bytes = sibling.source_bytes()?;
            remaining = remaining
                .checked_sub(bytes.len())
                .ok_or("Use fewer or smaller sibling modules.")?;
            let name = input.to_str().ok_or("Use UTF-8 module names.")?.to_string();
            hash.update(sibling.revision());
            if let Ok(contents) = std::str::from_utf8(&bytes) {
                files.insert(name, contents.to_string());
            }
            dependencies.push((input.with_extension("hug.toml"), sibling.companion_bytes()));
            dependencies.push((input.clone(), Some(bytes)));
        }
        ambiguous |= !files.is_empty() && crate::editor::check_imports(root, &files).is_err();
        let nested = !packages.is_empty();
        if nested {
            let bytes = snapshot.source_bytes()?;
            let text = std::str::from_utf8(&bytes).map_err(|_| "Use UTF-8 for bound pages.")?;
            match crate::library_workspace::packages(
                root,
                module.to_str().ok_or("Use a UTF-8 module name.")?,
                text,
                &files,
                packages,
            ) {
                Ok(ids) => {
                    for id in ids {
                        hash.update(id);
                    }
                }
                Err(_) => ambiguous = true,
            }
        }
        if ambiguous {
            hash.update(b"ambiguous imports");
        }
        let revision = if dependencies.is_empty() && !ambiguous && !nested {
            snapshot.revision().to_string()
        } else {
            format!("{:x}", hash.finalize())
        };
        Ok(Self {
            files,
            dependencies,
            revision,
            ambiguous,
        })
    }
}
fn local_name(path: &Path) -> Result<&Path, String> {
    path.file_name()
        .map(Path::new)
        .ok_or_else(|| "Choose a module.".into())
}

// For signature reconciliation retain only this page and the same direct
// imports already used by its projection. An ambiguous import has no baseline.
pub(crate) fn workspace(
    path: &Path,
    snapshot: &Snapshot,
) -> Result<(String, hug_author::Workspace), String> {
    let text = String::from_utf8(snapshot.source_bytes()?)
        .map_err(|_| "Reconciliation requires a UTF-8 page.")?;
    let mut sources = Sources::load(path, snapshot, &text)?;
    if sources.ambiguous || sources.dependencies.len() != 2 * sources.files.len() {
        return Err("Resolve conflicting or unreadable imports before repairing the page.".into());
    }
    let file = local_name(path)?
        .to_str()
        .ok_or("Use a UTF-8 module name.")?;
    sources.files.insert(file.to_owned(), text);
    Ok((sources.revision, sources.files))
}

pub fn revision(path: &Path, snapshot: &Snapshot) -> Result<String, String> {
    let bytes = snapshot.source_bytes()?;
    match std::str::from_utf8(&bytes) {
        Ok(source) => Ok(Sources::load(path, snapshot, source)?.revision),
        Err(_) => Ok(snapshot.revision().to_string()),
    }
}

/// A section jump is scoped to a verified use on the selected page.
pub(crate) fn section_line(
    path: &Path,
    snapshot: &Snapshot,
    page: &str,
    revision: &str,
    helper: &str,
) -> Option<usize> {
    let bytes = snapshot.source_bytes().ok()?;
    let text = std::str::from_utf8(&bytes).ok()?;
    let inputs = Sources::load(path, snapshot, text).ok()?;
    if inputs.ambiguous || inputs.revision != revision {
        return None;
    }
    let catalog =
        hug_source::control_section_catalog(local_name(path).ok()?, text, &inputs.files).ok()?;
    let mut matches = catalog
        .sections
        .iter()
        .chain(catalog.tables.iter().map(|item| &item.section))
        .chain(catalog.forms.iter().map(|item| &item.section))
        .filter(|section| {
            section.name == helper && section.uses.iter().any(|placement| placement.page == page)
        });
    let section = matches.next()?;
    matches.next().is_none().then_some(section.line)
}

pub fn describe(path: &Path, name: &str, snapshot: &Snapshot) -> Result<Option<Value>, String> {
    let bytes = snapshot.source_bytes()?;
    // hug form discovery also accepts non-UTF-8 sources. Only exact UTF-8
    // spans can participate in the separate Python editing workflow.
    let Ok(text) = std::str::from_utf8(&bytes) else {
        return Ok(None);
    };
    let Ok(pages) = pages_from_text(path, text) else {
        return Ok(None);
    };
    let Some(page) = pages.iter().find(|p| p.name == name) else {
        return Ok(None);
    };
    let inputs = Sources::load(path, snapshot, text)?;
    if page
        .route
        .as_deref()
        .is_some_and(|path| !hug_source::literal_route(path))
    {
        let module = local_name(path)?;
        if let Some(numeric) = hug_source::numeric_pages_from_text(module, text)?
            .into_iter()
            .find(|p| {
                !inputs.ambiguous
                    && p.layout.name == name
                    && p.layout.route == page.route
                    && p.layout.root.kind != "opaque"
            })
        {
            let mut doc = document(path, &inputs.revision, &numeric.layout,
                Some(format!("Read-only template. Choose Run app and enter a public {} for this launch. Computed content stays in Python.",numeric.parameter)));
            doc["numeric_focus"] = json!(crate::run::numeric_focus(
                module,
                text,
                &numeric.layout.root,
                &doc["page"]["root"]
            ));
            doc["page_parameter"] = json!(numeric.parameter);
            return Ok(Some(doc));
        }
        return Ok(Some(json!({
            "revision": inputs.revision, "name":page.name,"line":page.line,
            "surfaces":["page"], "overrides":{}, "incoming_navigation":[],
            "source_only":"This page needs a concrete address. Review the route parameters in Python and use hug dev with a trusted project."
        })));
    }
    let name_only = local_name(path)?;
    if inputs.ambiguous {
        let reason = "Resolve conflicting sibling modules or packages before inspecting this page.";
        if page.root.kind == "opaque" {
            return Ok(Some(document(
                path,
                &inputs.revision,
                page,
                Some(reason.into()),
            )));
        }
        return Err(reason.into());
    }
    // Keep definitions, call sites, and guarded controls on one exact snapshot.
    let catalog = hug_source::control_section_catalog(name_only, text, &inputs.files)?;
    let resolved = &catalog.pages;
    // Ordinary inspection keeps guarded factories opaque. Opt in only
    // when the framework can prove the literal provider binding and tree.
    if page.root.kind == "opaque" {
        if let Some(known) = catalog.guarded.iter().find(|p| p.layout.name == name) {
            let provider = &known.actor;
            let line_at = |path: &str, offset: usize| -> Result<usize, String> {
                let source = if Path::new(path) == name_only {
                    text
                } else {
                    inputs
                        .files
                        .get(path)
                        .ok_or("Reopen this page to review the binding.")?
                };
                let prefix = source
                    .get(..offset)
                    .ok_or("Binding changed. Reopen this page.")?;
                Ok(1 + prefix.bytes().filter(|c| *c == b'\n').count())
            };
            let line = line_at(&provider.path, provider.definition.start)?;
            let mut result = document(
                path,
                &inputs.revision,
                &known.layout,
                Some(
                    "Guarded page. Review the identity provider and each action in Python.".into(),
                ),
            );
            result["edit_display"] = json!(
                inputs.dependencies.len() == 2 * inputs.files.len()
                    && layout::display_eligible(&pages, &known.layout, text).is_ok()
            );
            result["actor"] = json!({"path":provider.path,"name":provider.name,"line":line});
            let mut controls = Vec::new();
            for control in &known.controls {
                let line = line_at(&control.path, control.definition.start)?;
                controls.push(json!({"node":control.node,"kind":control.kind,"binding":control.binding,"target":control.target,"path":control.path,"line":line,"receives_actor":control.receives_actor}));
            }
            result["controls"] = Value::Array(controls);
            include_site(
                &mut result,
                name_only,
                text,
                inputs.files,
                &known.layout,
                &catalog,
            )?;
            return Ok(Some(result));
        }
    }
    let index = resolved
        .iter()
        .position(|p| p.name == name)
        .ok_or("Page changed. Reopen the module.")?;
    let readonly = layout::editable(resolved, index, text).err();
    let mut result = document(path, &inputs.revision, &resolved[index], readonly);
    if resolved[index].root.kind != "opaque" {
        include_site(
            &mut result,
            name_only,
            text,
            inputs.files,
            &resolved[index],
            &catalog,
        )?;
    }
    Ok(Some(result))
}

// Keep one exact in-memory snapshot for both site inspection and route choices.
// During project open, visible choices are further scoped to the launch target.
fn include_site(
    result: &mut Value,
    path: &Path,
    source: &str,
    mut files: hug_author::Workspace,
    page: &PageLayout,
    catalog: &hug_source::TableSectionCatalog,
) -> Result<(), String> {
    let name = path.to_str().ok_or("Use a UTF-8 module name.")?;
    files.insert(name.to_owned(), source.to_owned());
    // Scope these facts to this module. A matching function name in a
    // sibling file does not establish an association with a placement.
    if let Ok(Some(replica)) = hug_source::modeling::replica_from_workspace(path, source, &files) {
        result["modeling"] = json!(replica.modeling);
        result["modeling"]["module"] = json!(replica.module);
        result["storage"] = json!(replica.collections);
    } else {
        attach_modeling(result, path, source);
    }
    if let Ok(collections) = hug_source::storage::describe(source) {
        if !collections.is_empty() {
            if let Some(existing) = result["storage"].as_array_mut() {
                existing.extend(collections.iter().map(|c| json!(c)));
            } else {
                result["storage"] = json!(collections);
            }
        }
    }
    if let Ok(prefixes) = hug_author::asset_prefixes(&files, name) {
        if !prefixes.is_empty() {
            result["asset_prefixes"] = json!(prefixes);
        }
    }
    let mut style = None;
    match hug_author::inspect_site(&files, name) {
        Ok(site) => {
            if let Some(site) = site {
                result["site"] = json!(site);
                style = Some(site);
            }
            match crate::editor::site_routes(&files, name) {
                Ok(routes) => {
                    result["incoming_navigation"] =
                        incoming::navigation(name, source, page, catalog, &routes);
                    result["site_routes"] = json!(routes);
                }
                Err(reason) => result["site_error"] = json!(reason),
            }
        }
        Err(_) if matches!(hug_author::existing_site(&files, name), Ok(None)) => {
            result["site_unavailable"] =
                json!("To author a theme, use a standalone module with one leading import hug.");
        }
        Err(_) => {
            if let Ok(Some(mut site)) = hug_author::site_for_repair(&files, name) {
                let routes = crate::editor::site_routes(&files, name)?;
                let missing: Vec<_> = site
                    .navigation
                    .iter()
                    .filter(|(_, path)| !routes.iter().any(|r| &r.route == path))
                    .map(|(_, path)| path)
                    .collect();
                if !missing.is_empty() {
                    result["site_error"] = json!("Missing navigation destination. Open Manage page → Site appearance to replace or remove each missing link. The preview omits the menu.");
                    result["site_repair"] = json!(missing);
                    result["site"] = json!(site);
                    result["site_routes"] = json!(routes);
                    site.navigation.clear();
                    style = Some(site);
                }
            }
            if result.get("site_repair").is_none() {
                result["site_error"] = json!("Cannot verify site settings for this module. Review the Python source. The preview shows only the page layout.");
            }
        }
    }
    let actor = result
        .get("actor")
        .and_then(|_| catalog.guarded.iter().find(|p| p.layout.name == page.name))
        .map(|p| &p.actor);
    let controls = catalog
        .tables
        .iter()
        .map(|t| (&t.section, "reader", &t.reader))
        .chain(
            catalog
                .forms
                .iter()
                .map(|f| (&f.section, "writer", &f.writer)),
        )
        .filter(|(_, _, control)| !control.receives_actor || actor.is_some());
    let used = |s: &hug_source::Section| s.uses.iter().any(|u| u.page == page.name);
    let uses_control = controls.clone().any(|(section, _, _)| used(section));
    let shared = uses_control || catalog.sections.iter().any(used);
    let sections = catalog
        .sections
        .iter()
        .map(|s| (s, None))
        .chain(controls.map(|(section, role, control)| (section, Some((role, control)))))
        .collect::<Vec<_>>();
    if !sections.is_empty() {
        // Use the paths and display literals. The server retrieves new
        // spans on each request, including review and save.
        result["sections"] = Value::Array(
            sections
                .into_iter()
                .map(|(s,evidence)| {
                    let uses: Vec<_> = s
                        .uses
                        .iter()
                        .map(|u| json!({"page":u.page,"path":u.path}))
                        .collect();
                    let parameters: Vec<_> = s.parameters.iter().map(|name| {
                        let mut param = json!({"name":name,"heading":s.is_heading_parameter(name)});
                        if let Some(help) = s.parameter_help(name) {
                            param["help"] = json!(help);
                        }
                        param
                    }).collect();
                    let mut item = json!({"name":s.name,"line":s.line,"root":section_model(&s.root),"uses":uses,"parameters":parameters});
                    if let Some((role,control)) = evidence {
                        let line = files.get(&control.path).and_then(|t| t.get(..control.definition.start))
                            .map(|prefix| 1 + prefix.bytes().filter(|c| *c == b'\n').count());
                        item[role] = json!({"target":control.target,"path":control.path,"line":line,"receives_actor":control.receives_actor});
                        item[role]["node"] = json!(control.node);
                    }
                    if let Some(help) = s.designer_help() {
                        item["help"] = json!(help);
                    }
                    item
                })
                .collect(),
        );
    }
    if shared {
        result["shared"] = json!(true);
        if result.get("actor").is_none() {
            result["edit_display"] = json!(result["readonly"].is_null());
        }
        if uses_control || result.get("site_error").is_some() {
            result["edit_display"] = json!(false);
        }
        result["readonly"] = json!(
            "This layout uses shared content. Select a shared section to inspect where it appears."
        );
        result["html"] = json!(preview::page_from_table_catalog(
            catalog,
            &style.unwrap_or_default(),
            &page.name,
            actor
        )?);
    } else if let Some(site) = style {
        result["html"] = json!(preview::page_with_site(page, &site)?);
    }
    Ok(())
}

// Keep executable defaults, annotations and unselected filters out of
// the page model. The public control vocabulary comes from hug-source.

// Construct only display facts. Never include executable defaults, live
// references, validation messages, entered values or unreviewed examples.
pub(crate) fn input_hints(field: &hug_source::StaticField, input: &mut Value) {
    if let Some(kind @ ("bool" | "bool | None")) = field.annotation.as_deref() {
        input["type"] = json!(kind);
    }
    if let Some(rule) = &field.requirement {
        input["requirement"] = json!(rule);
    }
    if let Some(unit) = field.duration_unit {
        input["duration_unit"] = json!(unit);
    }
    if let Some(source) = &field.requires_positive {
        input["requires_positive"] = json!(source);
    }
    if field.reference {
        input["reference"] = json!(true);
    }
    if let Some(bounds) = &field.bounds {
        input["bounds"] = json!(bounds);
    }
    match field.control.map(|s| s.trim_start_matches("nullable_")) {
        Some("repeatable_text") => input["max_items"] = json!(hug_core::MAX_ITEMS),
        Some("repeatable_record") => {
            input["max_items"] = json!(hug_core::MAX_ROWS);
            input["item_fields"]=field.item_fields.iter().map(|child|{
                if child.name.starts_with('_')||child.has_file_hint()||child.reference|| !child.item_fields.is_empty(){return Value::Null;}
                let mut item=json!({"name":child.name,"control":child.control,"required":child.required,
                   "type":child.annotation,"choices":child.choices,"rows":child.rows});
                input_hints(child,&mut item);
                item
            }).collect();
        }
        _ => (),
    }
}

fn controls(node: &hug_source::LayoutNode, model: &mut Value) {
    if node.kind == "form" {
        if let Some(inputs) = node.row_inputs() {
            model["row_inputs"] = inputs
                .iter()
                .map(|field| json!({"name":field.name, "can_identify":field.choices.is_empty()}))
                .collect();
        }
        model["preview_inputs"] = node
            .form_fields()
            .iter()
            .map(|f| {
                let Some(kind) = f.control.filter(|_| !f.has_file_hint()) else {
                    return json!({"name":f.name});
                };
                let mut input = json!({"name":f.name,"control":kind,"required":f.required,
                "integer": f.annotation.as_deref().is_some_and(|a| a.starts_with("int")),
                "choices":f.choices,"selected":f.default_choice,"rows":f.rows});
                input_hints(f, &mut input);
                input
            })
            .collect();
    } else if node.kind == "table" {
        let filters: Vec<_> = node
            .selected_filters()
            .filter_map(|f| {
                let selected = f.choices.get(f.default_choice?)?;
                Some(json!({"name":f.name,"choices":f.choices,"default":selected}))
            })
            .collect();
        if !filters.is_empty() {
            model["preview_filters"] = Value::Array(filters);
        }
    }
    for (index, child) in node.children.iter().enumerate() {
        controls(child, &mut model["children"][index]);
    }
}

pub(crate) fn section_model(root: &hug_source::LayoutNode) -> Value {
    let mut model = json!(root);
    controls(root, &mut model);
    model
}

pub(crate) fn attach_modeling(view: &mut Value, path: &Path, source: &str) {
    if let Ok(description) = hug_source::modeling::describe(path, source) {
        if !description.records.is_empty() {
            view["modeling"] = json!(description);
        }
    }
}

pub(crate) fn page_model(page: &PageLayout) -> Value {
    let mut model = json!(page);
    controls(&page.root, &mut model["root"]);
    model
}

fn document(path: &Path, revision: &str, page: &PageLayout, readonly: Option<String>) -> Value {
    // Keep picker eligibility separate from the public page projection. A
    // parameter can describe a group rather than an individual form control.
    fn choices(
        node: &hug_source::LayoutNode,
        key: &str,
        by_layer: &mut Value,
        filters: &mut Value,
    ) {
        if node.kind == "form" {
            let inputs: Vec<_> = node
                .fields
                .iter()
                .filter(|name| node.accepts_success_field(name))
                .collect();
            by_layer[key] = json!(inputs);
        } else if !node.available_filters().is_empty() {
            filters[key] = json!(node
                .available_filters()
                .iter()
                .map(|f| json!({"name":f.name,"choices":f.choices,"selected":f.default_choice}))
                .collect::<Vec<_>>());
        }
        for (index, child) in node.children.iter().enumerate() {
            choices(child, &format!("{key}.{index}"), by_layer, filters);
        }
    }
    let mut fields = json!({});
    let mut filters = json!({});
    choices(&page.root, "0", &mut fields, &mut filters);
    json!({
        "success_inputs":fields,"available_filters":filters,"incoming_navigation":[],
        "revision":revision, "name":page.name, "line":page.line,
        "settings":path.file_name().unwrap_or_default().to_string_lossy(),
        "html": preview::page(page), "page":page_model(page), "readonly":readonly,
        "overrides":{"edits":[]}
    })
}

pub fn change(
    path: &Path,
    name: &str,
    revision: &str,
    edits: &[layout::Edit],
    actor: Option<&hug_author::Target>,
    mode: Mode,
    digest: Option<String>,
) -> Result<Value, String> {
    let snapshot = Snapshot::read(path)?;
    let original =
        String::from_utf8(snapshot.source_bytes()?).map_err(|_| "Page edits require UTF-8.")?;
    let sources = Sources::load(path, &snapshot, &original)?;
    if sources.ambiguous || sources.revision != revision {
        return Err(
            "The page or companion changed. Reopen it and review your layout edits.".into(),
        );
    }
    let module = local_name(path)?;
    if actor.is_some() && sources.dependencies.len() != 2 * sources.files.len() {
        return Err("Check the encoding of each imported module before editing this page.".into());
    }
    let (candidate, layout, sections) =
        layout::apply_in(&sources.files, module, &original, name, edits, actor)?;
    let mut files = sources.files;
    let file = module.to_str().ok_or("Use a UTF-8 module name.")?;
    files.insert(file.to_owned(), candidate.clone());
    let html = match crate::editor::existing_site(&files, file) {
        Ok(style)
            if sections
                .iter()
                .any(|s| s.uses.iter().any(|u| u.page == name)) =>
        {
            preview::page_with_sections(&layout, &style.unwrap_or_default(), &sections)?
        }
        Ok(Some(site)) => preview::page_with_site(&layout, &site)?,
        Ok(None) => preview::page(&layout),
        Err(_) => {
            return Err(
                "Check the site declaration and local links before editing the page.".into(),
            )
        }
    };
    if matches!(mode, Mode::Preview) {
        return Ok(json!({"page":page_model(&layout),"html":html}));
    }
    let expected = format!(
        "{:x}",
        Sha256::new()
            .chain_update(b"page")
            .chain_update(revision)
            .chain_update(name.as_bytes())
            .chain_update([0])
            .chain_update(&candidate)
            .finalize()
    );
    if matches!(mode, Mode::Review) {
        let diff = TextDiff::from_lines(&original, &candidate)
            .unified_diff()
            .context_radius(0)
            .to_string();
        return Ok(json!({"page":page_model(&layout),"html":html,"diff":diff,"digest":expected}));
    }
    if digest.as_deref() != Some(&expected) {
        return Err("Review this exact Python change before saving.".into());
    }
    if sources.dependencies.is_empty() {
        let (scope, replacement) = changed_range(&original, &candidate);
        snapshot.save_layout(snapshot.revision(), scope, replacement)?;
    } else {
        let mut dependencies = sources.dependencies;
        dependencies.push((
            module.with_extension("hug.toml"),
            snapshot.companion_bytes(),
        ));
        let edit = crate::transaction::Change {
            path: module.into(),
            before: Some(original.into_bytes()),
            after: Some(candidate.as_bytes().to_vec()),
        };
        let tx = crate::transaction::Transaction::prepare(
            path.parent().ok_or("Missing project directory.")?,
            vec![edit],
            dependencies,
        )?;
        tx.commit()?;
    }
    let saved = Snapshot::read(path)?;
    if saved.source_bytes()? != candidate.as_bytes() {
        return Err("The page changed again after saving. Check the file in your editor.".into());
    }
    describe(path, name, &saved)?.ok_or_else(|| "Saved page changed. Reopen the file.".into())
}

// A reviewed batch may change a local form declaration and its use site.
// Keep both boundaries on complete characters even for similar Unicode.
fn changed_range<'a>(before: &str, after: &'a str) -> (std::ops::Range<usize>, &'a [u8]) {
    let same = |(a, b): &(char, char)| a == b;
    let start: usize = before
        .chars()
        .zip(after.chars())
        .take_while(same)
        .map(|(c, _)| c.len_utf8())
        .sum();
    let tail: usize = before[start..]
        .chars()
        .rev()
        .zip(after[start..].chars().rev())
        .take_while(same)
        .map(|(c, _)| c.len_utf8())
        .sum();
    (
        start..before.len() - tail,
        &after.as_bytes()[start..after.len() - tail],
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn utf8_edges_and_separated_changes() {
        for (before, after) in [
            ("abc🧊d", "abc🧡d"),
            ("title and body", "Title and Body"),
            ("same", "same"),
            ("abc", "ab"),
            ("ab", "abc"),
        ] {
            let (range, value) = changed_range(before, after);
            let mut result = before.to_owned();
            result.replace_range(range, std::str::from_utf8(value).unwrap());
            assert_eq!(result, after);
        }
    }
}

#[test]
fn component_label_review_save_reopen_preserves_actions() {
    let temp = tempfile::tempdir().unwrap();
    let file = temp.path().join("app.py");
    let app = r#"from hug import ui
raise RuntimeError("inert")
@ui.page("/", state=dict)
def main(state):
    return ui.column(ui.display("Heading"), ui.button("Action", handler, "private", key="safe"))
"#;
    std::fs::write(&file, app).unwrap();
    let read = || {
        describe(&file, "main", &Snapshot::read(&file).unwrap())
            .unwrap()
            .unwrap()
    };
    let before = read();
    assert_eq!(before["page"]["component_version"], 1);
    assert!(!before.to_string().contains("private"));
    let control = &before["page"]["root"]["children"][1];
    assert_eq!(control["kind"], "opaque");
    assert_eq!(control["properties"]["preview_kind"]["value"], "button");
    let revision = before["revision"].as_str().unwrap();
    let edit = [layout::Edit::Text {
        path: vec![0],
        value: "Updated".into(),
    }];
    let review = change(&file, "main", revision, &edit, None, Mode::Review, None).unwrap();
    assert_eq!(std::fs::read_to_string(&file).unwrap(), app);
    change(
        &file,
        "main",
        revision,
        &edit,
        None,
        Mode::Save,
        Some(review["digest"].as_str().unwrap().into()),
    )
    .unwrap();
    assert_eq!(
        read()["page"]["root"]["children"][0]["properties"]["text"]["value"],
        "Updated"
    );
    assert!(change(&file, "main", revision, &edit, None, Mode::Review, None).is_err());
    assert!(std::fs::read_to_string(&file)
        .unwrap()
        .ends_with("ui.button(\"Action\", handler, \"private\", key=\"safe\"))\n"));
}
