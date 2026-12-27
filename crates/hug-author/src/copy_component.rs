//! Copy existing literal syntax. Bindings are local to a page, while a keyed
//! layout gives all its descendants an independent placement namespace.
use crate::{
    change_route::select,
    connect::{check_controls, set_keyword},
    move_component::{container, layer},
    page::{guarded, insert, project},
    quoted,
    remove::{check_lines, placement, same},
    repeat::pin_targets,
    Proposal, Target, Workspace,
};
use hug_source::{LayoutNode, LayoutProperty};
use ruff_python_ast::Stmt;
use std::collections::{BTreeMap, BTreeSet};

/// Both paths and the insertion gap refer to the original workspace.
pub fn copy_component(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    parent: &[usize],
    index: usize,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    copy(files, path, page, node, parent, index, actor).map_err(|error| vec![error])
}

fn fresh(base: &str, used: &mut BTreeSet<String>) -> String {
    for i in 1.. {
        let name = if i == 1 {
            format!("{base}_copy")
        } else {
            format!("{base}_copy_{i}")
        };
        if used.insert(name.clone()) {
            return name;
        }
    }
    unreachable!()
}

fn walk(root: &LayoutNode) -> Vec<&LayoutNode> {
    let mut nodes = vec![root];
    let mut i = 0;
    while i < nodes.len() {
        nodes.extend(&nodes[i].children);
        i += 1;
    }
    nodes
}

// Rewrite references inside the cloned expression, never by string matching.
// Named controls live in the prefix before the return. Recreate them in
// definition order even when the visible table precedes its writer.
fn duplicate(
    source: &str,
    root: &mut LayoutNode,
    names: &BTreeMap<String, String>,
    key: Option<&str>,
    nl: &str,
) -> Result<(String, String), String> {
    let span = placement(root);
    let mut expression = source[span.start..span.end].to_owned();
    let mut replacements = Vec::new();
    let mut definitions = Vec::new();
    let mut stack = vec![root];
    while let Some(item) = stack.pop() {
        if !matches!(item.kind.as_str(), "form" | "table") {
            stack.extend(&mut item.children);
            continue;
        }
        if item.properties.contains_key("notify_peers") {
            return Err("Review the audience before copying shared notices in Python.".into());
        }
        let outer = placement(item) == span;
        let mut call = source[item.span.start..item.span.end].to_owned();
        let mut changed = false;
        for event in ["refresh_on", "invalidate_on"] {
            if let Some(edge) = item.properties.get_mut(event) {
                let binding = edge
                    .value
                    .strip_suffix(".success")
                    .and_then(|name| names.get(name))
                    .ok_or("Copy the linked form with its table or disconnect the table first.")?;
                edge.value = format!("{binding}.success");
                call = set_keyword(&call, event, Some(&edge.value))?;
                changed = true;
            }
        }
        if let (true, Some(key)) = (outer, key) {
            call = set_keyword(&call, "key", Some(&quoted(key)))?;
            item.properties.insert(
                "key".into(),
                LayoutProperty {
                    value: key.into(),
                    span: item.span,
                },
            );
            changed = true;
        }
        if let Some(old) = &mut item.binding {
            let name = names.get(old).ok_or("Missing control binding.")?;
            definitions.push((item.span.start, format!("    {name} = {call}{nl}")));
            old.clone_from(name);
            replacements.push((placement(item), name.clone()));
        } else if changed {
            replacements.push((item.span, call));
        }
    }
    // Work backwards so every span still points to the original bytes.
    replacements.sort_by_key(|(at, _)| at.start);
    for (at, value) in replacements.into_iter().rev() {
        if at.start < span.start || at.end > span.end {
            return Err("Cannot locate a copied reference.".into());
        }
        expression.replace_range(at.start - span.start..at.end - span.start, &value);
    }
    definitions.sort_by_key(|(at, _)| *at);
    Ok((
        expression,
        definitions.into_iter().map(|(_, line)| line).collect(),
    ))
}

fn copy(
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
    let access = selected
        .guarded
        .as_ref()
        .map(|layout| crate::manage::copied_controls(layout, node));
    let root = match actor {
        Some(provider) => guarded(selected.guarded, provider)?.root,
        None => selected.root,
    };
    check_controls(&root)?;
    let (dest, _) = insert::destination(&root, parent)?;
    let count = dest.children.len();
    if count == 0 || index > count {
        return Err("Choose a gap in a nonempty row or column.".into());
    }
    let (original, _) = insert::destination(&root, node)?;
    if walk(original)
        .iter()
        .any(|n| n.row_edit.is_some() || n.kind == "actor_text")
    {
        return Err(
            "Keep actor text and connected correction tables at their original placements.".into(),
        );
    }
    if let Some(target) = original.target.as_deref() {
        // Only an implicit placement in the destination namespace needs
        // pinning. It may be a sibling of the source, or the source itself.
        let wanted = BTreeSet::from([(original.kind.as_str(), target)]);
        if let Some((pinned, review)) = pin_targets(files, path, page, parent, &wanted, actor)? {
            let mut staged = files.clone();
            staged.insert(path.into(), pinned);
            let mut proposal = copy(&staged, path, page, node, parent, index, actor)?;
            proposal.review.splice(0..0, review);
            return Ok(proposal);
        }
    }
    let all = walk(&root);
    let mut keys = all
        .iter()
        .filter_map(|n| {
            n.properties
                .get("key")
                .map(|p| &p.value)
                .or(n.target.as_ref())
        })
        .cloned()
        .collect();
    let mut used: BTreeSet<String> = all
        .iter()
        .flat_map(|n| n.binding.iter().chain(n.target.iter()))
        .cloned()
        .collect();
    // A local can also mask an unrelated helper defined in this module.
    let module = ruff_python_parser::parse_module(source)
        .map_err(|_| "Check the page source before copying.")?;
    used.extend(module.syntax().body.iter().filter_map(|stmt| match stmt {
        Stmt::FunctionDef(function) => Some(function.name.to_string()),
        _ => None,
    }));
    let mut names = BTreeMap::new();
    let mut review = vec![format!(
        "Copy layer {} to position {} in {} on {page}.",
        layer(node),
        index + 1,
        container(&dest.kind, parent)
    )];
    crate::links::review(files, path, original, &mut review)?;
    if let Some(provider) = actor {
        review.push(format!(
            "Keep {} as the actor provider for this page ({}).",
            provider.name, provider.path
        ));
        review.extend(access.unwrap_or_default());
    }
    let contents = walk(original);
    if contents.iter().any(|n| n.kind == "table") {
        review.push("Each copied table makes an additional read when the page loads. Check access for those reads.".into());
    }
    for item in &contents {
        if let Some(name) = &item.binding {
            let new = fresh(name, &mut used);
            review.push(format!("Bind the copied {} as {new}.", item.kind));
            names.insert(name.clone(), new);
        }
        if let Some(interval) = item.properties.get("refresh_every") {
            review.push(format!(
                "The copied table also polls every {} seconds.",
                interval.value
            ));
        }
    }
    if contents.iter().any(|n| n.kind == "form") {
        review.push("Tables outside the copy stay linked to their original forms.".into());
    }
    let group = matches!(original.kind.as_str(), "row" | "column");
    let key = original
        .properties
        .get("key")
        .map(|p| p.value.as_str())
        .or(original.target.as_deref())
        .or_else(|| {
            (group
                && contents
                    .iter()
                    .any(|n| n.target.is_some() || n.properties.contains_key("key")))
            .then_some(original.kind.as_str())
        })
        .map(|base| fresh(base, &mut keys));
    if let Some(name) = &key {
        review.push(format!(
            "Use a separate placement key {name}. Internal success links follow the copied forms."
        ));
    }
    let nl = if source.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let mut expected = original.clone();
    let (mut value, defs) = duplicate(
        source,
        &mut expected,
        &names,
        if group { None } else { key.as_deref() },
        nl,
    )?;
    if let (true, Some(key)) = (group, key) {
        value = set_keyword(&value, "key", Some(&quoted(&key)))?;
        expected.properties.insert(
            "key".into(),
            LayoutProperty {
                value: key,
                span: original.span,
            },
        );
    }
    let anchor = placement(&dest.children[index.min(count - 1)]);
    let indent = |at: usize| source[..at].rsplit('\n').next().unwrap_or_default();
    let value = crate::move_component::indent_expression(
        &value,
        indent(placement(original).start),
        indent(anchor.start),
    );
    let (at, addition) = insert::placement(source, anchor, index == count, &value, nl)?;
    let mut updated = source.to_owned();
    updated.insert_str(at, &addition);
    if !defs.is_empty() {
        updated.insert_str(insert::return_line(source, page)?, &defs);
    }
    let pages = project(files, path, &updated, page, actor)?;
    let after = pages
        .iter()
        .find(|p| p.name == page && p.route.as_ref() == Some(&selected.route.path))
        .ok_or("Cannot verify the copied page.")?;
    check_controls(&after.root)?;
    let (changed, _) = insert::destination(&after.root, parent)?;
    let added = changed
        .children
        .get(index)
        .ok_or("Cannot locate the new placement.")?;
    if !same(&root, &after.root, Some(placement(added))) || !same(&expected, added, None) {
        return Err("Cannot verify the copied controls and surviving links.".into());
    }
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review,
    })
}
