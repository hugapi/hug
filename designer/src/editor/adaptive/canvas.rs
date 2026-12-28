//! An inert module canvas. Scope comes from the project's verified inventory.
//! A revision covers the module, package initializers, layout and presentation.
use super::{Target, MISSING, STALE};
use crate::{storage::Snapshot, transaction};
use hug_render::{describe_presentation, preview, Presentation};
use hug_source::{
    adaptive::{self, settings, visual},
    Symbol,
};
use serde_json::{json, Value};
use std::{
    collections::BTreeMap,
    path::Path,
    sync::{atomic::Ordering, Arc},
};

pub(super) fn reviewed(root: &Path, scope: &str) -> Result<adaptive::ReviewedModule, String> {
    let module = scope
        .strip_suffix(".py")
        .filter(|s| !s.contains('.'))
        .ok_or(MISSING)?;
    let reviewed = adaptive::review(root, &module.replace('/', ".")).map_err(|_| {
        "Select an unambiguous module in the project. Check file names, links and package roots."
    })?;
    if reviewed.path != root.join(scope) {
        return Err(STALE.into());
    }
    Ok(reviewed)
}

pub(in crate::editor) fn verify(root: &Path, scope: &str, revision: &str) -> Result<(), String> {
    if reviewed(root, scope)?.revision != revision {
        return Err(STALE.into());
    }
    Ok(())
}

// Build an allowlist, never a serialized Symbol with examples, raw signatures,
// defaults, Python expressions, selected values or implementation details.
pub(in crate::editor) fn tool(
    symbol: &Symbol,
    target: usize,
    settings: &str,
) -> Result<Value, String> {
    let saved = if settings.is_empty() {
        Presentation::default()
    } else {
        preview::candidate(symbol, settings).map_err(|_| crate::editor::INVALID)?
    };
    let names = symbol
        .adaptive_fields()
        .map(|f| f.name.clone())
        .collect::<Vec<_>>();
    let props = describe_presentation(&names, &symbol.name, &saved, "saved");
    let automatic_props = (!settings.is_empty())
        .then(|| describe_presentation(&names, &symbol.name, &Presentation::default(), "inferred"));
    let defaults = automatic_props.as_ref().unwrap_or(&props);
    let fields = symbol
        .adaptive_fields()
        .map(|field| (field.name.as_str(), field))
        .collect::<BTreeMap<_, _>>();
    let mut controls = Vec::new();
    for key in props["order"]["value"].as_array().ok_or(STALE)? {
        let name = key.as_str().ok_or(STALE)?;
        let field = fields.get(name).ok_or(STALE)?;
        if name.split('.').any(|p| p.is_empty() || p.starts_with('_')) {
            return Err(STALE.into());
        }
        let caption = &props["fields"][name];
        // Keep the explicit declaration even when it matches today's fallback.
        // Only presentation properties belong here, never Python input defaults.
        let mut automatic = json!({});
        if name.contains('.') {
            automatic["label"] = json!(name.split('.').map(title).collect::<Vec<_>>().join(" · "));
        } else {
            automatic["label"] = defaults["fields"][name]["label"]["value"].clone();
        }
        if let Some(rows) = field.rows {
            automatic["rows"] = json!(rows);
        }
        let mut declared = json!({});
        for key in ["label", "hint", "rows"] {
            if caption[key]["source"] == "saved" {
                declared[key] = caption[key]["value"].clone();
            }
        }
        let label = if name.contains('.') && caption["label"]["source"] == "inferred" {
            &automatic["label"]
        } else {
            &caption["label"]["value"]
        };
        let control = field.control.ok_or(STALE)?;
        let mut input = json!({
            "name":name,"reference":field.reference, "control":control, "type":field.annotation, "required":field.required,
            "nullable":field.nullable(), "choices":field.choices, "label":label,
            "hint":caption["hint"]["value"], "rows":caption["rows"]["value"].as_u64().or(field.rows.map(u64::from)),
            "automatic":automatic, "saved":declared,
        });
        if field.inferred_from_default {
            input["inferred_from_default"] = json!(true);
        }
        crate::pages::input_hints(field, &mut input);
        controls.push(input);
    }
    let mut tool = json!({
        "target":target, "name":symbol.name, "title":saved.title().map(str::to_owned).unwrap_or_else(||title(&symbol.name)),
        "button":props["button"]["value"], "fields":controls,
        "scalar_result":crate::run::Focus::scalar_result(symbol),
        "description":symbol.doc.chars().take(512).filter(|c| !c.is_control()).collect::<String>(),
    });
    if props["button"]["source"] == "saved" {
        tool["button_saved"] = json!(true);
    }
    if crate::run::Focus::scalar_result(symbol) {
        tool["result_type"] = json!(symbol.return_type);
    }
    for key in ["result_label", "result_hint", "wrap_result"] {
        if let Some(property) = props.get(key) {
            tool[key] = property["value"].clone();
        }
    }
    Ok(tool)
}

fn title(name: &str) -> String {
    name.split('_')
        .filter_map(|word| {
            let mut chars = word.chars();
            Some(format!(
                "{}{}",
                chars.next()?.to_uppercase(),
                chars.as_str()
            ))
        })
        .collect::<Vec<_>>()
        .join(" ")
}

pub(super) fn describe(
    root: &Path,
    file: &str,
    targets: &[Arc<Target>],
    text: &str,
    saved: bool,
) -> Result<Value, String> {
    let selected = reviewed(root, file)?;
    if saved
        && transaction::read_layout(root)?
            .as_deref()
            .unwrap_or_default()
            != text.as_bytes()
    {
        return Err(STALE.into());
    }
    let snapshot = Snapshot::read(&selected.path)?;
    let bytes = snapshot.source_bytes()?;
    let source = std::str::from_utf8(&bytes).map_err(|_| STALE)?;
    let (mut symbols, page) =
        adaptive::module_from_text(Path::new(file), source).map_err(|_| STALE)?;
    if page || symbols.iter().any(|s| !s.authored_surfaces.is_empty()) {
        return Err("Open the authored application to review its registrations.".into());
    }
    let ids = targets
        .iter()
        .enumerate()
        .filter(|(_, t)| !t.removed.load(Ordering::Relaxed) && t.source == selected.path)
        .map(|(index, t)| (t.name.as_str(), index))
        .collect::<BTreeMap<_, _>>();
    let generated = super::sketch::generated(source, &symbols);
    if generated.is_some() {
        symbols[0].placeholder_line = None;
    }
    let render = |layout: &str| {
        project(
            &symbols,
            file,
            layout,
            snapshot.toml(),
            ids.clone(),
            &selected.revision,
            source,
        )
    };
    let mut result = match render(text) {
        Err(error) if saved && generated.is_none() => {
            // The saved document still owns the revision. Only the review
            // preview may remove a stale reference, never its source mapping.
            let (candidate, reset) =
                if let Some(repair) = visual::propose_result_unlinks(&symbols, text, file) {
                    let links: Vec<_> = repair
                        .links
                        .into_iter()
                        .map(|(target, source)| json!({"target":target,"source":source}))
                        .collect();
                    (repair.proposal, json!({"unlinks":links}))
                } else if let Some(repair) = visual::propose_result_resets(&symbols, text, file) {
                    let resets: Vec<_> = repair
                        .resets
                        .into_iter()
                        .map(|(target, width)| json!({"target":target,"width":width}))
                        .collect();
                    let reset = match resets.as_slice() {
                        [one] => one.clone(),
                        _ => json!({"changes":resets}),
                    };
                    (repair.proposal, reset)
                } else {
                    return Err(error);
                };
            let mut proposed = render(&candidate)?;
            proposed["result_reset"] = reset;
            proposed
        }
        other => other?,
    };
    if let Some(line) = generated {
        result["unfinished"] = json!({"name":symbols[0].name,"body_line":line});
    }
    if saved
        && generated.is_none()
        && file.ends_with(".py")
        && !file.contains('/')
        && result.get("result_reset").is_none()
    {
        if snapshot.companion_bytes().is_none()
            && text.is_empty()
            && transaction::read_layout(root)?.is_none()
            && transaction::Transaction::isolated(root, file, source)
        {
            let links = crate::model_edit::link::choices(Path::new(file), source);
            if !links.is_empty() {
                result["reference_links"] = json!(links);
            }
        }
        if let Ok(choices) = crate::refresh::choices(Path::new(file), source, text) {
            if !choices.readers.is_empty() && !choices.writers.is_empty() {
                result["refresh"] = json!(choices);
            }
        }
    }
    if !file.contains('/')
        && generated.is_none()
        && result.get("unfinished").is_none()
        && result.get("result_reset").is_none()
    {
        result["shared_fields"] = json!(true);
    }
    storage(&mut result, file, source);
    verify(root, file, &selected.revision)?;
    Ok(result)
}

/// Attach facts only to the inspected projection. Never include them in
/// editable settings or infer a refresh declaration from a method name.
pub(super) fn storage(view: &mut Value, file: &str, source: &str) {
    crate::pages::attach_modeling(view, std::path::Path::new(file), source);
    let Ok(mut collections) = hug_source::storage::describe(source) else {
        return;
    };
    for collection in &mut collections {
        collection.operations.retain(|operation| {
            view["tools"]
                .get(format!("{file}:{}", operation.function))
                .is_some()
        });
    }
    if !collections.is_empty() {
        view["storage"] = json!(collections);
    }
}

// Dotted names come from hug-source's verified dataclass expansion.
// Recover the parameter's bare type from the same bytes. Display signatures
// intentionally omit unsupported annotations and are never parsed as code.
fn record_inputs(
    source: &str,
    symbols: &BTreeMap<&str, &Symbol>,
    file: &str,
    tools: &mut BTreeMap<String, Value>,
) {
    use ruff_python_ast::{Expr, Stmt};
    if !symbols
        .values()
        .any(|s| s.fields.iter().any(|f| f.name.contains('.')))
    {
        return;
    }
    let Ok(parsed) = ruff_python_parser::parse_module(source) else {
        return;
    };
    for statement in &parsed.syntax().body {
        let Stmt::FunctionDef(f) = statement else {
            continue;
        };
        let Some(symbol) = symbols.get(f.name.as_str()) else {
            continue;
        };
        if !symbol.library_bindable || symbol.has_private_input || symbol.fields.is_empty() {
            continue;
        }
        let mut params = f.parameters.iter();
        let Some(param) = params.next() else { continue };
        let Some(Expr::Name(record)) = param.annotation() else {
            continue;
        };
        let name = record.id.as_str();
        let parameter = param.name().as_str();
        if name.starts_with('_') || params.next().is_some() || !symbol.fields.iter().all(|field| {
            matches!(field.name.split_once('.'), Some((root, leaf)) if root == parameter && !leaf.contains('.'))
        }) {
            continue;
        }
        if let Some(tool) = tools.get_mut(&format!("{file}:{}", symbol.name)) {
            tool["record"] = json!({"name":name, "parameter":parameter});
        }
    }
}

// A result shape alone does not imply a read edge. Expose only direct
// refresh declarations, proven passive readers and safe copy candidates.
fn linked_filters(
    results: &mut Value,
    symbols: &[Symbol],
    file: &str,
    tools: &BTreeMap<String, Value>,
) {
    for symbol in symbols {
        let Some(rows) = symbol.display_rows() else {
            continue;
        };
        let Some(shape) = results.get_mut(format!("{file}:{}", symbol.name)) else {
            continue;
        };
        if rows.page_size.is_none()
            && symbol.library_bindable
            && !symbol.has_private_input
            && !rows.record.starts_with('_')
            && tools.contains_key(&format!("{file}:{}", symbol.name))
        {
            shape["record"] = json!(rows.record);
            shape["output_only"] = json!(rows.output_only);
        }
        let explicit = !rows.after.is_empty();
        let writers: Vec<_> = (if explicit {
            &rows.after
        } else {
            &rows.passive_after
        })
        .iter()
        .map(|name| format!("{file}:{name}"))
        .filter(|key| tools.contains_key(key))
        .collect();
        shape[if explicit { "after" } else { "passive_after" }] = json!(writers);
        shape["copy_columns"] = json!(shape["fields"]
            .as_array()
            .into_iter()
            .flatten()
            .filter(|f| f["kind"] == "str")
            .filter_map(|f| f["name"].as_str())
            .filter(|n| visual::copyable_text(n) && !rows.output_only.iter().any(|v| v == n))
            .collect::<Vec<_>>());
        if let Some(size) = rows.page_size {
            shape["page_size"] = json!(size);
        }
        if writers.is_empty()
            || !explicit
            || symbol.adaptive_fields().next().is_none()
            || !symbol.adaptive_fields().all(|f| f.table_filter())
        {
            continue;
        }
        shape["filters"] = Value::Array(
            symbol
                .adaptive_fields()
                .map(|field| {
                    json!({
                        "name":field.name, "label":title(&field.name),
                        "choices":field.choices,"selected":field.default_choice,
                    })
                })
                .collect(),
        );
    }
}

pub(super) fn project(
    symbols: &[Symbol],
    file: &str,
    text: &str,
    presentation: &str,
    mut ids: BTreeMap<&str, usize>,
    revision: &str,
    source: &str,
) -> Result<Value, String> {
    let (model, origins) = settings::resolve_model(adaptive::project(symbols), text, file, true)?;
    let (preference, order) = settings::scope_preferences(text, file)?;
    let by_name = symbols
        .iter()
        .map(|s| (s.name.as_str(), s))
        .collect::<BTreeMap<_, _>>();
    let mut eligible = Vec::new();
    let mut pinned = Vec::new();
    let mut tools = BTreeMap::new();
    for entry in &model.entries {
        let target = ids.remove(entry.name.as_str()).ok_or(STALE)?;
        if !entry.eligible {
            continue;
        }
        let id = format!("{file}:{}", entry.name);
        if pinned.len() < order.len() {
            if order[pinned.len()] != id {
                return Err(STALE.into());
            }
            pinned.push(target);
        }
        let symbol = by_name.get(entry.name.as_str()).ok_or(STALE)?;
        let mut description = tool(symbol, target, presentation)?;
        description["draft_inputs"] = json!(visual::draft_inputs(symbol));
        tools.insert(id.clone(), description);
        eligible.push(id);
    }
    if !ids.is_empty() || pinned.len() != order.len() {
        return Err(STALE.into());
    }
    let description = visual::describe(symbols, text, file)?;
    for id in visual::manual_visibility(symbols, file, &description.design) {
        if let Some(tool) = tools.get_mut(&id) {
            tool["manual_visibility"] = json!(true);
        }
    }
    let sections = visual::visible(
        &description,
        file,
        &adaptive::sections(&model, &origins.organization),
    );
    let mut result = serde_json::to_value(description).map_err(|_| STALE)?;
    record_inputs(source, &by_name, file, &mut tools);
    linked_filters(&mut result["results"], symbols, file, &tools);
    let fields = result.as_object_mut().ok_or(STALE)?;
    for (name, value) in [
        ("scope", json!(file)),
        (
            "appearance",
            json!(adaptive::appearance::cascade(text, file, None)?),
        ),
        ("revision", json!(revision)),
        ("editable", json!(true)),
        ("layout", json!(model.layout)),
        (
            "preference",
            json!(preference.as_deref().unwrap_or("inherit")),
        ),
        ("order", json!(pinned)),
        ("organization", json!(origins.organization)),
        ("sections", json!(sections)),
        ("targets", json!(eligible)),
        ("tools", json!(tools)),
    ] {
        fields.insert(name.to_owned(), value);
    }
    if let Some((symbol, line)) = symbols.iter().find_map(|s| {
        s.public
            .then_some(s.placeholder_line)
            .flatten()
            .map(|line| (s, line))
    }) {
        fields.insert(
            "unfinished".to_owned(),
            json!({"name":symbol.name,"body_line":line}),
        );
    }
    Ok(result)
}

#[cfg(test)]
mod tests;
