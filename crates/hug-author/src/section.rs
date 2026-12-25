//! Edit one display helper call without inlining or changing its definition.
use crate::{
    change_route::{select, Selected},
    connect::check_controls,
    identifier,
    page::{guarded, insert},
    quoted,
    remove::{check_lines, placement, same},
    Proposal, Target, Workspace,
};
use hug_source::{section_catalog, PageLayout, Section};
use std::{collections::BTreeMap, path::Path};

const GAP: &str = "Choose a gap in a nonempty literal row or column.";
const HELPER: &str = "Choose a public display helper in this file.";
const ARGUMENTS: &str = "Supply one literal text value per declared section parameter.";
const ARGUMENT: &str = "Choose a named text argument on one existing section call.";
const VERIFY: &str = "Cannot confirm the requested section and the surviving page controls.";

/// Insert one same-file display call at a zero-based child gap.
pub fn insert_section(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    section: &str,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    insert_section_with_args(
        files,
        path,
        page,
        parent,
        index,
        section,
        &BTreeMap::new(),
        actor,
    )
}

/// Supply every keyword explicitly. Render in the declaration's order,
/// independent of the order of the caller's map.
#[allow(clippy::too_many_arguments)]
pub fn insert_section_with_args(
    files: &Workspace,
    path: &str,
    page: &str,
    parent: &[usize],
    index: usize,
    section: &str,
    arguments: &BTreeMap<String, String>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    propose(
        files,
        path,
        page,
        (parent, index),
        section,
        arguments,
        actor,
    )
    .map_err(|error| vec![error])
}

/// Replace one string literal at a zero-based child path within the page.
pub fn set_section_argument(
    files: &Workspace,
    path: &str,
    page: &str,
    child_path: &[usize],
    parameter: &str,
    value: &str,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    replace(files, path, page, child_path, parameter, value, actor).map_err(|error| vec![error])
}

fn selected_page<'a>(
    files: &'a Workspace,
    path: &str,
    page: &str,
    actor: Option<&Target>,
) -> Result<Selected<'a>, String> {
    let selected = select(files, path, page)?;
    if selected.route.provider_declared != Some(actor.is_some()) {
        return Err("Match the page's existing provider before editing a section call.".into());
    }
    check_lines(selected.source)?;
    Ok(selected)
}

fn literal(value: &str) -> Result<String, String> {
    if value.len() > 64 * 1024 || value.contains('\0') {
        return Err("Choose up to 64 KiB of display text without NUL characters.".into());
    }
    Ok(quoted(value))
}

fn check_heading(helper: &Section, name: &str, value: &str) -> Result<(), String> {
    if value.trim().is_empty() && helper.is_heading_parameter(name) {
        return Err(format!(
            "Supply nonblank text for {name}. The section uses it in a heading."
        ));
    }
    Ok(())
}

// Resolve the selected guard twice, including on the new source. Keep other
// guarded pages opaque. Only this opt-in projection recognizes display calls.
fn inspect(
    files: &Workspace,
    path: &str,
    source: &str,
    page: &str,
    section: &str,
    actor: Option<&Target>,
    edit: Option<(&str, &str)>,
) -> Result<(Vec<PageLayout>, usize, Section), String> {
    let catalog = section_catalog(Path::new(path), source, files)?;
    let helper = catalog
        .sections
        .into_iter()
        .find(|s| s.name == section)
        .ok_or(HELPER)?;
    // An invalid heading makes the whole call opaque. Use the definition
    // to identify the offending field before checking the revised layout.
    if let Some((name, value)) = edit {
        check_heading(&helper, name, value)?;
    }
    let mut pages = catalog.pages;
    let index = pages
        .iter()
        .position(|p| p.name == page && p.route_span.is_some())
        .ok_or(VERIFY)?;
    if let Some(actor) = actor {
        let verified = catalog
            .guarded
            .into_iter()
            .find(|p| {
                p.layout.name == page && p.actor.path == actor.path && p.actor.name == actor.name
            })
            .ok_or("Choose the original page provider.")?;
        pages[index] = verified.layout;
    }
    check_controls(&pages[index].root)?;
    Ok((pages, index, helper))
}

fn propose(
    files: &Workspace,
    path: &str,
    page: &str,
    (parent, index): (&[usize], usize),
    section: &str,
    arguments: &BTreeMap<String, String>,
    actor: Option<&Target>,
) -> Result<Proposal, String> {
    if !identifier(section) {
        return Err(HELPER.into());
    }
    let selected = selected_page(files, path, page, actor)?;
    let source = selected.source;
    let (before, original, helper) = inspect(files, path, source, page, section, actor, None)?;
    let root = &before[original].root;
    let (group, _) = insert::destination(root, parent)?;
    let count = group.children.len();
    if !matches!(group.kind.as_str(), "row" | "column") || count == 0 || index > count {
        return Err(GAP.into());
    }
    let anchor = placement(&group.children[index.min(count - 1)]);
    if arguments.len() != helper.parameters.len() {
        return Err(ARGUMENTS.into());
    }
    let mut fields = Vec::new();
    for name in &helper.parameters {
        if !identifier(name) {
            return Err(ARGUMENTS.into());
        }
        let value = arguments.get(name).ok_or(ARGUMENTS)?;
        let encoded = literal(value)?;
        check_heading(&helper, name, value)?;
        fields.push(format!("{name}={encoded}"));
    }
    let call = format!("{section}({})", fields.join(", "));
    let nl = if source.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let (at, addition) = insert::placement(source, anchor, index == count, &call, nl)?;
    let args = group.arguments.ok_or(GAP)?;
    if at <= args.start || at >= args.end || !source.is_char_boundary(at) {
        return Err(GAP.into());
    }
    let mut updated = source.to_owned();
    updated.insert_str(at, &addition);
    let (pages, revised, after) = inspect(files, path, &updated, page, section, actor, None)?;
    let layout = &pages[revised];
    let (changed, _) = insert::destination(&layout.root, parent)?;
    let inserted = changed.children.get(index).ok_or(VERIFY)?;
    let mut location = parent.to_vec();
    location.push(index);
    if layout.route.as_ref() != Some(&selected.route.path)
        || changed.children.len() != count + 1
        || inserted.kind != "section"
        || inserted.span.start < at
        || inserted.span.end > at + addition.len()
        || updated.get(inserted.span.start..inserted.span.end) != Some(call.as_str())
        || after.uses.len() != helper.uses.len() + 1
        || !after.uses.iter().any(|u| {
            u.page == page
                && u.path == location
                && u.call == inserted.span
                && u.arguments.len() == arguments.len()
                && u.arguments
                    .iter()
                    .all(|(key, property)| arguments.get(key) == Some(&property.value))
        })
        || !same(root, &layout.root, Some(inserted.span))
    {
        return Err(VERIFY.into());
    }
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review: vec![
            format!("Display {section} at {page}{location:?}. Review the shared helper at {path} line {}.", after.line),
            "The page calls the helper on each render. Check that everyone admitted to this page may see its contents. The helper gets no account or submitted data.".into(),
        ],
    })
}

fn replace(
    files: &Workspace,
    path: &str,
    page: &str,
    child_path: &[usize],
    parameter: &str,
    value: &str,
    actor: Option<&Target>,
) -> Result<Proposal, String> {
    if !identifier(parameter) {
        return Err(ARGUMENT.into());
    }
    let literal = literal(value)?;
    let selected = selected_page(files, path, page, actor)?;
    let mut expected = match actor {
        Some(actor) => guarded(selected.guarded, actor)?.root,
        None => selected.root,
    };
    check_controls(&expected)?;
    let node = child_path
        .iter()
        .try_fold(&mut expected, |parent, &i| parent.children.get_mut(i))
        .ok_or(ARGUMENT)?;
    if node.kind != "section" {
        return Err(ARGUMENT.into());
    }
    let section = node
        .properties
        .get("section")
        .map(|p| p.value.clone())
        .filter(|name| identifier(name))
        .ok_or(HELPER)?;
    let argument = node
        .properties
        .get_mut(&format!("arg.{parameter}"))
        .ok_or(ARGUMENT)?;
    if argument.value == value {
        return Err("Choose different display text.".into());
    }
    let span = argument.span;
    let mut updated = selected.source.to_owned();
    updated.replace_range(span.start..span.end, &literal);
    argument.value = value.into();
    let (pages, index, helper) = inspect(
        files,
        path,
        &updated,
        page,
        &section,
        actor,
        Some((parameter, value)),
    )?;
    let revised = &pages[index];
    let (call, _) = insert::destination(&revised.root, child_path)?;
    let edited = helper
        .uses
        .iter()
        .find(|u| u.page == page && u.path == child_path && u.call == call.span)
        .and_then(|u| u.arguments.get(parameter))
        .ok_or(VERIFY)?;
    if revised.route.as_ref() != Some(&selected.route.path)
        || edited.span.start != span.start
        || edited.span.end != span.start + literal.len()
        || edited.value != value
        || !same(&expected, &revised.root, None)
    {
        return Err(VERIFY.into());
    }
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review: vec![format!("Change {parameter} only on the {section} call at {page}{child_path:?}. Check that everyone admitted to this page may see it.")],
    })
}
