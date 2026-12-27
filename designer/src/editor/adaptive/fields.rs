//! Shared presentation belongs to one reviewed module and its root layout.
use super::{visual, Snapshot, Symbol, Target, Transaction, STALE};
use hug_render::preview;
use serde_json::{json, Value};
use std::{collections::BTreeMap, path::Path, sync::Arc};

#[derive(serde::Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub(super) struct Patch {
    target: usize,
    name: String,
    control: String,
    revision: String,
    values: visual::InputStyle,
}

pub(super) fn plan(
    patches: &[Patch],
    targets: &[Arc<Target>],
    symbols: &[Symbol],
    snapshot: &Snapshot,
    scope: &str,
    canvas: &mut Value,
) -> Result<Vec<u8>, String> {
    if canvas["shared_fields"] != true || canvas["scope"] != scope {
        return Err("Open a finished module directly or choose a module at the project root to save fields and layout together.".into());
    }
    let mut changes = BTreeMap::new();
    let mut affected = BTreeMap::new();
    for patch in patches {
        if snapshot.revision() != patch.revision {
            return Err(STALE.into());
        }
        let target = targets.get(patch.target).ok_or(STALE)?;
        let id = format!("{scope}:{}", target.name);
        let tool = &canvas["tools"][&id];
        let visible = canvas["sections"].as_array().ok_or(STALE)?.iter().any(|s| {
            s["names"]
                .as_array()
                .is_some_and(|names| names.iter().any(|n| n == &target.name))
        });
        if tool["target"] != patch.target || !visible {
            return Err(
                "Choose a visible form in the selected module or discard its staged field changes."
                    .into(),
            );
        }
        let symbol = symbols
            .iter()
            .find(|s| s.path == Path::new(scope) && s.name == target.name)
            .ok_or(STALE)?;
        if !symbol.authored_surfaces.is_empty()
            || symbol.placeholder_line.is_some()
            || !symbol
                .adaptive_fields()
                .any(|f| f.name == patch.name && f.control == Some(patch.control.as_str()))
            || patch
                .name
                .split('.')
                .any(|part| !hug_render::public_identifier(part))
        {
            return Err("Choose an editable public input in this form.".into());
        }
        if changes
            .insert(
                (target.name.as_str(), patch.name.as_str()),
                json!(patch.values),
            )
            .is_some()
        {
            return Err("Review each shared input once.".into());
        }
        affected.insert(id, (symbol, patch.target));
    }
    let candidate = snapshot.edit_fields(&changes)?;
    for (id, (symbol, index)) in affected {
        let presentation = preview::candidate(symbol, &candidate)?;
        preview::render(symbol, &presentation)?;
        // Keep independent facts such as draft inputs and record names.
        canvas["tools"][&id]["fields"] =
            super::canvas::tool(symbol, index, &candidate)?["fields"].take();
    }
    Ok(candidate.into_bytes())
}

/// Context can include unrelated functions in the same companion.
pub(super) fn review(tx: &Transaction, response: &mut Value) -> Result<(), String> {
    if let Some(change) = tx
        .changes()
        .iter()
        .find(|c| c.path.to_str().is_some_and(|p| p.ends_with(".hug.toml")))
    {
        let file = change.path.to_str().ok_or(STALE)?;
        response["shared_fields"] = json!(true);
        response["review"]=json!([format!("Shared input settings in {file} also apply when opening the function directly. Screen-specific placement overrides still take precedence.")]);
        response["diff"] = json!(super::super::creation::diff_with_context(tx, 0)?);
    } else {
        response["diff"] = json!(super::diff(tx)?);
    }
    Ok(())
}
