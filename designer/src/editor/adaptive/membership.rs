//! Retain just public membership and refresh edges with the exact reviewed
//! transaction. Saved history belongs to that module even after browsing away.
use super::{adaptive, settings, visual, Symbol, STALE};
use serde_json::{json, Value};
use std::{collections::BTreeSet, path::Path};

#[derive(serde::Serialize, PartialEq)]
struct Members {
    curated: bool,
    included: BTreeSet<String>,
}

pub(super) struct Change {
    scope: String,
    before: Members,
    after: Members,
    results: Value,
}

impl Change {
    pub(super) fn review(&self, forward: bool) -> Value {
        let (before, after) = if forward {
            (&self.before, &self.after)
        } else {
            (&self.after, &self.before)
        };
        json!({"scope":self.scope,"before":before,"after":after,"results":self.results})
    }
}

pub(super) fn compare(
    symbols: &[Symbol],
    scope: &str,
    text: &str,
    candidate: &str,
) -> Result<Option<Change>, String> {
    if text == candidate || !scope.ends_with(".py") {
        return Ok(None);
    }
    let Some(module) = symbols
        .chunk_by(|a, b| a.path == b.path)
        .find(|items| items[0].path == Path::new(scope))
    else {
        return Err(STALE.into());
    };
    let eligible = adaptive::project(module)
        .entries
        .into_iter()
        .filter(|item| item.eligible)
        .map(|item| format!("{scope}:{}", item.name))
        .collect::<BTreeSet<_>>();
    let project = |doc: &str| -> Result<Members, String> {
        let only = visual::describe(module, doc, scope)?.design.members;
        let hidden = settings::organization(doc, scope)?.hidden;
        let mut included = only.as_ref().map_or_else(
            || eligible.clone(),
            |names| {
                names
                    .iter()
                    .filter(|name| eligible.contains(*name))
                    .cloned()
                    .collect()
            },
        );
        for name in hidden {
            included.remove(&name);
        }
        Ok(Members {
            curated: only.is_some(),
            included,
        })
    };
    let before = project(text).or_else(|error| {
        // A rename can invalidate several module preferences together. For
        // comparison only, remove missing IDs while retaining every live hide
        // and the original visual design. Never save this temporary document.
        let (layout, mut order) = settings::scope_preferences(text, scope)?;
        let mut org = settings::organization(text, scope)?;
        order.retain(|id| eligible.contains(id));
        org.hidden.retain(|id| eligible.contains(id));
        org.groups.retain(|id, _| eligible.contains(id));
        let baseline = settings::plan_file(module, text, scope, layout.as_deref(), &order, &org)?;
        if baseline != text {
            return project(&baseline);
        }
        // Result repairs use the same proposed baseline
        // as the canvas without treating a stale mapping as automatic membership.
        let proposal = visual::propose_result_unlinks(module, text, scope)
            .map(|r| r.proposal)
            .or_else(|| visual::propose_result_resets(module, text, scope).map(|r| r.proposal))
            .ok_or(error)?;
        project(&proposal)
    })?;
    let after = project(candidate)?;
    if before == after {
        return Ok(None);
    }
    let mut results = json!({});
    for symbol in module {
        let reader = format!("{scope}:{}", symbol.name);
        if !eligible.contains(&reader) {
            continue;
        }
        let Some(rows) = symbol.display_rows() else {
            continue;
        };
        let (kind, names) = if rows.after.is_empty() {
            ("passive_after", &rows.passive_after)
        } else {
            ("after", &rows.after)
        };
        let links: Vec<_> = names
            .iter()
            .map(|name| format!("{scope}:{name}"))
            .filter(|key| eligible.contains(key))
            .collect();
        if !links.is_empty() {
            results[reader] = json!({(kind):links});
        }
    }
    Ok(Some(Change {
        scope: scope.to_owned(),
        before,
        after,
        results,
    }))
}
