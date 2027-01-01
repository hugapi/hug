//! Read-only source identities for the literal subset of authored pages.
//! A span locates syntax in one exact byte sequence. It grants no write access.
use super::{
    aliases, bindings::Names, checks, exports, parse_source, signature_with_aliases, source,
};
use crate::StaticField;
use ruff_python_ast::{
    helpers::any_over_expr,
    visitor::{self, Visitor},
    Expr, ExprCall, ExprContext, Stmt, StmtFunctionDef,
};
use ruff_text_size::Ranged;
use serde::Serialize;
use std::{
    cell::OnceCell,
    collections::{BTreeMap, BTreeSet},
    path::Path,
    sync::Arc,
};

mod actor;
mod library;
mod origin;
mod rows;
pub use rows::RowEdit;
mod sections;
mod tables;
pub use actor::{
    actor_provider, pages_with_actor_in_workspace, ActorControl, ActorPageLayout, ActorReference,
};
pub use origin::ambiguous_module;
pub use sections::{section_catalog, sections_in_workspace, Section, SectionCatalog, SectionUse};
pub use tables::{
    control_section_catalog, table_section_catalog, FormSection, TableSection, TableSectionCatalog,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub struct ByteSpan {
    pub start: usize,
    pub end: usize,
}
fn span(expr: &impl Ranged) -> ByteSpan {
    ByteSpan {
        start: expr.start().to_usize(),
        end: expr.end().to_usize(),
    }
}

#[derive(Clone, Debug, Serialize)]
pub struct LayoutProperty {
    pub span: ByteSpan,
    /// Inspector text only. A clear list displays as comma-separated names.
    /// A property span does not imply that the property is editable.
    pub value: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct LayoutNode {
    pub kind: String,
    pub span: ByteSpan,
    pub arguments: Option<ByteSpan>,
    pub reference: Option<ByteSpan>,
    pub binding: Option<String>,
    pub target: Option<String>,
    #[serde(skip)]
    form_source: Option<Arc<str>>,
    /// Spelled public import, not a resolved library identity. For a bound
    /// form, form_fields() lists only explicit types, never live defaults.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub library_target: Option<String>,
    pub fields: Vec<String>,
    #[serde(skip)]
    success_fields: BTreeSet<String>,
    #[serde(skip)]
    inputs: Arc<[StaticField]>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub row_edit: Option<RowEdit>,
    pub properties: BTreeMap<String, LayoutProperty>,
    pub children: Vec<LayoutNode>,
}

impl LayoutNode {
    /// Workspace-relative file of the selected direct form definition.
    /// Syntactic evidence only. Recheck the workspace before opening a file.
    pub fn form_source(&self) -> Option<&str> {
        self.form_source.as_deref()
    }

    /// A public parameter can expand into a record of controls. Keep its name
    /// in previews but only offer verified controls for reset or focus edits.
    pub fn accepts_success_field(&self, name: &str) -> bool {
        self.kind == "form" && self.success_fields.contains(name)
    }

    /// Public parameters in source order. An unresolved control remains None.
    /// Keep raw metadata out of serialized layouts and project only known controls.
    pub fn form_fields(&self) -> &[StaticField] {
        if self.kind == "form" {
            &self.inputs
        } else {
            &[]
        }
    }

    /// Candidate reader inputs. Never emit these as authored filters.
    pub fn available_filters(&self) -> &[StaticField] {
        if self.kind == "table" {
            &self.inputs
        } else {
            &[]
        }
    }

    /// Authored order, including only verified inputs chosen at this placement.
    pub fn selected_filters(&self) -> impl Iterator<Item = &StaticField> {
        self.properties
            .get("filters")
            .into_iter()
            .flat_map(|p| p.value.split(", "))
            .filter_map(|name| self.available_filters().iter().find(|f| f.name == name))
    }

    fn opaque(expr: &impl Ranged) -> Self {
        Self::opaque_span(span(expr))
    }

    fn opaque_span(span: ByteSpan) -> Self {
        Self {
            kind: "opaque".into(),
            span,
            arguments: None,
            binding: None,
            reference: None,
            target: None,
            form_source: None,
            library_target: None,
            fields: vec![],
            success_fields: BTreeSet::new(),
            inputs: Arc::default(),
            row_edit: None,
            properties: BTreeMap::new(),
            children: vec![],
        }
    }
}

#[derive(Clone, Debug, Serialize)]
pub struct PageLayout {
    /// Source-owned actions and state. Only literal display text can be edited.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub component_version: Option<u8>,
    pub name: String,
    pub line: usize,
    pub route: Option<String>,
    #[serde(skip)]
    pub title: Option<String>,
    /// The exact literal on a uniquely bound page, including its quotes.
    /// Distinct from layout ownership, which may remain opaque.
    #[serde(skip)]
    pub route_span: Option<ByteSpan>,
    pub root: LayoutNode,
}

/// Preserve original byte offsets, including CRLF. Ordinary discovery can
/// decode more encodings because its output is never used as edit ranges.
pub fn pages(path: &Path) -> Result<Vec<PageLayout>, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    pages_from_text(path, &text)
}

pub fn pages_from_text(path: &Path, text: &str) -> Result<Vec<PageLayout>, String> {
    pages_in_workspace(path, text, &BTreeMap::new())
}

fn utf8(text: &str) -> bool {
    !text.starts_with('\u{feff}')
        && source::cookie(text.as_bytes())
            .is_none_or(|name| matches!(name.as_str(), "utf-8" | "utf8" | "utf-8-sig"))
}

/// Read the current draft and optional sibling sources without filesystem
/// access. All spans refer to `text`, which takes precedence over `files`.
/// Paths are workspace-relative, with slash-separated keys in `files`.
pub fn pages_in_workspace(
    path: &Path,
    text: &str,
    files: &BTreeMap<String, String>,
) -> Result<Vec<PageLayout>, String> {
    project(path, text, files, None, None, None)
}

/// Separate read-only evidence. Ordinary page editing still treats parameterized
/// factories as opaque. A route parameter never grants access to a record.
#[derive(Clone, Debug)]
pub struct NumericPage {
    pub layout: PageLayout,
    pub parameter: String,
}

fn final_parameter(template: &str) -> Option<&str> {
    let names = hug_core::route::parameters(template).ok()?;
    let [name] = names.as_slice() else {
        return None;
    };
    template.ends_with(&format!("/{{{name}}}")).then_some(*name)
}

/// The trial admits canonical unsigned decimal ID spellings in signed 32-bit range.
pub fn numeric_page_path(template: &str, parameter: &str, value: &str) -> Result<String, String> {
    if final_parameter(template) != Some(parameter) {
        return Err("Choose the single final parameter of the reviewed page.".into());
    }
    if !value
        .parse::<i32>()
        .is_ok_and(|n| n >= 0 && n.to_string() == value)
    {
        return Err("Enter an ID from 0 to 2147483647 without signs or leading zeros.".into());
    }
    Ok(format!("{}/{value}", template.rsplit_once('/').unwrap().0))
}

pub fn numeric_pages_from_text(path: &Path, text: &str) -> Result<Vec<NumericPage>, String> {
    let mut numeric = Vec::new();
    project(path, text, &BTreeMap::new(), None, None, Some(&mut numeric))?;
    numeric.sort_by_key(|p| p.layout.line);
    Ok(numeric)
}

fn project(
    path: &Path,
    text: &str,
    files: &BTreeMap<String, String>,
    mut catalog: Option<&mut actor::Catalog>,
    sections: Option<(&mut BTreeMap<String, Section>, sections::ScopeKind)>,
    mut numeric: Option<&mut Vec<NumericPage>>,
) -> Result<Vec<PageLayout>, String> {
    if catalog.is_some() {
        let Some(name) = path.to_str() else {
            return Ok(Vec::new());
        };
        if name.contains([':', '\\']) || name.split('/').any(|p| matches!(p, "" | "." | "..")) {
            return Err("Use a workspace-relative path for provider references.".into());
        }
    }
    if !utf8(text) {
        return Err("Layout inspection needs UTF-8 source without a byte-order mark.".into());
    }
    let (parsed, _) = parse_source(path, text)?;
    let body = &parsed.syntax().body;
    let public = exports::read(body).map_err(|e| e.reason.to_string())?;
    let mut functions = BTreeMap::new();
    for stmt in body {
        if let Stmt::FunctionDef(f) = stmt {
            let name = f.name.as_str();
            if public.includes(name)
                && public.remains_function(name)
                && functions.insert(name, f).is_some()
            {
                return Err(format!(
                    "Multiple definitions of {name}. Choose an unambiguous source."
                ));
            }
        }
    }
    let mut imported = sibling_fields(path, body, files, catalog.as_deref_mut());
    let names = Names::collect(body);
    let import = direct_import(body);
    if let Some(at) = import {
        for (alias, fields) in library::collect(body, &names, at) {
            if public.includes(alias.id.as_str()) {
                if let Some(catalog) = &mut catalog {
                    catalog.bound_form(&path.to_string_lossy(), alias.id.as_str(), span(alias));
                }
                imported.insert(alias.id.as_str(), fields);
            }
        }
    }
    let import = import
        .filter(|_| BindingChanges::stable(body, functions.keys().chain(imported.keys()).copied()));
    if let Some(catalog) = &mut catalog {
        if names.dynamic {
            return Ok(Vec::new());
        }
        for function in functions.values() {
            catalog.record(&path.to_string_lossy(), function);
        }
    }
    let hints = aliases::collect(body, &public, &mut None);
    // A long Literal definition may be shared by many table placements.
    let local = functions
        .iter()
        .map(|(&id, &f)| (id, (f, OnceCell::new())))
        .collect();
    let local_path = path.to_str().filter(|s| {
        !s.contains([':', '\\']) && !s.split('/').any(|p| matches!(p, "" | "." | ".."))
    });
    let mut base = Scope {
        body,
        local_path,
        hints: &hints,
        functions: &local,
        names: &names,
        imported: &imported,
        locals: BTreeMap::new(),
        sections: None,
        guarded: false,
    };
    if let Some((index, kind)) = sections {
        if import.is_some() && names.unique("hug") {
            sections::collect(
                index,
                text,
                body,
                &base,
                catalog
                    .as_deref()
                    .filter(|_| kind != sections::ScopeKind::Display),
                kind,
            );
        }
        base.sections = Some(index);
    }
    let ui = super::surfaces::ui_import(body).filter(|_| names.unique("ui"));
    let mut pages = Vec::new();
    for (&name, &function) in &functions {
        for decorator in &function.decorator_list {
            let Expr::Call(call) = &decorator.expression else {
                continue;
            };
            let imported_hug = import.is_some_and(|at| at < call.start().to_usize());
            let component = !names.dynamic
                && super::surfaces::component_page(
                    call,
                    ui.is_some_and(|i| body[i].end() < call.start()),
                    imported_hug,
                );
            if !component && checks::member(call) != Some("page") {
                continue;
            }
            // Keep the view source-owned. Never offer a form edit on its state parameter.
            let trusted_spelling = !component && imported_hug;
            let args = &call.arguments;
            let value = args.find_argument_value("path", 0);
            let route = value.and_then(literal);
            let explicit = args.find_keyword("title");
            let title = explicit.and_then(|kw| literal(&kw.value));
            let route_span = value
                .filter(|_| {
                    trusted_spelling
                        && route.is_some()
                        && names.unique(name)
                        && function.type_params.is_none()
                        && function.decorator_list.len() == 1
                        && args.args.len() <= 1
                        && (args.args.is_empty() || args.find_keyword("path").is_none())
                        && args.keywords.iter().all(|kw| {
                            matches!(
                                kw.arg.as_deref(),
                                Some("path" | "provide" | "template" | "title")
                            )
                        })
                })
                .map(span);
            let mut scope = Scope {
                sections: base.sections.filter(|_| route_span.is_some()),
                locals: BTreeMap::new(),
                ..base
            };
            let root = if component
                && names.unique(name)
                && function.decorator_list.len() == 1
                && function.parameters.len() == 1
                && args.find_keyword("state").is_some()
                && args
                    .keywords
                    .iter()
                    .all(|kw| matches!(kw.arg.as_deref(), Some("state" | "path" | "fallback")))
                && ui.is_some_and(|i| body[i].end() < call.start())
            {
                match function.body.as_slice() {
                    [Stmt::Return(r)] => r
                        .value
                        .as_deref()
                        .and_then(|value| component_outline(value, 0)),
                    _ => None,
                }
            } else if (catalog.is_none() || base.sections.is_some())
                && trusted_spelling
                && function.decorator_list.len() == 1
                && args.args.len() + args.keywords.len() == 1 + usize::from(title.is_some())
                && route.is_some()
                && function.parameters.is_empty()
            {
                scope.layout(function)
            } else {
                None
            }
            .unwrap_or_else(|| LayoutNode::opaque(function));
            let page = PageLayout {
                component_version: component.then_some(1),
                name: name.into(),
                line: 1 + text[..function.name.start().to_usize()]
                    .replace("\r\n", "\n")
                    .matches(['\r', '\n'])
                    .count(),
                route,
                title,
                route_span,
                root,
            };
            if let Some(out) = numeric.as_deref_mut() {
                if let ([arg], Some(parameter)) = (
                    function.parameters.args.as_slice(),
                    page.route.as_deref().and_then(final_parameter),
                ) {
                    if page.route_span.is_some()
                        && !function.is_async
                        && !name.starts_with('_')
                        && names.unique("hug")
                        && names.unbound("int")
                        && function.parameters.len() == 1
                        && arg.name().as_str() == parameter
                        && parameter != "hug"
                        && !functions.contains_key(parameter)
                        && !imported.contains_key(parameter)
                        && arg.default.is_none()
                        && matches!(arg.parameter.annotation(), Some(Expr::Name(n)) if n.id == "int")
                        && args.args.len() + args.keywords.len() == 1
                    {
                        let mut layout = page.clone();
                        layout.root = scope
                            .layout(function)
                            .unwrap_or_else(|| LayoutNode::opaque(function));
                        out.push(NumericPage {
                            layout,
                            parameter: parameter.into(),
                        });
                    }
                }
            }
            // Guarded factories have opaque roots here. Resolve controls only
            // through the existing provider proof, never through plain layout.
            if let Some(catalog) = catalog
                .as_deref_mut()
                .filter(|_| args.find_keyword("provide").is_some())
            {
                if let Some(page) = catalog.guarded(page.clone(), &mut scope, function, call, body)
                {
                    catalog.pages.push(page);
                }
            }
            if catalog.is_none() || base.sections.is_some() {
                pages.push(page);
            }
            break;
        }
    }
    pages.sort_by_key(|p| p.line);
    Ok(pages)
}

// A static outline, never a preview of bound data. In particular, never
// traverse a callback, style, computed expression or extension argument.
fn component_outline(expr: &Expr, depth: usize) -> Option<LayoutNode> {
    if depth > 32 {
        return None;
    }
    let Expr::Call(call) = expr else {
        return None;
    };
    let ("ui", kind) = super::surfaces::receiver(call)? else {
        return None;
    };
    // Keep linked displays read-only. Only literal public placement keys
    // belong in the outline, never the reader or its arguments.
    if kind == "display" {
        if let Some(link) = call.arguments.find_keyword("refresh_on") {
            let key = &call.arguments.find_keyword("key")?.value;
            let sources = match &link.value {
                Expr::Tuple(t) => t.elts.iter().map(literal).collect::<Option<Vec<_>>>()?,
                value => vec![literal(value)?],
            };
            let mut node = LayoutNode::opaque(expr);
            for (name, value, at) in [
                ("preview_kind", "display".into(), &*call.func),
                ("key", literal(key)?, key),
                (
                    "refresh_on",
                    serde_json::to_string(&sources).ok()?,
                    &link.value,
                ),
            ] {
                node.properties.insert(
                    name.into(),
                    LayoutProperty {
                        span: span(at),
                        value,
                    },
                );
            }
            return Some(node);
        }
    }
    // A preview may show where a control belongs without making its
    // arguments editable. Never traverse the bound action or widget props.
    if matches!(kind, "button" | "clock" | "custom" | "grid") {
        let mut node = LayoutNode::opaque(expr);
        node.properties.insert(
            "preview_kind".into(),
            LayoutProperty {
                span: span(&*call.func),
                value: kind.into(),
            },
        );
        if kind == "grid" {
            for child in &call.arguments.args {
                node.children.push(
                    component_outline(child, depth + 1)
                        .unwrap_or_else(|| LayoutNode::opaque(child)),
                );
            }
        }
        return Some(node);
    }
    if call
        .arguments
        .keywords
        .iter()
        .any(|k| !matches!(k.arg.as_deref(), Some("key" | "style")))
    {
        return None;
    }
    let mut node = LayoutNode::opaque(expr);
    match kind {
        "row" | "column" => {
            node.kind = kind.into();
            for child in &call.arguments.args {
                if matches!(child, Expr::Starred(_)) {
                    return None;
                }
                node.children.push(
                    component_outline(child, depth + 1)
                        .unwrap_or_else(|| LayoutNode::opaque(child)),
                );
            }
        }
        "display" => {
            let [value] = call.arguments.args.as_slice() else {
                return None;
            };
            node.kind = "text".into();
            node.properties.insert(
                "text".into(),
                LayoutProperty {
                    span: span(value),
                    value: literal(value)?,
                },
            );
        }
        _ => return None,
    }
    Some(node)
}

// Copy public field names. The optional actor catalog keeps provider
// identifiers separately, qualified by their own source path.
struct ControlFields {
    source: Option<Arc<str>>,
    library_target: Option<String>,
    standalone_only: bool,
    form: Arc<[StaticField]>,
    success: BTreeSet<String>,
    filters: Arc<[StaticField]>,
}

type LocalFields<'a> = BTreeMap<&'a str, (&'a StmtFunctionDef, OnceCell<Option<ControlFields>>)>;

fn control_fields(source: Option<&str>, inputs: Vec<StaticField>) -> ControlFields {
    let mut standalone_only = false;
    let mut fields = Vec::new();
    let mut controls = BTreeSet::new();
    let mut filters = Vec::new();
    for field in inputs {
        standalone_only |= field.has_file_hint();
        if field.control.is_some() {
            controls.insert(field.name.clone());
        }

        if field.table_filter() {
            filters.push(field.clone());
        }
        fields.push(field);
    }
    ControlFields {
        source: source.map(Arc::from),
        library_target: None,
        standalone_only,
        form: fields.into(),
        success: controls,
        filters: filters.into(),
    }
}

fn sibling_fields<'a>(
    path: &Path,
    body: &'a [Stmt],
    files: &BTreeMap<String, String>,
    mut catalog: Option<&mut actor::Catalog>,
) -> BTreeMap<&'a str, ControlFields> {
    let mut fields = BTreeMap::new();
    let Some(name) = path.to_str() else {
        return fields;
    };
    let name = name.replace('\\', "/");
    if files.is_empty()
        || name.contains(':')
        || name.split('/').any(|p| matches!(p, "" | "." | ".."))
    {
        return fields;
    }
    let dir = name
        .rsplit_once('/')
        .map_or(String::new(), |(dir, _)| format!("{dir}/"));
    if files.contains_key(&format!("{dir}__init__.py")) {
        return fields;
    }
    let bindings = Names::collect(body);
    if bindings.dynamic {
        return fields;
    }
    let mut wanted = BTreeMap::<_, BTreeSet<_>>::new();
    for stmt in body {
        let Stmt::ImportFrom(import) = stmt else {
            continue;
        };
        let Some(module) = import.module.as_ref() else {
            continue;
        };
        if import.level != 0 || module.contains('.') || module.starts_with('_') || module == "hug" {
            continue;
        }
        for alias in &import.names {
            let id = alias.name.as_str();
            if alias.asname.is_none() && !id.starts_with('_') && bindings.unique(id) {
                wanted.entry(module.as_str()).or_default().insert(id);
            }
        }
    }
    let mut remaining = 16 * 1024 * 1024;
    for (module, targets) in wanted.into_iter().take(64) {
        let sibling = format!("{dir}{module}.py");
        let Some(source) = files.get(&sibling) else {
            continue;
        };
        let ambiguous = origin::ambiguous_in(files, &dir, module);
        if sibling == name
            || (catalog.is_some() && ambiguous)
            || source.len() > remaining
            || files.contains_key(&format!("{dir}{module}/__init__.py"))
        {
            continue;
        }
        remaining -= source.len();
        if !utf8(source) {
            continue;
        }
        let Ok((parsed, _)) = parse_source(Path::new(&sibling), source) else {
            continue;
        };
        let body = &parsed.syntax().body;
        let Ok(public) = exports::read(body) else {
            continue;
        };
        let names = Names::collect(body);
        if names.dynamic
            || (catalog.is_some()
                && body
                    .iter()
                    .any(|s| matches!(s, Stmt::ImportFrom(i) if i.level != 0)))
            || !BindingChanges::stable(body, targets.iter().copied())
        {
            continue;
        }
        let hints = aliases::collect(body, &public, &mut None);
        let source_path = (!ambiguous).then_some(sibling.as_str());
        for stmt in body {
            let Stmt::FunctionDef(f) = stmt else { continue };
            let Some(&id) = targets.get(f.name.as_str()) else {
                continue;
            };
            if public.includes(id)
                && public.remains_function(id)
                && names.unique(id)
                && f.decorator_list.is_empty()
                && f.parameters.vararg.is_none()
                && f.parameters.kwarg.is_none()
            {
                if let Some(catalog) = &mut catalog {
                    catalog.record(&sibling, f);
                }
                fields.insert(
                    id,
                    control_fields(source_path, signature_with_aliases(f, &hints).1),
                );
            }
        }
    }
    fields
}

/// Check syntactic binding evidence only. Arbitrary Python effects remain unknown.
pub fn stable_binding(text: &str, name: &str) -> bool {
    let Ok(parsed) = ruff_python_parser::parse_module(text) else {
        return false;
    };
    let body = &parsed.syntax().body;
    let names = Names::collect(body);
    !names.dynamic && names.unique(name) && BindingChanges::stable(body, std::iter::once(name))
}

// Even an otherwise opaque expression can change what a later literal
// refers to. Decline the module on visible writes to these identities.
// This is source evidence only. Arbitrary Python effects remain unknown.
pub(super) struct BindingChanges<'a> {
    names: BTreeSet<&'a str>,
    uncertain: bool,
    in_page: bool,
}

impl<'a> BindingChanges<'a> {
    pub(super) fn stable(body: &'a [Stmt], names: impl Iterator<Item = &'a str>) -> bool {
        let mut changes = Self {
            names: names.chain(["hug"]).collect(),
            uncertain: false,
            in_page: false,
        };
        changes.collect_aliases(body);
        changes.visit_body(body);
        !changes.uncertain
    }

    // A helper can mutate a module alias declared after its own definition.
    // Follow only direct assignments and imports, never infer call results.
    fn collect_aliases(&mut self, body: &'a [Stmt]) -> Vec<&'a str> {
        let mut added = Vec::new();
        let mut track = |names: &mut BTreeSet<&'a str>, name: &'a str| {
            if names.insert(name) {
                added.push(name);
            }
        };
        for stmt in body {
            match stmt {
                Stmt::Import(i) => {
                    for alias in &i.names {
                        if alias.name.as_str() == "hug" {
                            if let Some(name) = &alias.asname {
                                track(&mut self.names, name.as_str());
                            }
                        }
                    }
                }
                Stmt::Assign(a) if self.target(&a.value) => {
                    for target in &a.targets {
                        if let Expr::Name(name) = target {
                            track(&mut self.names, name.id.as_str());
                        }
                    }
                }
                Stmt::AnnAssign(a) if a.value.as_deref().is_some_and(|v| self.target(v)) => {
                    if let Expr::Name(name) = a.target.as_ref() {
                        track(&mut self.names, name.id.as_str());
                    }
                }
                _ => {}
            }
        }
        added
    }

    fn target(&self, expr: &Expr) -> bool {
        matches!(expr, Expr::Name(n) if self.names.contains(n.id.as_str()))
    }
}

impl<'a> Visitor<'a> for BindingChanges<'a> {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        let previous = self.in_page;
        let mut local = Vec::new();
        match stmt {
            Stmt::FunctionDef(f) => {
                local = self.collect_aliases(&f.body);
                self.in_page |= f.decorator_list.iter().any(
                    |d| matches!(&d.expression, Expr::Call(c) if checks::member(c) == Some("page")),
                );
            }
            Stmt::Global(g)
                if g.names
                    .iter()
                    .any(|name| self.names.contains(name.as_str())) =>
            {
                self.uncertain = true;
            }
            _ => {}
        }
        visitor::walk_stmt(self, stmt);
        for name in local {
            self.names.remove(name);
        }
        self.in_page = previous;
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        self.uncertain |= match expr {
            // A local assignment expression can also hide a named control.
            Expr::Named(n) => self.in_page || self.target(&n.target),
            Expr::Attribute(a) => a.ctx != ExprContext::Load && self.target(&a.value),
            Expr::Call(c) => {
                let name = match c.func.as_ref() {
                    Expr::Name(n) => n.id.as_str(),
                    Expr::Attribute(a) => a.attr.as_str(),
                    _ => "",
                };
                match name {
                    "exec" | "globals" => true,
                    "setattr" | "delattr" => {
                        c.arguments.args.first().is_some_and(|a| self.target(a))
                    }
                    _ => false,
                }
            }
            _ => false,
        };
        if !self.uncertain {
            visitor::walk_expr(self, expr);
        }
    }
}

// Keep the first editing surface narrow. A second binding, a conditional
// declaration or a monkey-patched component can invalidate the spelling.
fn direct_import(body: &[Stmt]) -> Option<usize> {
    let mut found = None;
    for stmt in body {
        match stmt {
            Stmt::Import(i) => {
                for alias in &i.names {
                    let name = alias.asname.as_ref().map_or_else(
                        || alias.name.split('.').next().unwrap_or(""),
                        |n| n.as_str(),
                    );
                    if name == "hug" {
                        if found.is_some() || alias.name.as_str() != "hug" {
                            return None;
                        }
                        found = Some(stmt.start().to_usize());
                    }
                }
            }
            Stmt::ImportFrom(i)
                if i.names.iter().all(|a| {
                    !matches!(a.asname.as_ref().unwrap_or(&a.name).as_str(), "hug" | "*")
                }) => {}
            Stmt::FunctionDef(f) if f.name.as_str() != "hug" => {}
            Stmt::ClassDef(c) if c.name.as_str() != "hug" => {}
            Stmt::Assign(a)
                if a.targets
                    .iter()
                    .all(|e| matches!(e,Expr::Name(n) if n.id!="hug")) => {}
            Stmt::AnnAssign(a) if matches!(&*a.target,Expr::Name(n) if n.id!="hug") => {}
            Stmt::Expr(_) | Stmt::Raise(_) | Stmt::Pass(_) => {}
            _ => return None,
        }
    }
    found
}

fn literal(expr: &Expr) -> Option<String> {
    match expr {
        Expr::StringLiteral(s) if !s.value.is_implicit_concatenated() => Some(s.value.to_string()),
        _ => None,
    }
}

struct Scope<'a> {
    body: &'a [Stmt],
    guarded: bool,
    local_path: Option<&'a str>,
    hints: &'a aliases::Aliases<'a>,
    names: &'a Names<'a>,
    functions: &'a LocalFields<'a>,
    imported: &'a BTreeMap<&'a str, ControlFields>,
    locals: BTreeMap<String, LayoutNode>,
    sections: Option<&'a BTreeMap<String, Section>>,
}

impl Scope<'_> {
    fn layout(&mut self, function: &StmtFunctionDef) -> Option<LayoutNode> {
        let (last, prefix) = function.body.split_last()?;
        for (index, stmt) in prefix.iter().enumerate() {
            if index == 0 && matches!(stmt,Stmt::Expr(s) if literal(&s.value).is_some()) {
                continue;
            }
            let Stmt::Assign(a) = stmt else { return None };
            let [Expr::Name(name)] = a.targets.as_slice() else {
                return None;
            };
            let key = name.id.as_str();
            if key.starts_with('_')
                || key == "hug"
                || self.functions.contains_key(key)
                || self.imported.contains_key(key)
                || self.locals.contains_key(key)
            {
                return None;
            }
            let mut node = self.node(&a.value, 0)?;
            if !matches!(node.kind.as_str(), "form" | "table") || node.reference.is_some() {
                return None;
            }
            node.binding = Some(key.into());
            self.locals.insert(key.into(), node);
        }
        let Stmt::Return(ret) = last else { return None };
        let root = self.node(ret.value.as_deref()?, 0)?;
        let mut seen = BTreeSet::new();
        let mut nodes = vec![&root];
        while let Some(node) = nodes.pop() {
            if let Some(binding) = &node.binding {
                if !seen.insert(binding) {
                    return None;
                }
            }
            nodes.extend(&node.children);
        }
        (seen.len() == self.locals.len()).then_some(root)
    }

    fn node(&self, expr: &Expr, depth: usize) -> Option<LayoutNode> {
        self.display_node(expr, depth, &[])
    }

    fn display_node(&self, expr: &Expr, depth: usize, parameters: &[String]) -> Option<LayoutNode> {
        if depth > 32 {
            return None;
        }
        if let Expr::Name(name) = expr {
            let mut node = self.locals.get(name.id.as_str())?.clone();
            node.reference = Some(span(expr));
            return Some(node);
        }
        let Expr::Call(call) = expr else { return None };
        if depth > 0 && matches!(call.func.as_ref(), Expr::Name(_)) {
            return sections::reference(self.sections?, call);
        }
        let kind = checks::member(call)?;
        let mut node = LayoutNode::opaque(expr);
        node.kind = kind.into();
        node.arguments = Some(span(&call.arguments));
        let args = call.arguments.args.as_slice();
        match kind {
            "row" | "column" => {
                if args.iter().any(|arg| matches!(arg, Expr::Starred(_))) {
                    return None;
                }
                for child in args {
                    if let Some(known) = self.display_node(child, depth + 1, parameters) {
                        node.children.push(known);
                    } else {
                        // Opaque code may use the same control a second time.
                        // A recognized table's form.success link is handled above.
                        if any_over_expr(
                            child,
                            |e| matches!(e, Expr::Name(n) if self.locals.contains_key(n.id.as_str())),
                        ) {
                            return None;
                        }
                        node.children.push(LayoutNode::opaque(child));
                    }
                }
            }
            "heading" | "text" => {
                let [value] = args else { return None };
                if self.guarded && kind == "text" && rows::actor_text(value) {
                    node.kind = "actor_text".into();
                    return call.arguments.keywords.is_empty().then_some(node);
                }
                let (key, text) = match value {
                    Expr::Name(n) if parameters.iter().any(|p| p == n.id.as_str()) => {
                        ("parameter", n.id.to_string())
                    }
                    _ => ("text", literal(value)?),
                };
                node.properties.insert(
                    key.into(),
                    LayoutProperty {
                        span: span(value),
                        value: text,
                    },
                );
            }
            "image" => {
                let [path] = args else { return None };
                let value = literal(path)?;
                if !hug_core::route::image_path(&value) || call.arguments.keywords.len() != 1 {
                    return None;
                }
                node.properties.insert(
                    "path".into(),
                    LayoutProperty {
                        span: span(path),
                        value,
                    },
                );
            }
            "link" => {
                let [label, path] = args else { return None };
                let text = literal(label)?;
                let destination = literal(path)?;
                if !crate::valid_link_label(&text) || !crate::literal_route(&destination) {
                    return None;
                }
                // target is reserved for callables and implicit placement keys.
                for (key, expr, value) in [("label", label, text), ("path", path, destination)] {
                    node.properties.insert(
                        key.into(),
                        LayoutProperty {
                            span: span(expr),
                            value,
                        },
                    );
                }
            }
            "form" | "table" => {
                let [Expr::Name(target)] = args else {
                    return None;
                };
                // A later definition may mask an otherwise valid import.
                if !self.names.unique(target.id.as_str()) {
                    return None;
                }
                node.target = Some(target.id.to_string());
                let fields =
                    if let Some((function, fields)) = self.functions.get(target.id.as_str()) {
                        let plain = rows::plain_or_constrained(function);
                        if !plain && kind != "form" {
                            return None;
                        }
                        fields
                            .get_or_init(|| {
                                let mut inputs = signature_with_aliases(function, self.hints).1;
                                if !plain {
                                    if !function.decorator_list.iter().all(|d| {
                                        matches!(
                                            d.expression.as_call_expr().and_then(checks::member),
                                            Some("inject" | "managed")
                                        )
                                    }) {
                                        return None;
                                    }
                                    let review = super::composition::expand(
                                        function,
                                        self.body,
                                        self.hints,
                                        &mut inputs,
                                    )?;
                                    if review.unresolved.is_some() {
                                        return None;
                                    }
                                }
                                Some(control_fields(self.local_path, inputs))
                            })
                            .as_ref()?
                    } else {
                        self.imported.get(target.id.as_str())?
                    };
                if fields.standalone_only || kind == "table" && fields.library_target.is_some() {
                    return None;
                }
                if kind == "form" {
                    node.form_source.clone_from(&fields.source);
                    node.library_target.clone_from(&fields.library_target);
                    node.inputs = Arc::clone(&fields.form);
                    node.fields = fields.form.iter().map(|f| f.name.clone()).collect();
                    node.success_fields.clone_from(&fields.success);
                } else {
                    node.inputs = Arc::clone(&fields.filters);
                }
            }
            _ => return None,
        }
        self.properties(call, &mut node)?;
        Some(node)
    }

    fn properties(&self, call: &ExprCall, node: &mut LayoutNode) -> Option<()> {
        for keyword in &call.arguments.keywords {
            let name = keyword.arg.as_ref()?.as_str();
            let expr = &keyword.value;
            let value = match (node.kind.as_str(), name) {
                ("heading", "level") | ("table", "page_size" | "refresh_every") => {
                    let Expr::NumberLiteral(n) = expr else {
                        return None;
                    };
                    let ruff_python_ast::Number::Int(i) = &n.value else {
                        return None;
                    };
                    i.to_string()
                }
                ("image", "alt") => {
                    let alt = literal(expr)?;
                    if !alt.is_empty() && !crate::valid_link_label(&alt) {
                        return None;
                    }
                    alt
                }
                ("form", "button") | ("column" | "row" | "table" | "form", "key") => literal(expr)?,
                ("table", "refresh_on" | "invalidate_on") => self.events(expr)?,
                ("table", "notify_peers") if peer_name(expr) => {
                    "Notify a named audience of changes only".into()
                }
                ("table", "edit") => continue,
                ("table", "columns" | "filters") | ("form", "clear_on_success") => {
                    let items = match expr {
                        Expr::List(items) => items.elts.as_slice(),
                        Expr::Tuple(items) => items.elts.as_slice(),
                        _ => return None,
                    };
                    let names = items.iter().map(literal).collect::<Option<Vec<_>>>()?;
                    if names
                        .iter()
                        .any(|s| s.split('.').any(|p| p.is_empty() || p.starts_with('_')))
                    {
                        return None;
                    }
                    if name == "columns" {
                        node.fields = names;
                        continue;
                    }
                    let mut seen = std::collections::BTreeSet::new();
                    if names.iter().any(|s| {
                        !seen.insert(s)
                            || if name == "filters" {
                                !node
                                    .available_filters()
                                    .iter()
                                    .any(|field| field.name == *s)
                            } else {
                                !node.fields.contains(s)
                            }
                    }) {
                        return None;
                    }
                    names.join(", ")
                }
                ("form", "destructive") => {
                    let Expr::BooleanLiteral(flag) = expr else {
                        return None;
                    };
                    if flag.value {
                        let button = literal(&call.arguments.find_keyword("button")?.value)?;
                        if button.trim().is_empty()
                            || call.arguments.find_keyword("navigate_on_success").is_some()
                        {
                            return None;
                        }
                    }
                    flag.value.to_string()
                }
                ("form", "navigate_on_success") => {
                    let route = literal(expr)?;
                    if !crate::literal_route(&route)
                        || call.arguments.find_keyword("focus_on_success").is_some()
                    {
                        return None;
                    }
                    route
                }
                ("form", "focus_on_success") => {
                    let field = literal(expr)?;
                    if !node.fields.contains(&field) {
                        return None;
                    }
                    field
                }
                _ => return None,
            };
            node.properties.insert(
                name.into(),
                LayoutProperty {
                    span: span(expr),
                    value,
                },
            );
        }
        if let Some(kw) = call.arguments.find_keyword("edit") {
            node.row_edit = Some(self.row_edit(&kw.value, node)?);
        }
        Some(())
    }
}

pub(super) fn peer_name(value: &Expr) -> bool {
    let Expr::StringLiteral(text) = value else {
        return false;
    };
    let name = text.value.to_str();
    (1..=64).contains(&name.len())
        && name
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-'))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(text: &str) -> PageLayout {
        let mut found = pages_from_text(Path::new("app.py"), text).unwrap();
        assert_eq!(found.len(), 1);
        found.pop().unwrap()
    }

    #[test]
    fn board_keeps_reference_and_definition_independent() {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../examples/board/board.py");
        let text = std::fs::read_to_string(&path).unwrap();
        let page = pages(&path).unwrap().remove(0);
        assert_eq!(page.name, "home");
        assert_eq!(page.route.as_deref(), Some("/"));
        let slice = |s: ByteSpan| &text[s.start..s.end];
        assert_eq!(page.root.kind, "column");
        let [title, form, table] = &page.root.children[..] else {
            panic!("expected board controls")
        };
        assert_eq!(slice(title.span), r#"hug.heading("Post board")"#);
        assert_eq!(slice(title.arguments.unwrap()), r#"("Post board")"#);
        assert_eq!(slice(title.properties["text"].span), r#""Post board""#);
        assert_eq!(slice(form.reference.unwrap()), "composer");
        assert!(slice(form.span).starts_with("hug.form("));
        assert_eq!(form.target.as_deref(), Some("create_post"));
        assert_eq!(form.fields, ["email", "text"]);
        assert_eq!(form.properties["clear_on_success"].value, "text");
        assert_eq!(
            slice(form.properties["clear_on_success"].span),
            r#"["text"]"#
        );
        assert_eq!(form.properties["focus_on_success"].value, "text");
        assert_eq!(slice(form.properties["focus_on_success"].span), r#""text""#);
        assert_eq!(table.properties["refresh_on"].value, "composer.success");
        assert_eq!(table.fields, ["created", "text"]);
        assert_eq!(table.properties["page_size"].value, "20");
    }

    #[test]
    fn form_controls_preserve_verified_choices_and_nullability_without_publishing_defaults() {
        let page = read(
            r#"import hug
from typing import Literal
def save(note: str | None, tool: Literal["Book", "Bike"]="Bike", code: str="internal", *, _actor=None): pass
@hug.page("/")
def home(): return hug.form(save)
"#,
        );
        let fields = page.root.form_fields();
        assert_eq!(fields.len(), 3);
        assert!(fields[0].nullable());
        assert_eq!(fields[1].choices, ["Book", "Bike"]);
        assert_eq!(fields[1].default_choice, Some(1));
        assert!(fields[2].default.is_none());
        assert!(page.root.available_filters().is_empty());
        let json = serde_json::to_string(&page).unwrap();
        for secret in ["internal", "Bike", "_actor"] {
            assert!(!json.contains(secret));
        }
    }

    #[test]
    fn visible_fields_need_a_known_control_before_suggesting_a_reset() {
        let actions = r#"from typing import Literal
Tool = Literal["Tile cutter", "Bike pump"]
def save(tool: Tool, note: str, data: Unknown, qty=1, _hidden=0): pass
"#;
        let page = "@hug.page('/')\ndef home(): return hug.form(save, focus_on_success='data')";
        let imported = format!("import hug\nfrom actions import save\n{page}");
        let mut files = BTreeMap::from([("actions.py".into(), actions.to_owned())]);
        let project = |files: &BTreeMap<String, String>| {
            pages_in_workspace(Path::new("app.py"), &imported, files)
                .unwrap()
                .remove(0)
                .root
        };
        for node in [
            read(&format!("import hug\n{actions}\n{page}")).root,
            project(&files),
        ] {
            assert_eq!(node.fields, ["tool", "note", "data", "qty"]);
            assert_eq!(node.form_fields()[0].choices, ["Tile cutter", "Bike pump"]);
            assert!(node.form_fields()[2].control.is_none());
            assert_eq!(node.properties["focus_on_success"].value, "data");
            for name in ["tool", "note", "qty"] {
                assert!(node.accepts_success_field(name), "{name}");
            }
            for name in ["data", "_hidden", "data.value"] {
                assert!(!node.accepts_success_field(name), "{name}");
            }
            let json = serde_json::to_string(&node).unwrap();
            assert!(!json.contains("success_fields"));
            assert!(!json.contains("Bike pump"));
        }
        files.insert(
            "actions.py".into(),
            actions.replace("tool: Tool", "tool: Loan"),
        );
        assert!(!project(&files).accepts_success_field("tool"));
    }

    #[test]
    fn success_properties_require_known_public_fields() {
        let form = |options: &str| {
            read(&format!(
            "import hug\ndef save(a, b, _hidden): pass\n@hug.page('/')\ndef home(): return hug.form(save, {options})"
        )).root
        };
        let removal = form("button='Remove', destructive=True");
        assert_eq!(removal.properties["destructive"].value, "true");
        for invalid in [
            "destructive=True",
            "button=' ', destructive=True",
            "button='Remove', destructive=unknown()",
            "button='Remove', destructive=True, navigate_on_success='/'",
        ] {
            assert_eq!(form(invalid).kind, "opaque");
        }
        let node = form("clear_on_success=('b', 'a'), focus_on_success='a'");
        assert_eq!(node.properties["clear_on_success"].value, "b, a");
        for options in [
            "clear_on_success=['a', '_hidden']",
            "clear_on_success=['a', 'a']",
            "clear_on_success=['missing']",
            "focus_on_success='_hidden'",
            "focus_on_success='missing'",
            "focus_on_success=field()",
        ] {
            let node = form(options);
            assert_eq!(node.kind, "opaque", "{options}");
            assert!(node.properties.is_empty());
            assert!(node.fields.is_empty());
        }
    }

    #[test]
    fn unicode_and_crlf_offsets_address_exact_source() {
        let text="import hug\r\n# 🏡\r\n@hug.page('/demo')\r\ndef home():\r\n    return hug.row(hug.heading('Ü', level=2), hug.text('Olá'))\r\n";
        let page = read(text);
        assert_eq!(page.line, 4);
        let title = &page.root.children[0];
        assert_eq!(title.properties["level"].value, "2");
        let text_span = page.root.children[1].properties["text"].span;
        assert_eq!(&text[text_span.start..text_span.end], "'Olá'");
    }

    #[test]
    fn images_record_literal_paths_and_explicit_alt_without_reading_assets() {
        let source = "import hug\r\n# 📸\r\n@hug.page('/')\r\ndef home(): return hug.row(hug.image('/assets/desk.PNG', alt=\"Départ\"), hug.image('/art/a.webp', alt=''))";
        let root = read(source).root;
        let first = &root.children[0];
        assert_eq!(first.kind, "image");
        assert!(first.target.is_none() && first.fields.is_empty());
        for (key, text, token) in [
            ("path", "/assets/desk.PNG", "'/assets/desk.PNG'"),
            ("alt", "Départ", "\"Départ\""),
        ] {
            let property = &first.properties[key];
            assert_eq!(property.value, text);
            assert_eq!(&source[property.span.start..property.span.end], token);
        }
        assert_eq!(root.children[1].properties["alt"].value, "");
    }

    #[test]
    fn images_with_unresolved_paths_or_missing_accessibility_intent_are_opaque() {
        for args in [
            "'/assets/file.png'",
            "'/assets/file.png', 'a'",
            "'/assets/file.png', alt=' '",
            "'/assets/file.png', alt='\\n'",
            "'/assets/file.png', alt=description",
            "'/assets/file.png', alt='a', key='k'",
            "'/assets/file.png', **opts",
            "source(), alt='a'",
            "'/assets/' 'file.png', alt='a'",
            "'/assets/a.svg', alt='a'",
            "'/assets/.secret.png', alt='a'",
            "'/assets/%61.png', alt='a'",
            "'https://elsewhere/a.png', alt='a'",
        ] {
            let source =
                format!("import hug\n@hug.page('/')\ndef home(): return hug.image({args})");
            let root = read(&source).root;
            assert_eq!(root.kind, "opaque", "{args}");
            assert!(root.properties.is_empty());
        }
    }

    #[test]
    fn local_links_keep_utf8_literal_spans_without_claiming_a_callable() {
        let text = "import hug\r\n# 🏡\r\n@hug.page('/')\r\ndef home():\r\n    return hug.row(hug.text('Intro'), hug.link('Café & tea', \"/shop/\"))\r\n";
        let page = read(text);
        let link = &page.root.children[1];
        let slice = |s: ByteSpan| &text[s.start..s.end];
        assert_eq!(link.kind, "link");
        assert_eq!(slice(link.span), "hug.link('Café & tea', \"/shop/\")");
        assert_eq!(slice(link.arguments.unwrap()), "('Café & tea', \"/shop/\")");
        assert_eq!(link.properties.len(), 2);
        assert_eq!(link.properties["label"].value, "Café & tea");
        assert_eq!(slice(link.properties["label"].span), "'Café & tea'");
        assert_eq!(link.properties["path"].value, "/shop/");
        assert_eq!(slice(link.properties["path"].span), "\"/shop/\"");
        assert!(link.target.is_none() && link.binding.is_none() && link.reference.is_none());
        assert!(link.fields.is_empty() && link.children.is_empty());
    }

    #[test]
    fn local_link_requires_two_complete_literals() {
        for args in [
            "'', '/'",
            "'   ', '/'",
            r"'Next\npage', '/'",
            r"'Next\u202epage', '/'",
            "label, '/'",
            "'Books', destination",
            "'History', book, book_id=7",
            "'Books', f'/books/{item}'",
            "'Books', '/books/{item}'",
            "'Books', '/x' '/y'",
            "'Books', 'relative'",
            "'Books', '//example.org'",
            "'Books', 'https://example.org'",
            "'Books', '/a/../b'",
            "'Books', '/x?next=/'",
            "'Books', '/x#anchor'",
            "'Books', '/%2f'",
            "'Books', '/' , key='link'",
            "'Books', path='/'",
            "'Books', '/', **options",
            "'Books', '/', True",
            "*values",
        ] {
            let page = read(&format!(
                "import hug\n@hug.page('/')\ndef home(): return hug.column(hug.text('Intro'), hug.link({args}))"
            ));
            let link = &page.root.children[1];
            assert_eq!(link.kind, "opaque", "{args}");
            assert!(link.properties.is_empty() && link.arguments.is_none());
            assert_eq!(page.root.children[0].kind, "text");
        }
    }

    #[test]
    fn guarded_link_is_not_an_action_or_a_reader() {
        let text = r#"import hug
def identify(request) -> str: raise PermissionError
@hug.page("/account", provide={"_actor": identify})
def account(*, _actor):
    return hug.link("About", "/about")
"#;
        let inspect = |source: &str| {
            pages_with_actor_in_workspace(Path::new("app.py"), source, &BTreeMap::new()).unwrap()
        };
        assert_eq!(read(text).root.kind, "opaque");
        let guarded = inspect(text);
        assert_eq!(guarded.len(), 1);
        assert_eq!(guarded[0].layout.root.kind, "link");
        assert_eq!(guarded[0].actor.name, "identify");
        assert!(guarded[0].controls.is_empty());
        assert!(inspect(&text.replace("\"/about\"", "url_for(_actor)")).is_empty());
    }

    #[test]
    fn reusable_media_keeps_literal_intent_and_rejects_dynamic_children() {
        let text = r#"import hug
def menu(*, title: str):
    return hug.column(hug.heading(title), hug.row(hug.image('/assets/map.png', alt='Map'), hug.link('Home', '/')))
@hug.page('/')
def home(): return hug.column(menu(title='Visit'), hug.link('Home', '/'))"#;
        let inspect =
            |source: &str| section_catalog(Path::new("app.py"), source, &BTreeMap::new()).unwrap();
        let catalog = inspect(text);
        let menu = &catalog.sections[0];
        let row = &menu.root.children[1];
        assert_eq!(row.children[0].properties["alt"].value, "Map");
        assert_eq!(row.children[1].properties["path"].value, "/");
        assert_eq!(menu.uses.len(), 1);
        assert_eq!(catalog.pages[0].root.children[0].kind, "section");
        assert_eq!(
            inspect(&text.replace("alt='Map'", "alt=''")).sections.len(),
            1
        );
        for (literal, unsupported) in [
            ("alt='Map'", "alt=title"),
            (", alt='Map'", ""),
            ("'/assets/map.png'", "image_path()"),
            ("'Home', '/'", "'Home', destination()"),
            ("'Home', '/'", "'Home', 'https://example.org'"),
        ] {
            let changed = inspect(&text.replacen(literal, unsupported, 1));
            assert!(changed.sections.is_empty(), "{unsupported}");
            assert_eq!(changed.pages[0].root.children[0].kind, "opaque");
        }
    }

    #[test]
    fn keep_conditional_and_dynamic_scopes_opaque() {
        for expression in [
            "hug.heading(get_title())",
            "hug.column(**layout)",
            "hug.text('yes') if allowed() else hug.text('no')",
            "hug.column(*children)",
        ] {
            let page = read(&format!(
                "import hug\n@hug.page('/')\ndef home(): return {expression}"
            ));
            assert_eq!(page.root.kind, "opaque", "{expression}");
            assert!(page.root.properties.is_empty());
        }
        let page=read("import hug\n@hug.page('/')\ndef home():\n    if allowed(): return hug.heading('Secret')\n    return hug.heading('Public')");
        assert_eq!(page.root.kind, "opaque");
    }
}
