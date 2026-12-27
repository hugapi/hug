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

pub(super) fn verify(root: &Path, scope: &str, revision: &str) -> Result<(), String> {
    if reviewed(root, scope)?.revision != revision {
        return Err(STALE.into());
    }
    Ok(())
}

// Build an allowlist, never a serialized Symbol with examples, raw signatures,
// defaults, Python expressions, selected values or implementation details.
fn tool(symbol: &Symbol, target: usize, settings: &str) -> Result<Value, String> {
    let saved = if settings.is_empty() {
        Presentation::default()
    } else {
        preview::candidate(symbol, settings).map_err(|_| crate::editor::INVALID)?
    };
    let names = symbol
        .fields
        .iter()
        .map(|f| f.name.clone())
        .collect::<Vec<_>>();
    let props = describe_presentation(&names, &symbol.name, &saved, "saved");
    let fields = symbol
        .fields
        .iter()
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
        let label = if name.contains('.') && caption["label"]["source"] == "inferred" {
            json!(name.split('.').map(title).collect::<Vec<_>>().join(" · "))
        } else {
            caption["label"]["value"].clone()
        };
        let control = field.control.ok_or(STALE)?;
        let mut input = json!({
            "name":name,"reference":field.reference, "control":control, "type":field.annotation, "required":field.required,
            "nullable":field.nullable(), "choices":field.choices, "label":label,
            "hint":caption["hint"]["value"], "rows":caption["rows"]["value"].as_u64().or(field.rows.map(u64::from))
        });
        if control.trim_start_matches("nullable_") == "repeatable_text" {
            input["max_items"] = json!(hug_core::MAX_ITEMS);
        }
        if let Some(unit) = field.duration_unit {
            input["duration_unit"] = json!(unit);
        }
        if let Some(source) = &field.requires_positive {
            input["available_if"] =
                json!({"field":source,"op":"positive","message":"Enter a positive value first."});
        }
        if let Some(bounds) = &field.bounds {
            input["bounds"] = json!(bounds);
        }
        controls.push(input);
    }
    let mut tool = json!({
        "target":target, "name":symbol.name, "title":saved.title().map(str::to_owned).unwrap_or_else(||title(&symbol.name)),
        "button":props["button"]["value"], "fields":controls,
        "description":symbol.doc.chars().take(512).filter(|c| !c.is_control()).collect::<String>(),
    });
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
    let mut result = project(
        &symbols,
        file,
        text,
        snapshot.toml(),
        ids,
        &selected.revision,
    )?;
    if let Some(line) = generated {
        result["unfinished"] = json!({"name":symbols[0].name,"body_line":line});
    }
    verify(root, file, &selected.revision)?;
    Ok(result)
}

pub(super) fn project(
    symbols: &[Symbol],
    file: &str,
    text: &str,
    presentation: &str,
    mut ids: BTreeMap<&str, usize>,
    revision: &str,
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
        tools.insert(id.clone(), tool(symbol, target, presentation)?);
        eligible.push(id);
    }
    if !ids.is_empty() || pinned.len() != order.len() {
        return Err(STALE.into());
    }
    let description = visual::describe(symbols, text, file)?;
    let sections = visual::visible(
        &description,
        file,
        &adaptive::sections(&model, &origins.organization),
    );
    let mut result = serde_json::to_value(description).map_err(|_| STALE)?;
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
