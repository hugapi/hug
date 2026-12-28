//! One display literal, with an explicit audience for every verified use.
use crate::{
    identifier, manage::references, quoted, remove::same, site_routes, Proposal, Workspace,
};
use hug_source::{section_catalog, ActorPageLayout, LayoutProperty, PageLayout, Section};
use ruff_text_size::Ranged;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

const USE: &str =
    "Resolve every call to the helper in a supported page before changing a shared section.";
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
    propose(files, path, section, node, Change::Text(value)).map_err(|reason| vec![reason])
}

/// Make a display literal configurable at each placement, preserving its
/// current value in every reviewed call. Never supply a hidden default.
pub fn parameterize_section(
    files: &Workspace,
    path: &str,
    section: &str,
    node: &[usize],
    parameter: &str,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, section, node, Change::Parameter(parameter)).map_err(|reason| vec![reason])
}

enum Change<'a> {
    Text(&'a str),
    Parameter(&'a str),
}

pub(super) struct Audience {
    pub(super) helper: Section,
    pub(super) pages: Vec<PageLayout>,
    pub(super) providers: BTreeMap<String, (String, String)>,
}

fn inspect(files: &Workspace, path: &str, source: &str, name: &str) -> Result<Audience, String> {
    let catalog = section_catalog(Path::new(path), source, files)?;
    let helper = catalog
        .sections
        .into_iter()
        .find(|s| s.name == name)
        .ok_or(TEXT)?;
    audience(helper, catalog.pages, catalog.guarded)
}

pub(super) fn audience(
    helper: Section,
    pages: Vec<PageLayout>,
    guarded: Vec<ActorPageLayout>,
) -> Result<Audience, String> {
    if helper.uses.is_empty() || helper.uses.len() > 256 {
        return Err("Select a section with 1–256 page calls.".into());
    }
    let affected: BTreeSet<_> = helper.uses.iter().map(|u| u.page.as_str()).collect();
    let mut pages: Vec<_> = pages
        .into_iter()
        .filter(|p| affected.contains(p.name.as_str()))
        .collect();
    if pages.len() != affected.len() {
        return Err(USE.into());
    }
    let mut providers = BTreeMap::new();
    for guard in guarded {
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
pub(super) fn references(
    files: &Workspace,
    path: &str,
    audience: &Audience,
    control_key: Option<&str>,
) -> Result<Vec<String>, String> {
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
        let mut node = &page.root;
        let mut scope = Vec::new();
        for &index in &call.path {
            if let Some(key) = node.properties.get("key") {
                scope.push(key.value.as_str());
            }
            node = node.children.get(index).ok_or(USE)?;
        }
        let placement = control_key.map_or_else(String::new, |key| {
            scope.push(key);
            format!(", key {}", scope.join("."))
        });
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
            format!(
                "{} {route} at {:?}{placement}, {guard}",
                call.page, call.path
            ),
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

pub(super) fn source_for_review<'a>(files: &'a Workspace, path: &str) -> Result<&'a str, String> {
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
    files
        .get(path)
        .map(String::as_str)
        .ok_or_else(|| "Supply the current application source.".into())
}

fn propose(
    files: &Workspace,
    path: &str,
    section: &str,
    node: &[usize],
    change: Change<'_>,
) -> Result<Proposal, String> {
    let (Change::Text(value) | Change::Parameter(value)) = change;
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
    let source = source_for_review(files, path)?;
    let mut original = inspect(files, path, source, section)?;
    let mut review = references(files, path, &original, None)?;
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
    let mut property = selected.properties.remove("text").ok_or(TEXT)?;
    let (updated, message) = match change {
        Change::Text(value) => {
            if selected.kind == "heading" && value.trim().is_empty() {
                return Err("Keep the heading nonempty.".into());
            }
            if property.value == value {
                return Err("Choose different display text.".into());
            }
            let mut updated = source.to_owned();
            updated.replace_range(property.span.start..property.span.end, &quoted(value));
            property.value = value.into();
            selected.properties.insert("text".into(), property);
            (
                updated,
                format!("Change one display literal in {section} for all listed calls."),
            )
        }
        Change::Parameter(name) => {
            selected.properties.insert(
                "parameter".into(),
                LayoutProperty {
                    value: name.into(),
                    span: property.span,
                },
            );
            let updated = parameterize(source, &mut original, name, property)?;
            (updated, format!("Require {name} on {section}. Each listed call keeps its current text and access rules."))
        }
    };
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
    crate::links::review_display(files, path, &result.helper.root, &mut review)?;
    review.insert(
        0,
        format!("{message} Check the original locations and any uses outside the supplied Python files."),
    );
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages: result.pages,
        review,
    })
}

// Work from original AST spans. Editing in reverse order keeps each original
// offset valid, even when a helper appears after one of the pages using it.
fn parameterize(
    source: &str,
    expected: &mut Audience,
    name: &str,
    property: LayoutProperty,
) -> Result<String, String> {
    let helper = &mut expected.helper;
    if !identifier(name)
        || name.len() > 128
        || name == "hug"
        || name == helper.name
        || hug_source::hide_default(name)
        || helper.parameters.iter().any(|n| n == name)
    {
        return Err("Choose a new public display parameter with a non-sensitive name.".into());
    }
    let literal = quoted(&property.value);
    if property.value.len() > 65536
        || property.value.contains('\0')
        || (literal.len() + name.len() + 4) * helper.uses.len() > 4 * 1024 * 1024
    {
        return Err("Choose a shorter display value or split the section uses.".into());
    }
    let parsed = ruff_python_parser::parse_module(source).map_err(|_| VERIFY)?;
    let args = parsed
        .syntax()
        .body
        .iter()
        .find_map(|stmt| match stmt {
            ruff_python_ast::Stmt::FunctionDef(f)
                if f.start().to_usize() == helper.definition.start =>
            {
                Some(&f.parameters)
            }
            _ => None,
        })
        .ok_or(VERIFY)?;
    let end = args.end().to_usize();
    let marker = if helper.parameters.is_empty() {
        "*, "
    } else {
        ""
    };
    let header = crate::connect::append_keyword(
        &source[..end],
        parsed.tokens(),
        &format!("{marker}{name}: str"),
    )?;
    let start = args.start().to_usize();
    let mut edits = vec![(start..end, header[start..].to_owned())];
    edits.push((property.span.start..property.span.end, name.to_string()));
    for usage in &helper.uses {
        let range = usage.call.start..usage.call.end;
        let call = &source[range.clone()];
        let replacement = crate::connect::set_keyword(call, name, Some(&literal))?;
        edits.push((range, replacement));
        let page = expected
            .pages
            .iter_mut()
            .find(|p| p.name == usage.page)
            .ok_or(USE)?;
        let node = usage
            .path
            .iter()
            .try_fold(&mut page.root, |p, &i| p.children.get_mut(i))
            .ok_or(USE)?;
        node.properties
            .insert(format!("arg.{name}"), property.clone());
    }
    helper.parameters.push(name.to_owned());
    edits.sort_unstable_by_key(|(range, _)| range.start);
    let mut out = source.to_owned();
    for (range, replacement) in edits.into_iter().rev() {
        out.replace_range(range, &replacement);
    }
    Ok(out)
}
