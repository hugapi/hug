//! Presentation-only copying into an unsent draft. A display annotation
//! cannot establish a read edge, a resource identifier or permission.
use super::{Design, ResultShape, Symbol};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Prefill {
    pub target: String,
    /// Qualified public form input to visible public result column.
    pub fields: BTreeMap<String, String>,
}

pub fn copyable_text(name: &str) -> bool {
    name.split('.').all(|part| {
        !part.is_empty()
            && !part.starts_with('_')
            && !crate::hide_default(part)
            && !part.split('_').any(|s| {
                matches!(
                    s.to_ascii_lowercase().as_str(),
                    "id" | "identity"
                        | "revision"
                        | "version"
                        | "key"
                        | "actor"
                        | "owner"
                        | "permission"
                        | "role"
                )
            })
    })
}

pub fn draft_inputs(symbol: &Symbol) -> Vec<&str> {
    if !symbol.public
        || symbol.has_private_input
        || !symbol.authored_surfaces.is_empty()
        || symbol.display_rows().is_some()
    {
        return vec![];
    }
    symbol
        .fields
        .iter()
        .filter(|f| {
            f.control == Some("text")
                && f.annotation.as_deref() == Some("str")
                && !f.inferred_from_default
                && !f.reference
                && f.choices.is_empty()
                && copyable_text(&f.name)
        })
        .map(|f| f.name.as_str())
        .collect()
}

pub(super) fn check(
    design: &Design,
    results: &BTreeMap<String, ResultShape>,
    bound: &BTreeMap<String, &Symbol>,
    hidden: &[String],
    scope: &str,
) -> Result<(), String> {
    let visible = |id: &str| {
        bound.contains_key(id)
            && !hidden.iter().any(|n| n == id)
            && design
                .members
                .as_ref()
                .is_none_or(|m| m.iter().any(|n| n == id))
    };
    for (id, link) in &design.prefills {
        if !visible(id) || !visible(&link.target) || id == &link.target {
            return Err("Disconnect the prefill or restore both the result and its separate destination form.".into());
        }
        let source = bound[id]
            .display_rows()
            .ok_or("Select an automatic record result to prefill a draft.")?;
        let writers = if source.after.is_empty() {
            &source.passive_after
        } else {
            &source.after
        };
        if !writers
            .iter()
            .any(|writer| visible(&format!("{scope}:{writer}")))
        {
            return Err(
                "Keep a linked action visible for this reader or remove its prefill.".into(),
            );
        }
        let view = design.results.get(id)
          .filter(|v|v.targets.is_empty() && v.narrow.is_none() && v.wide.is_none())
          .and_then(|v|v.shared.as_ref()).filter(|v|v.kind=="selection")
          .ok_or("Prefill requires Shared Selection without width or target overrides. Disconnect before changing views.")?;
        let shape = results
            .get(id)
            .ok_or("Check the prefill reader's public columns.")?;
        let shown = view.fields.as_ref().unwrap_or(&shape.columns);
        let inputs = draft_inputs(bound[&link.target]);
        if link.fields.is_empty()
            || link.fields.iter().any(|(input, column)| {
                !inputs.contains(&input.as_str())
                    || !shown.contains(column)
                    || !copyable_text(column)
                    || source.output_only.contains(column)
                    || !shape
                        .fields
                        .iter()
                        .any(|f| f.name == *column && f.kind == "str")
            })
        {
            return Err("Map visible plain text columns to public text inputs. Keep generated fields, identifiers, revision and access data out of prefill.".into());
        }
    }
    Ok(())
}
