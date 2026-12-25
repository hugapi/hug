//! One explicit module-level site declaration. Never discover a menu by listing routes.
use crate::{
    connect::check_controls,
    identifier, quoted,
    remove::{check_lines, leading_comment},
    routes, Proposal, Workspace,
};
use hug_render::Site;
use hug_source::{control_section_catalog, PageLayout};
use ruff_python_ast::{
    token::TokenKind,
    visitor::{self, Visitor},
    Expr, ExprCall, Stmt,
};
use ruff_text_size::Ranged;
use std::{
    collections::{BTreeMap, BTreeSet},
    ops::Range,
    path::Path,
};

const SHAPE: &str =
    "Use one standalone hug.site(...) call with literal navigation pairs and named settings.";
const COMMENT: &str =
    "Move comments and other statements away from the site declaration before editing it.";

fn literal(expr: &Expr) -> Result<String, String> {
    match expr {
        Expr::StringLiteral(s) if !s.value.is_implicit_concatenated() => Ok(s.value.to_string()),
        _ => Err(SHAPE.into()),
    }
}

fn sequence(expr: &Expr) -> Result<&[Expr], String> {
    match expr {
        Expr::List(items) => Ok(&items.elts),
        Expr::Tuple(items) => Ok(&items.elts),
        _ => Err(SHAPE.into()),
    }
}

fn settings(call: &ExprCall) -> Result<Site, String> {
    if !call.arguments.args.is_empty() {
        return Err(SHAPE.into());
    }
    let mut site = Site::default();
    let mut seen = BTreeSet::new();
    for kw in &call.arguments.keywords {
        let name = kw.arg.as_deref().ok_or(SHAPE)?;
        if !seen.insert(name) {
            return Err(SHAPE.into());
        }
        match name {
            "navigation" => {
                for item in sequence(&kw.value)? {
                    let [label, path] = sequence(item)? else {
                        return Err(SHAPE.into());
                    };
                    site.navigation.push((literal(label)?, literal(path)?));
                }
            }
            "accent" | "font" | "spacing" if matches!(kw.value, Expr::NoneLiteral(_)) => {}
            "accent" => site.accent = Some(literal(&kw.value)?),
            "font" => site.font = Some(literal(&kw.value)?),
            "spacing" => site.spacing = Some(literal(&kw.value)?),
            _ => return Err(SHAPE.into()),
        }
    }
    site.validate()?;
    Ok(site)
}

fn member(expr: &Expr) -> bool {
    matches!(expr, Expr::Attribute(a) if a.attr.as_str() == "site"
        && matches!(a.value.as_ref(), Expr::Name(n) if n.id == "hug"))
}

// Reject every use except the attribute belonging to the selected call.
// This includes imports, aliases, branches and nested calls.
#[derive(Default)]
struct Review {
    selected: Option<usize>,
    unknown: bool,
}

impl<'a> Visitor<'a> for Review {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        let reserved = "__hug_site__";
        self.unknown |= match stmt {
            Stmt::ImportFrom(i) => i.names.iter().any(|a| {
                a.asname.as_ref().unwrap_or(&a.name).as_str() == reserved
                    || (i
                        .module
                        .as_deref()
                        .is_some_and(|m| m == "hug" || m.starts_with("hug."))
                        && a.name.as_str() == "site")
            }),
            Stmt::Import(i) => i
                .names
                .iter()
                .any(|a| a.asname.as_ref().unwrap_or(&a.name).as_str() == reserved),
            Stmt::FunctionDef(f) => f.name.as_str() == reserved,
            Stmt::ClassDef(c) => c.name.as_str() == reserved,
            _ => false,
        };
        visitor::walk_stmt(self, stmt);
    }
    fn visit_expr(&mut self, expr: &'a Expr) {
        if (member(expr) && self.selected != Some(expr.start().to_usize()))
            || matches!(expr, Expr::Name(n) if n.id == "__hug_site__")
        {
            self.unknown = true;
        }
        visitor::walk_expr(self, expr);
    }
}

/// A route edit must neither activate a stale link nor strand an existing one.
/// Avoid applying site-specific source restrictions to unrelated applications.
pub(crate) fn validate_edit(
    files: &Workspace,
    path: &str,
    before: &str,
    after: &str,
) -> Result<(), String> {
    if let Some(original) = existing_in(files, path, before)? {
        if inspect(files, path, after)?.site.as_ref() != Some(&original) {
            return Err("Review site settings separately from route changes.".into());
        }
    }
    Ok(())
}

/// Read settings for display without imposing authoring restrictions on
/// applications that have no site declaration. Never guess on dynamic calls.
pub fn existing_site(files: &Workspace, path: &str) -> Result<Option<Site>, String> {
    let text = files
        .get(path)
        .ok_or("Supply the current application source.")?;
    if text.len() > 16 * 1024 * 1024 {
        return Err("Keep the application source within 16 MiB.".into());
    }
    existing_in(files, path, text)
}

fn existing_in(files: &Workspace, path: &str, text: &str) -> Result<Option<Site>, String> {
    let parsed =
        ruff_python_parser::parse_module(text).map_err(|_| "Review the application syntax.")?;
    let mut review = Review::default();
    review.visit_body(&parsed.syntax().body);
    if !review.unknown {
        return Ok(None);
    }
    source(files, path)?;
    Ok(inspect(files, path, text)?.site)
}

/// One candidate for an explicit navigation link, in Python source order.
/// A verified provider binding cannot prove a particular access decision.
#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize)]
pub struct SiteRoute {
    pub name: String,
    pub route: String,
    pub guarded: bool,
}

pub fn site_routes(files: &Workspace, path: &str) -> Result<Vec<SiteRoute>, String> {
    let text = source(files, path)?;
    Ok(read_for_repair(files, path, text)?.candidates)
}

struct Inspection {
    candidates: Vec<SiteRoute>,
    site: Option<Site>,
    // Whole standalone statement including its newline, or the empty import gap.
    edit: Option<Range<usize>>,
    pages: Vec<PageLayout>,
    guarded: BTreeSet<String>,
    missing_link: bool,
}

fn inspect(files: &Workspace, path: &str, source: &str) -> Result<Inspection, String> {
    let current = read_for_repair(files, path, source)?;
    if current.missing_link {
        return Err("Review hug.site navigation. Remove or replace missing destinations before changing routes.".into());
    }
    Ok(current)
}

// Only an explicit replacement of the entire declaration may start with a
// missing destination. Keep every other validation, including ambiguous routes.
fn read_for_repair(files: &Workspace, path: &str, source: &str) -> Result<Inspection, String> {
    check_lines(source)?;
    let parsed =
        ruff_python_parser::parse_module(source).map_err(|_| "Check the site's Python syntax.")?;
    let body = &parsed.syntax().body;
    let mut site = None;
    let mut edit = None;
    let mut review = Review::default();
    let mut imported = false;
    let mut leading = true;
    for (index, stmt) in body.iter().enumerate() {
        let start = stmt.start().to_usize();
        let end = stmt.end().to_usize();
        match stmt {
            Stmt::Expr(e) if index == 0 && matches!(e.value.as_ref(), Expr::StringLiteral(_)) => {
                continue
            }
            Stmt::Import(i) => {
                if i.names
                    .iter()
                    .any(|a| a.name.as_str() == "hug" && a.asname.is_none())
                {
                    if !leading || imported {
                        return Err(SHAPE.into());
                    }
                    imported = true;
                }
            }
            Stmt::ImportFrom(_) => {}
            _ => leading = false,
        }
        if leading && imported {
            if let Some((tail, _)) = source[end..].split_once('\n') {
                edit = (tail.trim().is_empty() || tail.trim_start().starts_with('#')).then(|| {
                    let at = end + tail.len() + 1;
                    at..at
                });
            }
        }
        let Stmt::Expr(e) = stmt else { continue };
        let Expr::Call(call) = e.value.as_ref() else {
            continue;
        };
        if !member(&call.func) {
            continue;
        }
        if !imported || site.is_some() {
            return Err(SHAPE.into());
        }
        review.selected = Some(call.func.start().to_usize());
        site = Some(settings(call)?);
        let until = source[end..]
            .find('\n')
            .map_or(source.len(), |n| end + n + 1);
        let clean = (start == 0 || source[..start].ends_with('\n'))
            && !leading_comment(&source[..start])
            && source[end..until].trim().is_empty()
            && !parsed.tokens().iter().any(|t| {
                t.kind() == TokenKind::Comment && (start..end).contains(&t.start().to_usize())
            });
        edit = clean.then_some(start..until);
    }
    review.visit_body(body);
    if review.unknown || !imported || !hug_source::stable_binding(source, "hug") {
        return Err(SHAPE.into());
    }
    let claims = routes::inspect(path, source)?;
    let catalog = control_section_catalog(Path::new(path), source, files)?;
    let pages = catalog.pages;
    let mut guarded = BTreeSet::new();
    let mut missing_link = false;
    let assets: Vec<_> = claims.iter().filter(|r| r.asset_prefix).cloned().collect();
    let mut by_route = BTreeMap::new();
    for claim in &claims {
        by_route
            .entry(claim.path.as_str())
            .and_modify(|slot| *slot = None)
            .or_insert(Some(claim));
    }
    let actors = catalog.guarded;
    let protected: BTreeSet<_> = actors
        .iter()
        .filter(|a| check_controls(&a.layout.root).is_ok())
        .map(|a| (&a.layout.name, &a.layout.route))
        .collect();
    let mut candidates = Vec::new();
    for page in &pages {
        let Some(route) = &page.route else { continue };
        let Some(Some(claim)) = by_route.get(route.as_str()) else {
            continue;
        };
        if claim.name != page.name || routes::check_page(route, &assets).is_err() {
            continue;
        }
        let guarded = protected.contains(&(&page.name, &page.route));
        if !guarded
            && (claim.provider_declared != Some(false)
                || page.route_span.is_none()
                || check_controls(&page.root).is_err())
        {
            continue;
        }
        candidates.push(SiteRoute {
            name: page.name.clone(),
            route: route.clone(),
            guarded,
        });
    }
    if let Some(site) = &site {
        if candidates.is_empty() {
            return Err("Keep at least one literal composed page or remove hug.site before deleting the last one.".into());
        }
        let eligible: BTreeMap<_, _> = candidates.iter().map(|c| (&c.route, c.guarded)).collect();
        for (_, link) in &site.navigation {
            routes::check_page(link, &assets)?;
            if !by_route.contains_key(link.as_str()) {
                missing_link = true;
                continue;
            }
            if *eligible.get(link).ok_or("Review hug.site navigation. Remove links before moving their destinations and link only to unambiguous literal composed pages.")?{
                guarded.insert(link.clone());
            }
        }
    }
    Ok(Inspection {
        candidates,
        site,
        edit,
        pages,
        guarded,
        missing_link,
    })
}

pub(super) fn source<'a>(files: &'a Workspace, path: &str) -> Result<&'a str, String> {
    if !path.strip_suffix(".py").is_some_and(identifier)
        || files.keys().any(|f| {
            f.eq_ignore_ascii_case("__init__.py")
                || f.eq_ignore_ascii_case("hug.py")
                || f.eq_ignore_ascii_case("hug/__init__.py")
                || (f != path && f.eq_ignore_ascii_case(path))
        })
    {
        return Err("Choose a standalone Python application with a distinct name.".into());
    }
    files
        .get(path)
        .filter(|text| text.len() <= 16 * 1024 * 1024)
        .map(String::as_str)
        .ok_or_else(|| "Supply the current application source up to 16 MiB.".into())
}

/// Read literal settings for a repair dialog only. Some destinations may
/// be missing. Never use this result as a checked preview or run plan.
pub fn site_for_repair(files: &Workspace, path: &str) -> Result<Option<Site>, String> {
    Ok(read_for_repair(files, path, source(files, path)?)?.site)
}

/// Inspect the exact workspace snapshot without importing Python.
pub fn inspect_site(files: &Workspace, path: &str) -> Result<Option<Site>, Vec<String>> {
    source(files, path)
        .and_then(|text| inspect(files, path, text))
        .map(|i| i.site)
        .map_err(|e| vec![e])
}

fn declaration(site: &Site, nl: &str) -> String {
    let mut lines = Vec::new();
    if !site.navigation.is_empty() {
        lines.push("    navigation=[".into());
        for (label, path) in &site.navigation {
            lines.push(format!("        ({}, {}),", quoted(label), quoted(path)));
        }
        lines.push("    ],".into());
    }
    for (name, value) in [
        ("accent", &site.accent),
        ("font", &site.font),
        ("spacing", &site.spacing),
    ] {
        if let Some(value) = value {
            lines.push(format!("    {name}={},", quoted(value)));
        }
    }
    if lines.is_empty() {
        return "hug.site()".into();
    }
    format!("hug.site({nl}{}{nl})", lines.join(nl))
}

/// Replace the complete declaration with the caller's explicit settings.
/// None removes the declaration. The proposal never changes any file on disk.
pub fn set_site(
    files: &Workspace,
    path: &str,
    site: Option<&Site>,
) -> Result<Proposal, Vec<String>> {
    change(files, path, site).map_err(|e| vec![e])
}

fn change(files: &Workspace, path: &str, site: Option<&Site>) -> Result<Proposal, String> {
    let source = source(files, path)?;
    let before = read_for_repair(files, path, source)?;
    if before.site.as_ref() == site {
        return Err("The site settings already match.".into());
    }
    let range = before.edit.ok_or(COMMENT)?;
    let nl = if source.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let mut replacement = String::new();
    if let Some(site) = site {
        site.validate()?;
        replacement = declaration(site, nl);
        if range.is_empty() || source[range.clone()].ends_with('\n') {
            replacement.push_str(nl);
        }
    }
    let mut updated = source.to_owned();
    updated.replace_range(range, &replacement);
    if updated.len() > 16 * 1024 * 1024 {
        return Err("Keep the complete application source within 16 MiB.".into());
    }
    let after = inspect(files, path, &updated)?;
    if after.site.as_ref() != site {
        return Err("Cannot verify the proposed site settings.".into());
    }
    let mut review = vec![
        "Review navigation labels, destinations and styling on every composed page. No permissions change.".into(),
    ];
    if before.missing_link {
        review.push("The original navigation had missing destinations. Review the complete replacement against the intended menu.".into());
    }
    for link in after.guarded {
        review.push(format!("The link to {link} is visible to all visitors. The destination still checks its request provider."));
    }
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages: after.pages,
        review,
    })
}
