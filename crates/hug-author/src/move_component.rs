//! Move one existing expression within the same reviewed page and key scope.
use crate::{
    change_route::select,
    connect::check_controls,
    page::{guarded, insert, project},
    remove::{argument, check_lines, placement, same},
    Proposal, Target, Workspace,
};
use hug_source::{ByteSpan, LayoutNode};

const GROUP: &str = "Choose a gap in an existing nonempty row or column.";
const POSITION: &str = "Select an existing child of a row or column.";

/// Both paths and the destination gap refer to the input layout. Named
/// controls move by reference, leaving their definitions in evaluation order.
pub fn move_component(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    parent: &[usize],
    index: usize,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, node, parent, index, actor).map_err(|e| vec![e])
}

pub(crate) fn layer(path: &[usize]) -> String {
    std::iter::once(0)
        .chain(path.iter().copied())
        .map(|n| n.to_string())
        .collect::<Vec<_>>()
        .join(".")
}

pub(crate) fn container(kind: &str, path: &[usize]) -> String {
    if path.is_empty() {
        format!("the outer {kind}")
    } else {
        format!("the {kind} at layer {}", layer(path))
    }
}

fn group<'a>(
    mut root: &'a LayoutNode,
    path: &[usize],
) -> Result<(&'a LayoutNode, Vec<&'a str>), String> {
    let mut scope = Vec::new();
    for &index in path {
        root = root.children.get(index).ok_or(GROUP)?;
        if let Some(key) = root.properties.get("key") {
            scope.push(key.value.as_str());
        }
    }
    if root.children.is_empty() {
        return Err(GROUP.into());
    }
    Ok((root, scope))
}

// Look up the original group by its exact span. Removing an earlier
// sibling can invalidate the destination's old child indices.
fn find(root: &mut LayoutNode, span: ByteSpan) -> Result<&mut LayoutNode, String> {
    let mut stack = vec![root];
    while let Some(node) = stack.pop() {
        if node.span == span {
            return Ok(node);
        }
        stack.extend(&mut node.children);
    }
    Err(GROUP.into())
}

// Keep the inner indentation of multiline controls moved between generated
// groups. Do not rewrite lines inside a multiline string or escaped newline.
pub(crate) fn reindent(source: &str, span: ByteSpan, after: &str) -> String {
    let raw = &source[span.start..span.end];
    let before = source[..span.start].rsplit('\n').next().unwrap_or_default();
    indent_expression(raw, before, after)
}

pub(crate) fn indent_expression(raw: &str, before: &str, after: &str) -> String {
    if before == after
        || !before.trim().is_empty()
        || !after.trim().is_empty()
        || !raw.contains('\n')
        || ["\"\"\"", "'''", "\\\n", "\\\r"]
            .iter()
            .any(|pattern| raw.contains(pattern))
    {
        return raw.into();
    }
    raw.replace(&format!("\n{before}"), &format!("\n{after}"))
}

fn propose(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    parent: &[usize],
    index: usize,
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
    let (&old, from) = node.split_last().ok_or(POSITION)?;
    if parent.starts_with(node) {
        return Err("A group cannot contain itself.".into());
    }
    let (origin, old_scope) = group(&root, from)?;
    let (destination, new_scope) = group(&root, parent)?;
    if old_scope != new_scope {
        return Err("Moving across a keyed group would change component identity.".into());
    }
    let count = destination.children.len();
    if index > count {
        return Err(GROUP.into());
    }
    let child = origin.children.get(old).ok_or(POSITION)?;
    if origin.children.len() == 1 {
        return Err("Keep a child in the source group.".into());
    }
    if from == parent && (index == old || index == old + 1) {
        return Err("Choose a gap that changes the order.".into());
    }
    let cut = argument(source, origin, old)?;
    let anchor = placement(&destination.children[index.min(count - 1)]);
    let indent = source[..anchor.start]
        .rsplit('\n')
        .next()
        .unwrap_or_default();
    let value = reindent(source, placement(child), indent);
    let newline = if source.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let (at, addition) = insert::placement(source, anchor, index == count, &value, newline)?;
    let mut updated = source.to_owned();
    if at <= cut.start {
        updated.replace_range(cut, "");
        updated.insert_str(at, &addition);
    } else if at >= cut.end {
        updated.insert_str(at, &addition);
        updated.replace_range(cut, "");
    } else {
        return Err("Choose a destination outside the selected expression.".into());
    }
    if updated == source {
        return Err("The selected move leaves the source unchanged.".into());
    }

    let place = container(&destination.kind, parent);
    let (src, dst) = (origin.span, destination.span);
    let moving = find(&mut root, src)?.children.remove(old);
    let gap = index - usize::from(src == dst && old < index);
    let mut review = vec![
        format!("Move layer {} to position {} in {place} on {page}.", layer(node), gap + 1),
        "Check reading order, keyboard navigation and the order of table reads. Bindings and success links are unchanged.".into(),
    ];
    crate::links::review(files, path, &moving, &mut review)?;
    find(&mut root, dst)?.children.insert(gap, moving);
    let pages = project(files, path, &updated, page, actor)?;
    let revised = pages
        .iter()
        .find(|p| p.name == page && p.route_span.is_some())
        .ok_or(POSITION)?;
    check_controls(&revised.root)?;
    if revised.route.as_ref() != Some(&selected.route.path) || !same(&root, &revised.root, None) {
        return Err("Cannot verify the requested move and the surviving links.".into());
    }
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review,
    })
}
