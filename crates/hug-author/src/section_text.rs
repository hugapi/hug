//! One display literal, with an explicit audience for every verified use.
use crate::{
    identifier, manage::references, quoted, remove::same, site_routes, Proposal, Workspace,
};
use hug_source::{section_catalog, PageLayout, Section};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

const USE: &str =
    "Resolve every call to the helper in a supported page before changing shared text.";
const TEXT: &str = "Select a literal heading or text element in the section.";
const VERIFY: &str = "Cannot verify that only the selected section text changed.";

/// A path is relative to the helper's return value, not to a calling page.
pub fn set_section_text(
    files: &Workspace,
    path: &str,
    section: &str,
    node: &[usize],
    value: &str,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, section, node, value).map_err(|reason| vec![reason])
}

struct Audience {
    helper: Section,
    pages: Vec<PageLayout>,
    providers: BTreeMap<String, (String, String)>,
}

fn inspect(files: &Workspace, path: &str, source: &str, name: &str) -> Result<Audience, String> {
    let catalog = section_catalog(Path::new(path), source, files)?;
    let helper = catalog
        .sections
        .into_iter()
        .find(|s| s.name == name)
        .ok_or(TEXT)?;
    if helper.uses.is_empty() || helper.uses.len() > 256 {
        return Err("Select a display section with 1–256 page calls.".into());
    }
    let affected: BTreeSet<_> = helper.uses.iter().map(|u| u.page.as_str()).collect();
    let mut pages: Vec<_> = catalog
        .pages
        .into_iter()
        .filter(|p| affected.contains(p.name.as_str()))
        .collect();
    if pages.len() != affected.len() {
        return Err(USE.into());
    }
    let mut providers = BTreeMap::new();
    for guard in catalog.guarded {
        if let Some(page) = pages.iter_mut().find(|p| p.name == guard.layout.name) {
            providers.insert(page.name.clone(), (guard.actor.path, guard.actor.name));
            *page = guard.layout;
        }
    }
    Ok(Audience {
        helper,
        pages,
        providers,
    })
}

// Match exact name tokens to the catalog's direct calls. In particular an
// alias, an import or a use inside a conditional cannot hide behind a call
// elsewhere on the same source line.
fn references(files: &Workspace, path: &str, audience: &Audience) -> Result<Vec<String>, String> {
    let routes = site_routes(files, path)?;
    let mut uses = BTreeMap::new();
    for call in &audience.helper.uses {
        let page = audience
            .pages
            .iter()
            .find(|p| p.name == call.page)
            .ok_or(USE)?;
        let route = page.route.as_deref().ok_or(USE)?;
        let provider = audience.providers.get(&call.page);
        if !routes
            .iter()
            .any(|r| r.name == call.page && r.route == route && r.guarded == provider.is_some())
        {
            return Err(USE.into());
        }
        let node = call
            .path
            .iter()
            .try_fold(&page.root, |p, &index| p.children.get(index))
            .ok_or(USE)?;
        let property = node.properties.get("section").ok_or(USE)?;
        if node.span != call.call || property.value != audience.helper.name {
            return Err(USE.into());
        }
        let guard = provider.map_or_else(
            || "no provider".to_owned(),
            |(module, name)| format!("provider {module} / {name}"),
        );
        uses.insert(
            (property.span.start, property.span.end),
            format!("{} {route} at {:?}, {guard}", call.page, call.path),
        );
    }
    let mut review = Vec::new();
    for (file, text) in files.iter().filter(|(file, _)| file.ends_with(".py")) {
        for reference in references::section_uses(file, text, &audience.helper.name, file == path)?
        {
            if file == path && reference.kind == "identifier" {
                if let Some(note) = uses.remove(&(reference.span.start, reference.span.end)) {
                    review.push(format!("{file}:{} — {note}.", reference.line));
                    continue;
                }
            }
            return Err(format!("{USE} Check {file}:{}.", reference.line));
        }
    }
    if !uses.is_empty() {
        return Err(USE.into());
    }
    Ok(review)
}

fn propose(
    files: &Workspace,
    path: &str,
    section: &str,
    node: &[usize],
    value: &str,
) -> Result<Proposal, String> {
    if !path.ends_with(".py")
        || !identifier(section)
        || value.len() > 64 * 1024
        || value.contains('\0')
    {
        return Err(
            "Choose a public section and up to 64 KiB of display text without NUL characters."
                .into(),
        );
    }
    let mut budget = 16usize * 1024 * 1024;
    for (i, (_, source)) in files
        .iter()
        .filter(|(file, _)| file.ends_with(".py"))
        .enumerate()
    {
        if i >= 1024 || source.len() > budget {
            return Err(
                "Review up to 1024 Python files and 16 MiB of Python source together.".into(),
            );
        }
        budget -= source.len();
    }
    let source = files
        .get(path)
        .ok_or("Supply the current application source.")?;
    let mut original = inspect(files, path, source, section)?;
    let mut review = references(files, path, &original)?;
    let selected = node
        .iter()
        .try_fold(&mut original.helper.root, |p, &index| {
            p.children.get_mut(index)
        })
        .ok_or(TEXT)?;
    if !matches!(selected.kind.as_str(), "text" | "heading") {
        return Err(TEXT.into());
    }
    if selected.properties.contains_key("parameter") {
        return Err("Change this parameter at an individual section call.".into());
    }
    if selected.kind == "heading" && value.trim().is_empty() {
        return Err("Keep the heading nonempty.".into());
    }
    let property = selected.properties.get_mut("text").ok_or(TEXT)?;
    if property.value == value {
        return Err("Choose different display text.".into());
    }
    let mut updated = source.clone();
    updated.replace_range(property.span.start..property.span.end, &quoted(value));
    property.value = value.into();
    let result = inspect(files, path, &updated, section)?;
    let uses = &original.helper.uses;
    if original.helper.parameters != result.helper.parameters
        || !same(&original.helper.root, &result.helper.root, None)
        || original.providers != result.providers
        || uses.len() != result.helper.uses.len()
        || uses
            .iter()
            .zip(&result.helper.uses)
            .any(|(a, b)| a.page != b.page || a.path != b.path)
        || original.pages.len() != result.pages.len()
        || original
            .pages
            .iter()
            .zip(&result.pages)
            .any(|(a, b)| a.name != b.name || a.route != b.route || !same(&a.root, &b.root, None))
    {
        return Err(VERIFY.into());
    }
    review.insert(
        0,
        format!("Change one display literal in {section} for all listed calls. Check the original locations and any uses outside the supplied Python files."),
    );
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages: result.pages,
        review,
    })
}
