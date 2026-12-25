//! A single proposal for adding another placement of saved controls.
//! Pin only existing implicit identities. Never renumber a saved key.
use crate::{
    change_route::select,
    connect::{append_keyword, check_controls},
    insert_component,
    page::{
        guarded,
        insert::{child_scope, destination},
        project,
    },
    quoted,
    remove::{check_lines, same},
    Component, Proposal, Target, Workspace,
};
use hug_source::LayoutProperty;
use std::collections::BTreeSet;

/// Like insert_component, with explicit permission to spell out the current
/// default keys of forms and tables reused in the destination namespace.
pub fn insert_repeated_component(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    component: &Component,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    let pins = pin(files, path, page, parent, component, actor).map_err(|e| vec![e])?;
    let Some((text, mut review)) = pins else {
        return insert_component(files, path, page, parent, index, component, actor);
    };
    let mut staged = files.clone();
    staged.insert(path.into(), text);
    let mut edit = insert_component(&staged, path, page, parent, index, component, actor)?;
    review.append(&mut edit.review);
    edit.review = review;
    Ok(edit)
}

fn pin(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    component: &Component,
    actor: Option<&Target>,
) -> Result<Option<(String, Vec<String>)>, String> {
    let mut wanted = BTreeSet::new();
    let mut pending = vec![component];
    let mut remaining = 512;
    while let Some(child) = pending.pop() {
        remaining -= 1;
        match child {
            Component::Row { children } | Component::Column { children } => {
                if children.len() > remaining - pending.len() {
                    return Err("Choose a smaller group.".into());
                }
                pending.extend(children);
            }
            Component::Form { target, .. } => {
                wanted.insert(("form", target.name.as_str()));
            }
            Component::Table { target, .. } => {
                wanted.insert(("table", target.name.as_str()));
            }
            _ => {}
        }
    }
    pin_targets(files, path, page, parent, &wanted, actor)
}

pub(crate) fn pin_targets(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    wanted: &BTreeSet<(&str, &str)>,
    actor: Option<&Target>,
) -> Result<Option<(String, Vec<String>)>, String> {
    let selected = select(files, path, page)?;
    let source = selected.source;
    check_lines(source)?;
    let mut expected = match actor {
        Some(provider) => guarded(selected.guarded, provider)?.root,
        None => selected.root,
    };
    check_controls(&expected)?;
    let mut review = vec![];
    let mut edits = vec![];
    let (_, destination_scope) = destination(&expected, parent)?;
    let mut nodes = vec![(&mut expected, None)];
    while let Some((node, scope)) = nodes.pop() {
        let child = child_scope(node, scope);
        nodes.extend(node.children.iter_mut().map(|node| (node, child)));
        if scope != destination_scope {
            continue;
        }
        let Some(name) = node.target.as_deref() else {
            continue;
        };
        if node.properties.contains_key("key") || !wanted.contains(&(node.kind.as_str(), name)) {
            continue;
        }
        let span = node.span;
        let call = &source[span.start..span.end];
        let parsed = ruff_python_parser::parse_expression(call)
            .map_err(|_| "Cannot verify the original control.")?;
        let replacement = append_keyword(call, parsed.tokens(), &format!("key={}", quoted(name)))?;
        edits.push((span, replacement));
        node.properties.insert(
            "key".into(),
            LayoutProperty {
                span,
                value: name.into(),
            },
        );
        review.push(format!(
            "Keep the existing {} identity {name} by writing its default key explicitly.",
            node.kind
        ));
    }
    if edits.is_empty() {
        return Ok(None);
    }
    edits.sort_by_key(|(span, _)| span.start);
    let mut updated = String::new();
    let mut at = 0;
    for (span, replacement) in edits {
        updated.push_str(
            source
                .get(at..span.start)
                .ok_or("Cannot isolate overlapping controls.")?,
        );
        updated.push_str(&replacement);
        at = span.end;
    }
    updated.push_str(&source[at..]);
    let verified = project(files, path, &updated, page, actor)?;
    if !verified
        .iter()
        .any(|p| p.name == page && p.route_span.is_some() && same(&expected, &p.root, None))
    {
        return Err("Cannot confirm the original control identities.".into());
    }
    Ok(Some((updated, review)))
}
