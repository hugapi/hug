//! Author references to pages and images explicitly registered in this entry file.
use crate::{form_success::edit_options, quoted, site_routes, Proposal, Target, Workspace};
use hug_source::LayoutNode;
use ruff_python_ast::{
    visitor::source_order::{self, SourceOrderVisitor},
    Expr, Stmt,
};
use std::{collections::BTreeSet, path::Path};

pub(super) fn validate(label: &str, destination: &str) -> Result<(), String> {
    if !hug_source::valid_link_label(label) || !hug_source::literal_route(destination) {
        return Err("Use a printable link label and a fixed local page path.".into());
    }
    Ok(())
}

/// Edit only the requested literals on a saved local link. The new destination
/// must already be registered, even when repairing a missing destination.
pub fn set_link(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    label: &str,
    destination: &str,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    edit_options(files, path, page, node, actor, "link", |link, source| {
        validate(label, destination)?;
        let mut edited = replace(
            link,
            source,
            page,
            node,
            [("path", destination), ("label", label)],
        )?;
        review(files, path, link, &mut edited.1)?;
        Ok(edited)
    })
}

/// Set a local image and its text alternative. An empty alt marks it decorative.
pub fn set_image(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    image_path: &str,
    alt: &str,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    edit_options(files, path, page, node, actor, "image", |image, source| {
        crate::images::validate(image_path, alt)?;
        let mut edited = replace(
            image,
            source,
            page,
            node,
            [("alt", alt), ("path", image_path)],
        )?;
        review(files, path, image, &mut edited.1)?;
        Ok(edited)
    })
}

fn replace(
    item: &mut LayoutNode,
    source: &str,
    page: &str,
    node: &[usize],
    changes: [(&str, &str); 2],
) -> Result<(String, Vec<String>), String> {
    let mut updated = source.to_owned();
    let mut effects = Vec::new();
    // Replace the second argument first. The earlier byte offsets stay valid.
    for (key, value) in changes {
        let property = item
            .properties
            .get_mut(key)
            .ok_or("Choose a literal link or image.")?;
        if property.value == value {
            continue;
        }
        let span = property.span;
        let start = item.span.start;
        updated.replace_range(span.start - start..span.end - start, &quoted(value));
        effects.push(format!(
            "Change {} {key} on {page}{node:?} from {:?} to {value:?}.",
            item.kind, property.value
        ));
        property.value = value.into();
    }
    Ok((updated, effects))
}

/// Check the dependencies of a display helper before inlining a placement.
/// This reads only the supplied Python sources, never the mounted files.
pub fn review_section_media(
    files: &Workspace,
    path: &str,
    section: &str,
) -> Result<Vec<String>, String> {
    let mut effects = Vec::new();
    review_sections(files, path, BTreeSet::from([section]), &mut effects)?;
    Ok(effects)
}

pub(super) fn review(
    files: &Workspace,
    path: &str,
    root: &LayoutNode,
    effects: &mut Vec<String>,
) -> Result<(), String> {
    review_calls(files, path, root, effects)?;
    review_nodes(files, path, vec![root], false, effects)
}

pub(super) fn review_calls(
    files: &Workspace,
    path: &str,
    root: &LayoutNode,
    effects: &mut Vec<String>,
) -> Result<(), String> {
    // A copied call is a leaf in the page tree. Inspect each referenced
    // display helper once, even when a whole page is duplicated.
    let mut names = BTreeSet::new();
    let mut pending = vec![root];
    while let Some(node) = pending.pop() {
        if node.kind == "section" {
            names.insert(node.properties["section"].value.as_str());
        }
        pending.extend(&node.children);
    }
    review_sections(files, path, names, effects)
}

fn review_sections(
    files: &Workspace,
    path: &str,
    mut names: BTreeSet<&str>,
    effects: &mut Vec<String>,
) -> Result<(), String> {
    if names.is_empty() {
        return Ok(());
    }
    let source = crate::site::source(files, path)?;
    let catalog = hug_source::section_catalog(Path::new(path), source, files)?;
    let mut roots = Vec::new();
    for helper in &catalog.sections {
        if names.remove(helper.name.as_str()) {
            roots.push(&helper.root);
        }
    }
    if !names.is_empty() {
        return Err("Choose a verified display section in the same file.".into());
    }
    review_nodes(files, path, roots, true, effects)
}

pub(super) fn review_display(
    files: &Workspace,
    path: &str,
    root: &LayoutNode,
    effects: &mut Vec<String>,
) -> Result<(), String> {
    review_nodes(files, path, vec![root], true, effects)
}

fn review_nodes(
    files: &Workspace,
    path: &str,
    mut pending: Vec<&LayoutNode>,
    shared: bool,
    effects: &mut Vec<String>,
) -> Result<(), String> {
    let mut destinations = BTreeSet::new();
    let mut images = BTreeSet::new();
    while let Some(node) = pending.pop() {
        if node.kind == "link" {
            let route = &node.properties["path"].value;
            if shared {
                let label = &node.properties["label"].value;
                validate(label, route)?;
                effects.push(format!("Link label {label:?} opens {route}."));
            }
            destinations.insert(route.as_str());
        } else if node.kind == "image" {
            let image = &node.properties["path"].value;
            let alt = &node.properties["alt"].value;
            if shared {
                crate::images::validate(image, alt)?;
                if !alt.is_empty() {
                    effects.push(format!("Text alternative for {image} is {alt:?}."));
                }
            }
            images.insert((image.as_str(), alt.is_empty()));
        }
        pending.extend(&node.children);
    }
    if !images.is_empty() {
        crate::images::review(files, path, images, effects)?;
    }
    if destinations.is_empty() {
        return Ok(());
    }
    let pages = site_routes(files, path)?;
    let claims = if shared {
        crate::routes::inspect(path, &files[path])?
    } else {
        vec![]
    };
    for destination in destinations {
        let page = pages.iter().find(|p| p.route == destination).ok_or(
            "Choose an existing literal page with known access in the same application file.",
        )?;
        if shared
            && claims
                .iter()
                .any(|c| c.path != destination && hug_core::route::overlaps(destination, &c.path))
        {
            return Err("Resolve overlapping routes before sharing this link.".into());
        }
        let access = if page.guarded {
            "The destination is guarded by its own actor provider. The link grants no access."
        } else {
            "The destination has no page access provider."
        };
        effects.push(format!("Link to {} at {destination}. {access}", page.name));
    }
    Ok(())
}

// A link can appear inside a conditional that the layout inspector leaves opaque.
// Check direct calls throughout the entry file, decoding Python string escapes.
struct Incoming<'a> {
    path: &'a str,
    blocked: bool,
}

impl<'a> SourceOrderVisitor<'a> for Incoming<'_> {
    fn visit_expr(&mut self, expr: &'a Expr) {
        if let Expr::Call(call) = expr {
            if let Some(kw) = call.arguments.find_keyword("navigate_on_success") {
                self.blocked |=
                    !matches!(&kw.value,Expr::StringLiteral(s) if s.value.to_str()!=self.path);
            }
            if matches!(&*call.func, Expr::Attribute(attr)
                if attr.attr.as_str() == "link" && matches!(&*attr.value, Expr::Name(n) if n.id.as_str() == "hug"))
            {
                self.blocked |= !matches!(call.arguments.args.as_ref(),
                    [_, Expr::StringLiteral(s)] if s.value.to_str() != self.path);
            }
        }
        if !self.blocked {
            source_order::walk_expr(self, expr);
        }
    }
}

pub(super) fn ensure_unreferenced<'a>(
    body: impl IntoIterator<Item = &'a Stmt>,
    path: &str,
) -> Result<(), String> {
    let mut scan = Incoming {
        path,
        blocked: false,
    };
    for statement in body {
        scan.visit_stmt(statement);
        if scan.blocked {
            return Err("Update or remove links to this page and resolve dynamic hug.link destinations before changing its address.".into());
        }
    }
    Ok(())
}
