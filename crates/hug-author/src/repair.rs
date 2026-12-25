//! Repair only explicitly selected literal references. Never derive a rename
//! from parameter positions, matching types or the names themselves.
use crate::{
    change_route::{select, Selected},
    identifier,
    page::project,
    reconcile::analyze,
    ImpactKind, Proposal, Workspace,
};
use hug_source::LayoutNode;
use ruff_python_ast::Expr;
use ruff_text_size::Ranged;
use std::{
    collections::{BTreeMap, BTreeSet},
    ops::Range,
};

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
    repair_fields(
        before,
        after,
        &[FieldRepair {
            path: path.into(),
            page: page.into(),
            form: form.into(),
            old: old.into(),
            new: new.into(),
        }],
    )
}

/// One deliberate replacement on one named form, for both existing success options.
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FieldRepair {
    pub path: String,
    pub page: String,
    pub form: String,
    pub old: String,
    pub new: String,
}

/// Repair every selected use against a single pair of revisions. No proposal
/// is returned if another known stale binding of the same action is missing.
pub fn repair_fields(
    before: &Workspace,
    after: &Workspace,
    choices: &[FieldRepair],
) -> Result<Proposal, Vec<String>> {
    if choices.is_empty() || choices.len() > 256 {
        return Err(vec!["Choose 1–256 named field replacements.".into()]);
    }
    let mut selected = BTreeMap::new();
    let mut destinations = BTreeSet::new();
    for c in choices {
        let key = (
            c.path.as_str(),
            c.page.as_str(),
            c.form.as_str(),
            c.old.as_str(),
        );
        if selected.insert(key, c).is_some()
            || !destinations.insert((&c.path, &c.page, &c.form, &c.new))
        {
            return Err(vec![
                "Choose distinct old and new fields within each form.".into()
            ]);
        }
    }
    let mut uses = Vec::new();
    let report = analyze(before, after, Some(&mut uses));
    let mut actions = BTreeSet::new();
    let mut plans = BTreeMap::<&str, Vec<Plan>>::new();
    let mut originals = BTreeMap::new();
    let mut current = BTreeMap::new();
    for c in selected.values() {
        let initial = selected_page(&mut originals, before, &c.path, &c.page)?;
        let updated = selected_page(&mut current, after, &c.path, &c.page)?;
        let plan = prepare(initial, updated, &report, c).map_err(|e| vec![e])?;
        let usage = uses
            .iter()
            .find(|u| {
                u.path == c.path
                    && u.page == c.page
                    && u.form.as_ref() == Some(&c.form)
                    && u.old == c.old
                    && u.action.1 == plan.function
            })
            .ok_or_else(|| vec!["Cannot identify the source of this form action.".into()])?;
        actions.insert(&usage.action);
        plans.entry(&c.path).or_default().push(plan);
    }

    let mut missing = BTreeSet::new();
    let mut manual = BTreeSet::new();
    for impact in report
        .impacts
        .iter()
        .filter(|i| i.kind == ImpactKind::Review)
    {
        let path = &impact.path;
        let page = impact.page.as_deref().unwrap_or("(module)");
        manual.insert(format!(
            "Review unresolved uses in {path} {page} in Python."
        ));
    }
    for usage in &uses {
        let path = usage.path.as_str();
        let page = usage.page.as_str();
        let old = usage.old.as_str();
        let binding = usage.form.as_deref().unwrap_or("(unnamed form)");
        if !actions.contains(&usage.action) {
            manual.insert(format!(
                "Review the separate change to {}.{old} in {path} {page}.",
                usage.action.1
            ));
        } else if !selected.contains_key(&(path, page, binding, old)) {
            missing.insert(format!("Choose a replacement for {old} on {path} {page}.{binding} or repair this use in Python."));
        }
    }
    if !missing.is_empty() {
        return Err(missing.into_iter().collect());
    }

    apply(after, plans, manual)
}

// Each page can have many uses of an action. Parse it once per revision.
fn selected_page<'cache, 'text>(
    pages: &'cache mut BTreeMap<(String, String), Selected<'text>>,
    files: &'text Workspace,
    path: &str,
    page: &str,
) -> Result<&'cache Selected<'text>, Vec<String>> {
    use std::collections::btree_map::Entry;
    Ok(match pages.entry((path.into(), page.into())) {
        Entry::Occupied(entry) => entry.into_mut(),
        Entry::Vacant(entry) => {
            let mut selected = select(files, path, page).map_err(|e| vec![e])?;
            // Avoid retaining a copy of every sibling route for each page.
            selected.others = Vec::new();
            entry.insert(selected)
        }
    })
}

fn apply(
    after: &Workspace,
    plans: BTreeMap<&str, Vec<Plan>>,
    manual: BTreeSet<String>,
) -> Result<Proposal, Vec<String>> {
    let mut candidate = after.clone();
    for (path, group) in &plans {
        let text = candidate.get_mut(*path).unwrap();
        let mut edits: Vec<_> = group
            .iter()
            .flat_map(|plan| plan.edits.iter().map(|range| (range, &plan.choice.new)))
            .collect();
        edits.sort_by_key(|(range, _)| range.start);
        let mut previous = text.len();
        for (range, new) in edits.into_iter().rev() {
            if range.end > previous {
                return Err(vec!["Choose non-overlapping field replacements.".into()]);
            }
            previous = range.start;
            text.replace_range(range.clone(), new);
        }
    }
    let mut pages = Vec::new();
    let mut review = Vec::new();
    for (path, group) in &plans {
        let layouts = project(
            &candidate,
            path,
            &candidate[*path],
            &group[0].choice.page,
            None,
        )
        .map_err(|e| vec![e])?;
        for plan in group {
            review.push(verify(plan, &layouts).map_err(|e| vec![e])?);
        }
        pages.extend(layouts);
    }
    candidate.retain(|path, _| plans.contains_key(path.as_str()));
    review.extend(manual);
    review.push("Verify each replacement should receive the same behavior after success. Check unobserved uses independently.".into());
    Ok(Proposal {
        files: candidate,
        pages,
        review,
    })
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

struct Plan<'a> {
    choice: &'a FieldRepair,
    function: String,
    route: String,
    edits: Vec<Range<usize>>,
    options: Vec<&'static str>,
}

fn prepare<'a>(
    initial: &Selected<'_>,
    current: &Selected<'_>,
    changes: &crate::Report,
    choice: &'a FieldRepair,
) -> Result<Plan<'a>, String> {
    let FieldRepair {
        path,
        page,
        form,
        old,
        new,
    } = choice;
    use ImpactKind::*;
    if !identifier(form) || !identifier(old) || !identifier(new) || old == new {
        return Err("Select a named form and two distinct public input names.".into());
    }
    let node = named(&initial.root, form)?;
    let function = node
        .target
        .as_deref()
        .ok_or("Cannot identify the form action.")?;
    let relevant = changes.impacts.iter().filter(|i| {
        i.path == *path
            && i.page.as_deref() == Some(page)
            && i.function.as_deref() == Some(function)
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
    Ok(Plan {
        choice,
        function: function.into(),
        route: current.route.path.clone(),
        edits,
        options,
    })
}

fn verify(plan: &Plan<'_>, pages: &[hug_source::PageLayout]) -> Result<String, String> {
    let Plan {
        choice,
        function,
        route,
        options,
        ..
    } = plan;
    let FieldRepair {
        path,
        page,
        form,
        old,
        new,
    } = choice;
    let result = pages
        .iter()
        .find(|p| &p.name == page && p.route_span.is_some() && p.route.as_ref() == Some(route))
        .ok_or("Cannot verify the repaired page.")?;
    let repaired = named(&result.root, form)?;
    if repaired.target.as_ref() != Some(function)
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
    Ok(format!(
        "Change {} on {path} {page}.{form} from {old} to {new}.",
        options.join(" and ")
    ))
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
