//! Opt-in display-only helpers. Calls stay separate from the defining tree.
use super::{
    actor, literal, project, span, ActorPageLayout, ByteSpan, LayoutNode, LayoutProperty,
    PageLayout, Scope,
};
use ruff_python_ast::{Expr, ExprCall, Stmt};
use ruff_text_size::Ranged;
use serde::Serialize;
use std::{collections::BTreeMap, path::Path};

#[derive(Clone, Debug, Serialize)]
pub struct Section {
    pub name: String,
    pub line: usize,
    /// Full function statement in the supplied UTF-8 buffer.
    pub definition: ByteSpan,
    pub root: LayoutNode,
    pub uses: Vec<SectionUse>,
}

#[derive(Clone, Debug, Serialize)]
pub struct SectionUse {
    pub page: String,
    pub path: Vec<usize>,
    pub call: ByteSpan,
}

#[derive(Clone, Debug, Serialize)]
pub struct SectionCatalog {
    pub sections: Vec<Section>,
    pub pages: Vec<PageLayout>,
    pub guarded: Vec<ActorPageLayout>,
}

/// Project an exact workspace snapshot without following imports on disk.
/// Only this opt-in view identifies section calls within literal groups.
pub fn section_catalog(
    path: &Path,
    text: &str,
    files: &BTreeMap<String, String>,
) -> Result<SectionCatalog, String> {
    let mut actors = actor::Catalog::default();
    let mut index = BTreeMap::new();
    let pages = project(path, text, files, Some(&mut actors), Some(&mut index))?;
    let mut guarded = actors.pages;
    guarded.sort_by_key(|p| p.layout.line);
    // A long page name occurs once in the source but once per call in the
    // use index. Share the budget across all helpers and both kinds of pages.
    let mut remaining = 4 * 1024 * 1024;
    for page in pages.iter().chain(guarded.iter().map(|p| &p.layout)) {
        uses(
            &mut index,
            &page.name,
            &page.root,
            &mut Vec::new(),
            &mut remaining,
        )?;
    }
    let mut sections: Vec<_> = index.into_values().collect();
    sections.sort_by_key(|s| s.definition.start);
    for section in &mut sections {
        section.uses.sort_by_key(|u| u.call.start);
    }
    Ok(SectionCatalog {
        sections,
        pages,
        guarded,
    })
}

pub fn sections_in_workspace(
    path: &Path,
    text: &str,
    files: &BTreeMap<String, String>,
) -> Result<Vec<Section>, String> {
    Ok(section_catalog(path, text, files)?.sections)
}

fn display(node: &LayoutNode) -> bool {
    match node.kind.as_str() {
        "text" => true,
        "heading" => {
            !node.properties["text"].value.trim().is_empty()
                && node.properties.get("level").is_none_or(|level| {
                    matches!(level.value.as_str(), "1" | "2" | "3" | "4" | "5" | "6")
                })
        }
        "row" | "column" => node.properties.is_empty() && node.children.iter().all(display),
        _ => false,
    }
}

pub(super) fn collect(
    index: &mut BTreeMap<String, Section>,
    text: &str,
    body: &[Stmt],
    scope: &Scope<'_>,
) {
    let (mut line, mut offset) = (1, 0);
    for stmt in body {
        let Stmt::FunctionDef(f) = stmt else { continue };
        let name = f.name.as_str();
        if !scope.functions.contains_key(name)
            || !scope.names.unique(name)
            || f.is_async
            || !f.parameters.is_empty()
            || f.type_params.is_some()
            || !f.decorator_list.is_empty()
            || f.returns.is_some()
        {
            continue;
        }
        let returned = match f.body.as_slice() {
            [Stmt::Return(r)] => r,
            [Stmt::Expr(doc), Stmt::Return(r)] if literal(&doc.value).is_some() => r,
            _ => continue,
        };
        let Some(root) = returned
            .value
            .as_deref()
            .and_then(|e| scope.node(e, 0))
            .filter(display)
        else {
            continue;
        };
        let start = f.start().to_usize();
        line += text[offset..start]
            .replace("\r\n", "\n")
            .matches(['\r', '\n'])
            .count();
        offset = start;
        index.insert(
            name.into(),
            Section {
                name: name.into(),
                line,
                definition: span(f),
                root,
                uses: Vec::new(),
            },
        );
    }
}

pub(super) fn reference(index: &BTreeMap<String, Section>, call: &ExprCall) -> Option<LayoutNode> {
    let Expr::Name(n) = call.func.as_ref() else {
        return None;
    };
    if !index.contains_key(n.id.as_str())
        || !call.arguments.args.is_empty()
        || !call.arguments.keywords.is_empty()
    {
        return None;
    }
    let mut node = LayoutNode::opaque(call);
    node.kind = "section".into();
    node.properties.insert(
        "section".into(),
        LayoutProperty {
            span: span(n),
            value: n.id.to_string(),
        },
    );
    Some(node)
}

fn uses(
    index: &mut BTreeMap<String, Section>,
    page: &str,
    node: &LayoutNode,
    path: &mut Vec<usize>,
    remaining: &mut usize,
) -> Result<(), String> {
    if let Some(property) = node.properties.get("section") {
        if let Some(section) = index.get_mut(&property.value) {
            // Charge a fixed 64-bit representation even on smaller targets.
            *remaining = remaining
                .checked_sub(64 + 8 * path.len())
                .and_then(|bytes| bytes.checked_sub(page.len()))
                .ok_or(
                    "Section references exceed 4 MiB. Shorten page names or split the module.",
                )?;
            section.uses.push(SectionUse {
                page: page.into(),
                path: path.clone(),
                call: node.span,
            });
        }
    }
    for (i, child) in node.children.iter().enumerate() {
        path.push(i);
        uses(index, page, child, path, remaining)?;
        path.pop();
    }
    Ok(())
}
