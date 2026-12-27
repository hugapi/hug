//! Edit literal options on one verified placement, preserving its bindings.
use crate::{
    change_route::select,
    connect::{check_controls, set_keyword},
    page::{guarded, names, project},
    quoted,
    remove::{check_lines, same},
    Proposal, Target, Workspace,
};
use hug_source::{LayoutNode, LayoutProperty};
use std::collections::BTreeSet;

/// Set the fields cleared and focused after successful submission. Empty
/// clears and absent focus restore the corresponding default behavior.
pub fn set_form_success(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    clear_on_success: &[String],
    focus_on_success: Option<&str>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    edit_options(files, path, page, node, actor, "form", |form, call| {
        let mut seen = BTreeSet::new();
        if clear_on_success
            .iter()
            .any(|s| !form.accepts_success_field(s) || !seen.insert(s))
        {
            return Err("Choose each known public input at most once. Review nested or unresolved fields in Python.".into());
        }
        if focus_on_success.is_some_and(|s| !form.accepts_success_field(s)) {
            return Err("Choose a known public input for focus. Review nested or unresolved fields in Python.".into());
        }
        let clear = (!clear_on_success.is_empty()).then(|| clear_on_success.join(", "));
        let focus = focus_on_success.map(str::to_owned);
        let mut updated = call.to_owned();
        let mut review = Vec::new();
        for (key, value, literal, action) in [
            ("clear_on_success", clear, names(clear_on_success), "Clear"),
            (
                "focus_on_success",
                focus,
                focus_on_success.map(quoted).unwrap_or_default(),
                "Focus",
            ),
        ] {
            let old = form
                .properties
                .get(key)
                .map(|p| p.value.as_str())
                .filter(|s| !s.is_empty());
            if old == value.as_deref() {
                continue;
            }
            updated = set_keyword(&updated, key, value.as_ref().map(|_| literal.as_str()))?;
            review.push(format!(
                "{action} after success on {page}{node:?} changes from {} to {}.",
                old.unwrap_or("none"),
                value.as_deref().unwrap_or("none")
            ));
            if let Some(value) = value {
                form.properties.insert(
                    key.into(),
                    LayoutProperty {
                        value,
                        span: form.span,
                    },
                );
            } else {
                form.properties.remove(key);
            }
        }
        Ok((updated, review))
    })
}

// The callback updates the expected public layout independently of its source
// edit. Verify it against fresh source spans before returning any proposal.
pub(crate) fn edit_options(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    actor: Option<&Target>,
    kind: &str,
    edit: impl FnOnce(&mut LayoutNode, &str) -> Result<(String, Vec<String>), String>,
) -> Result<Proposal, Vec<String>> {
    let propose = || -> Result<Proposal, String> {
        let selected = select(files, path, page)?;
        let source = selected.source;
        check_lines(source)?;
        let mut expected = match actor {
            Some(provider) => guarded(selected.guarded, provider)?.root,
            None => selected.root,
        };
        check_controls(&expected)?;
        let control = node
            .iter()
            .try_fold(&mut expected, |parent, &index| {
                parent.children.get_mut(index)
            })
            .filter(|control| control.kind == kind)
            .ok_or_else(|| format!("Select an existing {kind}."))?;
        let span = control.span.start..control.span.end;
        let original = &source[span.clone()];
        let (replacement, review) = edit(control, original)?;
        if replacement == original {
            return Err(format!("The {kind} already uses these settings."));
        }
        let mut updated = source.to_owned();
        updated.replace_range(span, &replacement);
        let pages = project(files, path, &updated, page, actor)?;
        let after = pages
            .iter()
            .find(|p| p.name == page && p.route_span.is_some())
            .ok_or("Cannot verify the updated page.")?;
        if after.route.as_ref() != Some(&selected.route.path) || !same(&expected, &after.root, None)
        {
            return Err(format!(
                "Cannot verify that only the selected {kind} settings changed."
            ));
        }
        Ok(Proposal {
            files: Workspace::from([(path.into(), updated)]),
            pages,
            review,
        })
    };
    propose().map_err(|message| vec![message])
}

/// Visit a fixed public page after a confirmed form submission. The application
/// owns the transition. No handler or destination is opened by this planner.
pub fn set_success_destination(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    destination: Option<&str>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    const KEY: &str = "navigate_on_success";
    edit_options(files, path, page, node, actor, "form", |form, call| {
        let review = if let Some(route) = destination {
            if actor.is_some() || form.properties.contains_key("focus_on_success") {
                return Err("Choose a public form without focus_on_success.".into());
            }
            if !hug_source::literal_route(route)
                || !crate::site_routes(files, path)?
                    .iter()
                    .any(|p| p.route == route && p.name != page && !p.guarded)
            {
                return Err("Select another fixed public page in this application.".into());
            }
            form.properties.insert(
                KEY.into(),
                LayoutProperty {
                    value: route.into(),
                    span: form.span,
                },
            );
            format!("Open {route} after a successful submission on {page} in Flutter. Review destination reads. A failed visit never retries the write.")
        } else {
            form.properties.remove(KEY);
            format!("Stay on {page} after a successful submission.")
        };
        Ok((
            set_keyword(call, KEY, destination.map(quoted).as_deref())?,
            vec![review],
        ))
    })
}
