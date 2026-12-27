//! Author references to pages and images explicitly registered in this entry file.
use crate::{form_success::edit_options, quoted, site_routes, Proposal, Target, Workspace};
use hug_source::LayoutNode;
use ruff_python_ast::{
    visitor::source_order::{self, SourceOrderVisitor},
    Expr, Stmt,
};
use std::collections::BTreeSet;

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

pub(super) fn review(
    files: &Workspace,
    path: &str,
    root: &LayoutNode,
    effects: &mut Vec<String>,
) -> Result<(), String> {
    let mut pending = vec![root];
    let mut destinations = BTreeSet::new();
    let mut images = BTreeSet::new();
    while let Some(node) = pending.pop() {
        if node.kind == "link" {
            destinations.insert(node.properties["path"].value.as_str());
        } else if node.kind == "image" {
            images.insert((
                node.properties["path"].value.as_str(),
                node.properties["alt"].value.is_empty(),
            ));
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
    for destination in destinations {
        let page = pages.iter().find(|p| p.route == destination).ok_or(
            "Choose an existing literal page with known access in the same application file.",
        )?;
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
