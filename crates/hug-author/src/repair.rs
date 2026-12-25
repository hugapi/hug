//! Repair only explicitly selected literal references. Never derive a rename
//! from parameter positions, matching types or the names themselves.
use crate::{
    change_route::select, identifier, page::project, reconcile, ImpactKind, Proposal, Workspace,
};
use hug_source::LayoutNode;
use ruff_python_ast::Expr;
use ruff_text_size::Ranged;
use std::ops::Range;

/// The caller supplies both revisions, a local form binding and both names.
pub fn repair_field(
    before: &Workspace,
    after: &Workspace,
    path: &str,
    page: &str,
    form: &str,
    old: &str,
    new: &str,
) -> Result<Proposal, Vec<String>> {
    repair(before, after, path, page, form, old, new).map_err(|error| vec![error])
}

fn named<'a>(root: &'a LayoutNode, form: &str) -> Result<&'a LayoutNode, String> {
    let mut found = None;
    let mut stack = vec![root];
    while let Some(node) = stack.pop() {
        if node.kind == "opaque" {
            return Err("Resolve opaque components in Python before editing this page.".into());
        }
        if node.kind == "form" && node.binding.as_deref() == Some(form) {
            if found.is_some() {
                return Err("Choose an unambiguous local form binding.".into());
            }
            found = Some(node);
        }
        stack.extend(&node.children);
    }
    found.ok_or_else(|| "Choose an existing named form in the original layout.".into())
}

fn repair(
    before: &Workspace,
    after: &Workspace,
    path: &str,
    page: &str,
    form: &str,
    old: &str,
    new: &str,
) -> Result<Proposal, String> {
    use ImpactKind::*;
    if !identifier(form) || !identifier(old) || !identifier(new) || old == new {
        return Err("Select a named form and two distinct public input names.".into());
    }
    let initial = select(before, path, page)?;
    let current = select(after, path, page)?;
    let node = named(&initial.root, form)?;
    let function = node
        .target
        .as_deref()
        .ok_or("Cannot identify the form action.")?;
    let changes = reconcile(before, after);
    let relevant = changes.impacts.iter().filter(|i| {
        i.path == path && i.page.as_deref() == Some(page) && i.function.as_deref() == Some(function)
    });
    let stale = |kind| {
        relevant
            .clone()
            .any(|i| i.input.as_deref() == Some(old) && i.kind == kind)
    };
    if !stale(Removed)
        || !relevant
            .clone()
            .any(|i| i.input.as_deref() == Some(new) && matches!(i.kind, Added { .. }))
        || relevant.clone().any(|i| i.kind == Review)
    {
        return Err("Confirm the original page is unchanged and select a removed input and a newly added input on the same action.".into());
    }

    // Reconciliation requires a byte-identical page declaration. Locate its
    // form relative to the route, since changes above it can shift offsets.
    let original = &initial.source[node.span.start..node.span.end];
    let start = current.span.start + (node.span.start - initial.span.start);
    if current.route.path != initial.route.path
        || current.source.get(start..start + original.len()) != Some(original)
    {
        return Err("The selected form changed. Review the current source.".into());
    }
    let mut edits = Vec::new();
    let mut options = Vec::new();
    for (option, kind) in [
        ("clear_on_success", StaleClear),
        ("focus_on_success", StaleFocus),
    ] {
        let Some(property) = node.properties.get(option) else {
            continue;
        };
        if !property.value.split(", ").any(|field| field == old) {
            continue;
        }
        if !stale(kind) {
            return Err("Cannot confirm this stale property.".into());
        }
        let value = &initial.source[property.span.start..property.span.end];
        let offset = start + (property.span.start - node.span.start);
        let range = literal(value, old)?;
        edits.push(offset + range.start..offset + range.end);
        options.push(option);
    }
    if edits.is_empty() {
        return Err("The selected form does not use that input for clear or focus.".into());
    }
    edits.sort_by_key(|range| range.start);
    let mut updated = current.source.to_owned();
    for range in edits.into_iter().rev() {
        updated.replace_range(range, new);
    }

    let pages = project(after, path, &updated, page, None)?;
    let result = pages
        .iter()
        .find(|p| {
            p.name == page
                && p.route_span.is_some()
                && p.route.as_ref() == Some(&current.route.path)
        })
        .ok_or("Cannot verify the repaired page.")?;
    let repaired = named(&result.root, form)?;
    if repaired.target != node.target
        || repaired.fields.iter().any(|name| name == old)
        || repaired.fields.iter().filter(|name| *name == new).count() != 1
        || options.iter().any(|key| {
            !repaired
                .properties
                .get(*key)
                .is_some_and(|p| p.value.split(", ").any(|name| name == new))
        })
    {
        return Err("The repaired form still has an unresolved field.".into());
    }
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review: vec![
            format!("Change {} on {page}.{form} from {old} to {new}.", options.join(" and ")),
            "Verify the new input should receive the same behavior after success. Check other uses independently.".into(),
        ],
    })
}

// Return only the contents of one ordinary quoted identifier. The syntax
// tree keeps comments, identical labels and unrelated arguments out of scope.
fn literal(value: &str, old: &str) -> Result<Range<usize>, String> {
    const ERROR: &str = "Use an unescaped, individually quoted field name.";
    let parsed = ruff_python_parser::parse_expression(value).map_err(|_| ERROR)?;
    let entries = match &*parsed.syntax().body {
        Expr::List(list) => list.elts.as_slice(),
        Expr::Tuple(tuple) => tuple.elts.as_slice(),
        single => std::slice::from_ref(single),
    };
    let entry = entries
        .iter()
        .find(|e| matches!(e,Expr::StringLiteral(s) if s.value.to_str()==old))
        .ok_or(ERROR)?;
    let text = &value[entry.range()];
    if !text.starts_with(['\'', '"']) || text.get(1..text.len() - 1) != Some(old) {
        return Err(ERROR.into());
    }
    Ok(entry.start().to_usize() + 1..entry.end().to_usize() - 1)
}
