//! Add a reference to a reviewed display helper. Never inline or change its body.
use crate::{
    change_route::select,
    connect::check_controls,
    identifier,
    page::insert,
    remove::{check_lines, placement, same},
    Proposal, Target, Workspace,
};
use hug_source::{section_catalog, PageLayout, Section};
use std::path::Path;

const GAP: &str = "Choose a gap in a nonempty literal row or column.";
const HELPER: &str = "Choose a public display helper with no inputs in this file.";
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
    propose(files, path, page, parent, index, section, actor).map_err(|error| vec![error])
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
) -> Result<(Vec<PageLayout>, usize, Section), String> {
    let catalog = section_catalog(Path::new(path), source, files)?;
    let helper = catalog
        .sections
        .into_iter()
        .find(|s| s.name == section)
        .ok_or(HELPER)?;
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
    parent: &[usize],
    index: usize,
    section: &str,
    actor: Option<&Target>,
) -> Result<Proposal, String> {
    if !identifier(section) {
        return Err(HELPER.into());
    }
    let selected = select(files, path, page)?;
    if selected.route.provider_declared != Some(actor.is_some()) {
        return Err("Match the page's existing provider before inserting a section.".into());
    }
    let source = selected.source;
    check_lines(source)?;
    let (before, original, helper) = inspect(files, path, source, page, section, actor)?;
    let root = &before[original].root;
    let (group, _) = insert::destination(root, parent)?;
    let count = group.children.len();
    if !matches!(group.kind.as_str(), "row" | "column") || count == 0 || index > count {
        return Err(GAP.into());
    }
    let anchor = placement(&group.children[index.min(count - 1)]);
    let call = format!("{section}()");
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
    let (pages, revised, after) = inspect(files, path, &updated, page, section, actor)?;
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
        || !after
            .uses
            .iter()
            .any(|u| u.page == page && u.path == location && u.call == inserted.span)
        || !same(root, &layout.root, Some(inserted.span))
    {
        return Err(VERIFY.into());
    }
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages,
        review: vec![
            format!("Display {call} at {page}{location:?}. Review the shared helper at {path} line {}.", after.line),
            "The page calls the helper on each render. Check that everyone admitted to this page may see its contents. The helper gets no account or submitted data.".into(),
        ],
    })
}
