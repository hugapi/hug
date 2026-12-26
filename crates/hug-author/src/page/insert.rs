//! Insert one component while retaining the original Python statements.
use super::{
    entry, guarded, module, project, Component, Draft, LayoutNode, Proposal, Target, Workspace,
};
use crate::{
    change_route::select,
    connect::check_controls,
    remove::{check_lines, leading_comment, same},
    routes,
    target::Role,
};
use hug_source::ByteSpan;
use ruff_python_ast::Stmt;
use ruff_text_size::Ranged;

/// Insert at a zero-based gap in a literal row or column. A single root
/// becomes a column. Require the original provider on a protected page.
pub fn insert_component(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    component: &Component,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    insert(files, path, page, parent, index, component, actor, None).map_err(|e| vec![e])
}

// Each keyed group owns a namespace. Unkeyed rows and columns are transparent.
// The group's original span identifies the scope only within this snapshot.
pub(crate) fn child_scope(node: &LayoutNode, parent: Option<ByteSpan>) -> Option<ByteSpan> {
    if matches!(node.kind.as_str(), "row" | "column") && node.properties.contains_key("key") {
        Some(node.span)
    } else {
        parent
    }
}

pub(crate) fn destination<'a>(
    mut node: &'a LayoutNode,
    path: &[usize],
) -> Result<(&'a LayoutNode, Option<ByteSpan>), String> {
    let mut scope = child_scope(node, None);
    for &position in path {
        node = node
            .children
            .get(position)
            .ok_or("Choose an existing layout group.")?;
        scope = child_scope(node, scope);
    }
    Ok((node, scope))
}

#[allow(clippy::too_many_arguments)]
pub(super) fn insert(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    component: &Component,
    actor: Option<&Target>,
    library: Option<super::library::Binding>,
) -> Result<Proposal, String> {
    let selected = select(files, path, page)?;
    let source = selected.source;
    check_lines(source)?;
    let root = match actor {
        Some(provider) => guarded(selected.guarded, provider)?.root,
        None => selected.root,
    };
    let existing = check_controls(&root)?;
    let (container, destination_scope) = destination(&root, parent)?;
    let wrap = !matches!(container.kind.as_str(), "row" | "column");
    let count = if wrap { 1 } else { container.children.len() };
    if (wrap && !parent.is_empty()) || index > count || count == 0 {
        return Err("Choose a position in a nonempty row or column, or beside the root.".into());
    }
    let mut draft = Draft::new(
        files,
        page,
        actor,
        format!(
            "Insert a component in {page} on {} at position {}.",
            selected.route.path,
            index + 1
        ),
    )?;
    let mut stack = vec![(&root, None)];
    while let Some((node, scope)) = stack.pop() {
        draft.names.extend(node.binding.iter().cloned());
        let key = node.properties.get("key");
        if scope == destination_scope {
            if let Some(identity) = key.map(|k| &k.value).or(node.target.as_ref()) {
                draft.keys.insert(identity.clone());
            }
        }
        if let Some(name) = &node.target {
            // Key uniqueness is local, but Python names and handler roles
            // apply to the entire page. entry::prepare verifies the import.
            let role = match node.kind.as_str() {
                "form" => Role::Form(actor.is_some()),
                "table" => Role::Table(actor.is_some()),
                _ => return Err("Choose a literal form or table.".into()),
            };
            if (scope == destination_scope && key.is_none())
                || draft
                    .saved
                    .insert(name.clone(), role)
                    .is_some_and(|prior| prior != role)
            {
                draft.names.insert(name.clone());
            }
        }
        let child = child_scope(node, scope);
        stack.extend(node.children.iter().map(|node| (node, child)));
    }
    draft.library = library;
    let value = draft.layout(component, parent.len() + 2)?;
    for event in &draft.events {
        if !existing.contains(event.as_str()) && !draft.bindings.contains_key(event) {
            return Err("Choose a named form on this page for the success link.".into());
        }
    }
    let entry = module(path)?;
    draft.imports.remove(entry);
    crate::origin::check(files, entry, &draft.imports)?;
    // Only the prefix above the factory can grow. Keep final newline and
    // comments exactly as authored, including when no imports are needed.
    let mut updated = entry::prepare(source, None, std::mem::take(&mut draft.imports))?;
    updated = draft.apply_library(updated)?;
    let shift = updated.len() - source.len();
    if updated.get(shift + selected.span.start..) != source.get(selected.span.start..) {
        return Err("Keep the imports above the page declaration.".into());
    }
    let nl = if source.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let value = value.replace('\n', nl);
    let reference = |n: &LayoutNode| n.reference.unwrap_or(n.span);
    if wrap {
        let span = reference(container);
        if source[span.end..]
            .lines()
            .next()
            .is_some_and(|tail| tail.contains('#'))
        {
            return Err("Move the trailing comment before wrapping the root component.".into());
        }
        let old = &source[span.start..span.end];
        let (a, b) = if index == 0 {
            (value.as_str(), old)
        } else {
            (old, value.as_str())
        };
        updated.replace_range(
            shift + span.start..shift + span.end,
            &format!("hug.column({nl}        {a},{nl}        {b},{nl}    )"),
        );
    } else {
        let anchor = reference(&container.children[index.min(count - 1)]);
        let (position, addition) = placement(source, anchor, index == count, &value, nl)?;
        updated.insert_str(shift + position, &addition);
    }
    if !draft.bindings.is_empty() {
        let start = return_line(source, page)?;
        updated.insert_str(shift + start, &draft.definitions().replace('\n', nl));
    }
    let pages = project(files, path, &updated, page, actor)?;
    let revised = pages
        .iter()
        .find(|p| p.name == page && p.route_span.is_some())
        .ok_or("Cannot resolve the updated page.")?;
    check_controls(&revised.root)?;
    let (changed, _) = destination(&revised.root, parent)?;
    if changed.children.len() != count + 1 {
        return Err("Cannot verify the requested component placement.".into());
    }
    crate::links::review(files, path, &changed.children[index], &mut draft.review)?;
    let preserved = if wrap {
        changed.kind == "column" && same(&root, &changed.children[1 - index], None)
    } else {
        let inserted = reference(&changed.children[index]);
        same(&root, &revised.root, Some(inserted))
    };
    if !preserved {
        return Err("Cannot verify the surviving components and event links.".into());
    }
    let before = routes::inspect(path, source)?;
    let mut after = routes::inspect(path, &updated)?;
    for (old, new) in before.iter().zip(&mut after) {
        new.line = old.line;
    }
    if before != after {
        return Err("The insertion would change application registrations.".into());
    }
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review: draft.review,
    })
}

// Anchor at the reference inside the group, never the defining assignment.
// Keep a trailing annotation with the child it describes.
pub(crate) fn placement(
    source: &str,
    anchor: hug_source::ByteSpan,
    append: bool,
    value: &str,
    nl: &str,
) -> Result<(usize, String), String> {
    let line = source[..anchor.start].rfind('\n').map_or(0, |n| n + 1);
    let prefix = &source[line..anchor.start];
    let multiline = prefix.trim().is_empty();
    if !append && multiline && leading_comment(&source[..line]) {
        return Err("Choose a gap without a leading comment on the next component.".into());
    }
    if append {
        let tail = &source[anchor.end..];
        if let Some((end, _)) = tail.split_once('\n') {
            let remainder = end.trim_start();
            let comma = remainder.starts_with(',');
            let rest = remainder.trim_start_matches(',').trim_start();
            if rest.starts_with('#') || (multiline && rest.is_empty()) {
                if !multiline {
                    return Err(
                        "Put the commented component on its own line before inserting.".into(),
                    );
                }
                if comma {
                    return Ok((anchor.end + end.len() + 1, format!("{prefix}{value},{nl}")));
                }
                if rest.starts_with('#') {
                    return Err(
                        "Add a trailing comma before the comment on the last component.".into(),
                    );
                }
            }
        }
    }
    let separator = if multiline {
        format!(",{nl}{prefix}")
    } else {
        ", ".into()
    };
    Ok(if append {
        (anchor.end, format!("{separator}{value}"))
    } else {
        (anchor.start, format!("{value}{separator}"))
    })
}

pub(crate) fn return_line(source: &str, page: &str) -> Result<usize, String> {
    let message = "Place the page return on its own line with four spaces of indentation.";
    let parsed = ruff_python_parser::parse_module(source).map_err(|_| message)?;
    let stmt = parsed
        .syntax()
        .body
        .iter()
        .find_map(|s| match s {
            Stmt::FunctionDef(f) if f.name.as_str() == page => f.body.last(),
            _ => None,
        })
        .ok_or(message)?;
    let prefix = &source[..stmt.start().to_usize()];
    let indent = prefix.rsplit('\n').next().unwrap_or_default();
    if !matches!(stmt, Stmt::Return(_)) || indent != "    " {
        return Err(message.into());
    }
    let start = prefix.len() - indent.len();
    if leading_comment(&source[..start]) {
        return Err("Move the comment above the return before adding a named form.".into());
    }
    Ok(start)
}
