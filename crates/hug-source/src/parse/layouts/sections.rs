//! Opt-in display-only helpers. Calls stay separate from the defining tree.
use super::{
    actor, literal, project, span, ActorPageLayout, ByteSpan, LayoutNode, LayoutProperty,
    PageLayout, Scope,
};
use ruff_python_ast::{Expr, ExprCall, Stmt};
use ruff_text_size::Ranged;
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

#[derive(Clone, Debug, Serialize)]
pub struct Section {
    pub name: String,
    pub parameters: Vec<String>,
    /// Editor guidance only. Never emit developer notes in application previews.
    #[serde(skip)]
    pub docstring: Option<String>,
    #[serde(skip)]
    heading_parameters: BTreeSet<String>,
    pub line: usize,
    /// Full function statement in the supplied UTF-8 buffer.
    pub definition: ByteSpan,
    pub root: LayoutNode,
    pub uses: Vec<SectionUse>,
    #[serde(skip)]
    pub(super) control: Option<super::ActorControl>,
}

impl Section {
    /// Optional editor text from a unique `Designer: ...` line, never the summary.
    pub fn designer_help(&self) -> Option<&str> {
        self.help_line("Designer")
    }

    /// Only explicitly named, public display inputs can have editor help.
    pub fn parameter_help(&self, name: &str) -> Option<&str> {
        if name.starts_with('_') || !self.parameters.iter().any(|p| p == name) {
            return None;
        }
        self.help_line(&format!("Designer.{name}"))
    }

    fn help_line(&self, key: &str) -> Option<&str> {
        // Count declarations before validation. A malformed duplicate must
        // not silently make the other line authoritative.
        let mut lines = self.docstring.as_deref()?.lines().filter_map(|line| {
            line.trim_start_matches(' ')
                .strip_prefix(key)?
                .strip_prefix(':')
        });
        let value = lines.next()?.strip_prefix(' ')?.trim_matches(' ');
        if lines.next().is_some()
            || value.is_empty()
            || value.chars().take(241).count() > 240
            || !crate::printable(value)
            || markup(value)
        {
            return None;
        }
        Some(value)
    }

    /// These inputs must produce a nonblank heading at every placement.
    pub fn is_heading_parameter(&self, name: &str) -> bool {
        self.heading_parameters.contains(name)
    }
}

// Ignore formatting in a short author hint. This is not sanitization:
// callers must still treat the result as untrusted plain text.
fn markup(value: &str) -> bool {
    let paired = |mark: &str| {
        value.match_indices(mark).any(|(i, _)| {
            let rest = &value[i + mark.len()..];
            !value[..i].ends_with(char::is_alphanumeric)
                && !rest.starts_with(char::is_whitespace)
                && rest.split_once(mark).is_some_and(|(text, _)| {
                    !text.is_empty() && !text.ends_with(char::is_whitespace)
                })
        })
    };
    value
        .split('<')
        .skip(1)
        .any(|rest| !rest.starts_with(char::is_whitespace) && rest.contains('>'))
        || value.trim_start_matches('#').starts_with(' ')
        || value.starts_with("> ")
        || value.contains("](")
        || ["`", "*", "_", "~~"].iter().any(|mark| paired(mark))
}

#[derive(Clone, Debug, Serialize)]
pub struct SectionUse {
    pub page: String,
    pub path: Vec<usize>,
    pub call: ByteSpan,
    pub arguments: BTreeMap<String, LayoutProperty>,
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
    catalog(path, text, files, ScopeKind::Display)
}

#[derive(Clone, Copy, PartialEq)]
pub(super) enum ScopeKind {
    Display,
    Tables,
    Controls,
}

pub(super) fn catalog(
    path: &Path,
    text: &str,
    files: &BTreeMap<String, String>,
    kind: ScopeKind,
) -> Result<SectionCatalog, String> {
    let mut actors = actor::Catalog::default();
    let mut index = BTreeMap::new();
    let mut pages = project(
        path,
        text,
        files,
        Some(&mut actors),
        Some((&mut index, kind)),
        None,
    )?;
    if kind != ScopeKind::Display {
        super::tables::check_pages(&index, &mut pages, &mut actors)?;
    }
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

pub(super) fn display(node: &LayoutNode) -> bool {
    match node.kind.as_str() {
        // The parser requires literal paths, labels and explicit image
        // alternatives. Authoring rechecks the destination or asset mount.
        "link" | "image" | "text" => true,
        "heading" => {
            (node.properties.contains_key("parameter")
                || node
                    .properties
                    .get("text")
                    .is_some_and(|v| !v.value.trim().is_empty()))
                && node.properties.get("level").is_none_or(|level| {
                    matches!(level.value.as_str(), "1" | "2" | "3" | "4" | "5" | "6")
                })
        }
        "row" | "column" => node.properties.is_empty() && node.children.iter().all(display),
        _ => false,
    }
}

fn parameters(f: &ruff_python_ast::StmtFunctionDef, scope: &Scope<'_>) -> Option<Vec<String>> {
    let args = &f.parameters;
    if !args.posonlyargs.is_empty()
        || !args.args.is_empty()
        || args.vararg.is_some()
        || args.kwarg.is_some()
        || args.kwonlyargs.len() > 32
        || (!args.kwonlyargs.is_empty() && !scope.names.unbound("str"))
    {
        return None;
    }
    let mut names = Vec::new();
    for arg in &args.kwonlyargs {
        let name = arg.name().as_str();
        if !name.is_ascii()
            || name.starts_with('_')
            || name == "hug"
            || arg.default.is_some()
            || !matches!(arg.annotation(),Some(Expr::Name(n)) if n.id=="str")
        {
            return None;
        }
        names.push(name.to_owned());
    }
    Some(names)
}

pub(super) fn collect(
    index: &mut BTreeMap<String, Section>,
    text: &str,
    body: &[Stmt],
    scope: &Scope<'_>,
    actors: Option<&actor::Catalog>,
    kind: ScopeKind,
) {
    let (mut line, mut offset) = (1, 0);
    for stmt in body {
        let Stmt::FunctionDef(f) = stmt else { continue };
        let name = f.name.as_str();
        if !scope.functions.contains_key(name)
            || !scope.names.unique(name)
            || f.is_async
            || f.type_params.is_some()
            || !f.decorator_list.is_empty()
            || f.returns.is_some()
        {
            continue;
        }
        let Some(parameters) = parameters(f, scope) else {
            continue;
        };
        let (returned, docstring) = match f.body.as_slice() {
            [Stmt::Return(r)] => (r, None),
            [Stmt::Expr(doc), Stmt::Return(r)] => {
                let Some(text) = literal(&doc.value) else {
                    continue;
                };
                (r, Some(text))
            }
            _ => continue,
        };
        let Some(root) = returned
            .value
            .as_deref()
            .and_then(|e| scope.display_node(e, 0, &parameters))
        else {
            continue;
        };
        let control = if display(&root) {
            None
        } else {
            let Some(control) =
                actors.and_then(|a| super::tables::control(a, name, &parameters, &root, kind))
            else {
                continue;
            };
            Some(control)
        };
        let mut used = BTreeSet::new();
        let mut heading_parameters = BTreeSet::new();
        let mut pending = vec![&root];
        while let Some(node) = pending.pop() {
            if let Some(param) = node.properties.get("parameter") {
                used.insert(&param.value);
                if node.kind == "heading" {
                    heading_parameters.insert(param.value.clone());
                }
            }
            pending.extend(&node.children);
        }
        if used.len() != parameters.len() {
            continue;
        }
        let start = f.start().to_usize();
        line += text[offset..start]
            .replace("\r\n", "\n")
            .matches(['\r', '\n'])
            .count();
        offset = start;
        index.insert(
            name.into(),
            Section {
                control,
                name: name.into(),
                parameters,
                docstring,
                heading_parameters,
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
    let helper = index.get(n.id.as_str())?;
    if !call.arguments.args.is_empty() || call.arguments.keywords.len() != helper.parameters.len() {
        return None;
    }
    let mut node = LayoutNode::opaque(call);
    for keyword in &call.arguments.keywords {
        let name = keyword.arg.as_deref()?;
        let value = literal(&keyword.value)?;
        if !helper.parameters.iter().any(|p| p == name)
            || value.len() > 64 * 1024
            || value.contains('\0')
            || (helper.is_heading_parameter(name) && value.trim().is_empty())
        {
            return None;
        }
        let property = LayoutProperty {
            span: span(&keyword.value),
            value,
        };
        if node
            .properties
            .insert(format!("arg.{name}"), property)
            .is_some()
        {
            return None;
        }
    }
    node.kind = match helper.control.as_ref().map(|c| c.kind.as_str()) {
        Some("form") => "form_section",
        Some("table") => "table_section",
        None => "section",
        _ => return None,
    }
    .into();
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
            let mut arguments = BTreeMap::new();
            for (key, arg) in &node.properties {
                if let Some(name) = key.strip_prefix("arg.") {
                    *remaining = remaining
                        .checked_sub(64 + name.len() + arg.value.len())
                        .ok_or("Section arguments exceed the 4 MiB use budget.")?;
                    arguments.insert(name.into(), arg.clone());
                }
            }
            section.uses.push(SectionUse {
                arguments,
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
