//! A single, detached placement. Never clean up imports, handlers or storage.
use crate::{
    change_route::select,
    connect::check_controls,
    page::{guarded, project},
    Proposal, Target, Workspace,
};
use hug_source::{ByteSpan, LayoutNode};
use ruff_python_ast::{token::TokenKind, Expr, Stmt};
use ruff_text_size::Ranged;
use std::ops::Range;

const UNCERTAIN: &str =
    "Move attached comments or ambiguous punctuation away from the selected component first.";
const POSITION: &str = "Select one child of a row or column with at least two children.";

/// A child path starts at the root with zero-based indices. Callers must
/// compare the reviewed buffers before saving the returned entry file.
pub fn remove_component(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    remove(files, path, page, node, actor).map_err(|reason| vec![reason])
}

// Line-based insertion and deletion require a common line boundary.
pub(crate) fn check_lines(source: &str) -> Result<(), String> {
    if source.lines().any(|line| line.contains('\r')) {
        return Err("Use LF or CRLF line endings before editing a component.".into());
    }
    Ok(())
}

pub(crate) fn leading_comment(before: &str) -> bool {
    before
        .lines()
        .rev()
        .find(|line| !line.trim().is_empty())
        .is_some_and(|line| line.trim_start().starts_with('#'))
}

pub(crate) fn placement(node: &LayoutNode) -> ByteSpan {
    node.reference.unwrap_or(node.span)
}

fn lines(source: &str, range: &Range<usize>) -> Option<Range<usize>> {
    let start = source[..range.start].rfind('\n').map_or(0, |n| n + 1);
    let end = source[range.end..]
        .find('\n')
        .map_or(source.len(), |n| range.end + n + 1);
    (source[start..range.start].trim().is_empty() && source[range.end..end].trim().is_empty())
        .then_some(start..end)
}

// The selected child must begin at a genuine argument boundary. Parentheses
// around a single child are outside its AST span and must never be stranded.
pub(crate) fn argument(
    source: &str,
    parent: &LayoutNode,
    index: usize,
) -> Result<Range<usize>, String> {
    let span = placement(&parent.children[index]);
    let args = parent.arguments.ok_or(POSITION)?;
    let left = if index == 0 {
        args.start + 1
    } else {
        placement(&parent.children[index - 1]).end
    };
    let separator = if index == 0 { "" } else { "," };
    if source[left..span.start].trim() != separator {
        return Err(UNCERTAIN.into());
    }
    let right = args.end - 1;
    let tail = source[span.end..right].trim_start();
    let (end, rest) = if let Some(after) = tail.strip_prefix(',') {
        (right - after.len(), after)
    } else if tail.is_empty() && index > 0 {
        (span.end, tail)
    } else {
        return Err(UNCERTAIN.into());
    };
    if rest.trim_start().starts_with('#') {
        return Err(UNCERTAIN.into());
    }
    if let Some(range) = lines(source, &(span.start..end)) {
        return Ok(range);
    }
    // Keep the preceding separation for a following inline argument. For
    // the last child keep the group's original trailing comma, if any.
    if index > 0 && rest.trim().is_empty() {
        return Ok(left..span.end);
    }
    Ok(span.start..right - rest.trim_start_matches([' ', '\t']).len())
}

fn assignment(source: &str, body: &[Stmt], node: &LayoutNode) -> Result<Range<usize>, String> {
    let binding = node.binding.as_deref().ok_or(POSITION)?;
    let stmt = body
        .iter()
        .find(|stmt| {
            let Stmt::Assign(a) = stmt else { return false };
            matches!(a.targets.as_slice(), [Expr::Name(n)] if n.id.as_str() == binding)
                && a.value.start().to_usize() == node.span.start
                && a.value.end().to_usize() == node.span.end
        })
        .ok_or("Cannot verify the component assignment.")?;
    let range =
        lines(source, &(stmt.start().to_usize()..stmt.end().to_usize())).ok_or(UNCERTAIN)?;
    if leading_comment(&source[..range.start]) {
        return Err(UNCERTAIN.into());
    }
    Ok(range)
}

fn linked(root: &LayoutNode, removed: &LayoutNode) -> bool {
    if removed.row_edit.is_some() || removed.kind == "actor_text" {
        return true;
    }
    let links = ["refresh_on", "invalidate_on"];
    if links
        .iter()
        .any(|name| removed.properties.contains_key(*name))
    {
        return true;
    }
    let Some(binding) = &removed.binding else {
        return false;
    };
    let event = format!("{binding}.success");
    let mut stack = vec![root];
    while let Some(node) = stack.pop() {
        if links
            .iter()
            .filter_map(|name| node.properties.get(*name))
            .any(|p| p.value.split(", ").any(|e| e == event))
            || node
                .row_edit
                .as_ref()
                .is_some_and(|edit| &edit.form == binding)
        {
            return true;
        }
        stack.extend(&node.children);
    }
    false
}

// Source offsets naturally move. Compare the remaining layout decisions.
// An inserted component has a unique placement span in the revised tree.
// Ignore just that child when verifying a proposed insertion.
pub(crate) fn same(a: &LayoutNode, b: &LayoutNode, inserted: Option<ByteSpan>) -> bool {
    let mut children = b
        .children
        .iter()
        .filter(|child| Some(placement(child)) != inserted);
    a.kind == b.kind
        && a.binding == b.binding
        && a.target == b.target
        && a.fields == b.fields
        && a.row_edit == b.row_edit
        && a.properties
            .iter()
            .map(|(k, v)| (k, &v.value))
            .eq(b.properties.iter().map(|(k, v)| (k, &v.value)))
        && a.children.iter().all(|child| {
            children
                .next()
                .is_some_and(|next| same(child, next, inserted))
        })
        && children.next().is_none()
}

fn remove(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    actor: Option<&Target>,
) -> Result<Proposal, String> {
    let selected = select(files, path, page)?;
    let source = selected.source;
    check_lines(source)?;
    let mut root = match actor {
        Some(provider) => guarded(selected.guarded, provider)?.root,
        None => selected.root,
    };
    check_controls(&root)?;
    let (&index, parents) = node.split_last().ok_or(POSITION)?;
    let mut parent = &mut root;
    for &i in parents {
        parent = parent.children.get_mut(i).ok_or(POSITION)?;
    }
    if index >= parent.children.len() || parent.children.len() < 2 {
        return Err(POSITION.into());
    }
    let mut ranges = vec![argument(source, parent, index)?];
    let removed = parent.children.remove(index);
    if !matches!(
        removed.kind.as_str(),
        "form" | "table" | "heading" | "text" | "link" | "image"
    ) {
        return Err(
            "Select a single control, link, image or text element. Keep the group intact.".into(),
        );
    }
    if linked(&root, &removed) {
        return Err(
            "Disconnect the refresh or invalidation event before removing either endpoint.".into(),
        );
    }
    let parsed = ruff_python_parser::parse_module(source).map_err(|_| "Review page syntax.")?;
    if removed.binding.is_some() {
        let factory = parsed
            .syntax()
            .body
            .iter()
            .find_map(|stmt| match stmt {
                Stmt::FunctionDef(f) if f.name.as_str() == page => Some(f),
                _ => None,
            })
            .ok_or(POSITION)?;
        let definition = assignment(source, &factory.body, &removed)?;
        if definition.end > ranges[0].start {
            return Err(UNCERTAIN.into());
        }
        ranges.push(definition);
    }
    if parsed.tokens().iter().any(|token| {
        token.kind() == TokenKind::Comment
            && ranges.iter().any(|r| r.contains(&token.start().to_usize()))
    }) {
        return Err(UNCERTAIN.into());
    }
    let mut updated = source.to_owned();
    for range in ranges {
        updated.replace_range(range, "");
    }
    let pages = project(files, path, &updated, page, actor)?;
    let revised = pages
        .iter()
        .find(|p| p.name == page && p.route_span.is_some())
        .ok_or(POSITION)?;
    check_controls(&revised.root)?;
    if revised.route.as_ref() != Some(&selected.route.path) || !same(&root, &revised.root, None) {
        return Err("Cannot verify the surviving components and event links.".into());
    }
    let review = vec![
        format!(
            "Remove the {} at {page}{node:?}. Verify the remaining page and keyboard order.",
            removed.kind
        ),
        "Imports, handlers, routes and stored data remain. Removing a control does not revoke access.".into(),
    ];
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review,
    })
}
