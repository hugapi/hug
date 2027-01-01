//! Direct registration spellings for source pickers. No argument values leave the tree.
use super::Inputs;
use super::{bindings::Names, checks::member};
use ruff_python_ast::{Expr, ExprCall, Stmt};
use ruff_text_size::{Ranged, TextSize};
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;

pub(super) type Surfaces<'a> = BTreeMap<&'a str, Vec<&'static str>>;

#[derive(Default)]
pub(super) struct Registrations<'a> {
    pub(super) surfaces: Surfaces<'a>,
    pub(super) callbacks: BTreeSet<&'a str>,
}

pub(super) fn publishes_cli(call: &ExprCall) -> bool {
    matches!(call.func.as_ref(), Expr::Attribute(method) if method.attr.as_str() == "publish"
        && matches!(method.value.as_ref(), Expr::Attribute(class) if class.attr.as_str() == "CLI"
            && matches!(class.value.as_ref(), Expr::Name(module) if module.id.as_str() == "hug")))
}

pub(super) fn group_name<'a>(stmt: &'a Stmt, names: &Names<'a>) -> Option<&'a str> {
    let call = outer(stmt)?;
    matches!(member(call), Some("Group" | "CLI" | "commands"))
        .then(|| assigned_name(stmt, names))?
}

fn assigned_name<'a>(stmt: &'a Stmt, names: &Names<'a>) -> Option<&'a str> {
    let target = match stmt {
        Stmt::Assign(a) if a.targets.len() == 1 => &a.targets[0],
        Stmt::AnnAssign(a) => a.target.as_ref(),
        _ => return None,
    };
    let Expr::Name(n) = target else { return None };
    names.unique(n.id.as_str()).then_some(n.id.as_str())
}

pub(super) fn group_label(call: &ExprCall) -> Option<&Expr> {
    call.arguments.find_argument_value("name", 0)
}

pub(super) fn method(call: &ExprCall) -> Option<&'static str> {
    let Expr::StringLiteral(value) = call.arguments.find_argument_value("method", 0)? else {
        return None;
    };
    ["get", "post", "put", "patch", "delete", "head", "options"]
        .into_iter()
        .find(|kind| kind.eq_ignore_ascii_case(value.value.to_str()))
}

pub(super) fn bare_cli(expression: &Expr) -> Option<&str> {
    group_attribute(expression, "cli")
}

fn group_attribute<'a>(expression: &'a Expr, method: &str) -> Option<&'a str> {
    let attr = expression.as_attribute_expr()?;
    let owner = attr.value.as_name_expr()?.id.as_str();
    (owner != "hug" && attr.attr.as_str() == method).then_some(owner)
}

// A callback is setup, not an inferred command or form. Only recognize
// direct references on a known Hug group; never evaluate the expression.
fn callback<'a>(
    call: &'a ExprCall,
    groups: &BTreeMap<&str, TextSize>,
    constructors: &BTreeMap<&str, &str>,
) -> Option<&'a str> {
    let constructor = |c: &ExprCall| {
        if let Some(name) = c.func.as_name_expr() {
            constructors.contains_key(name.id.as_str())
        } else if groups.contains_key("hug") {
            matches!(member(c), Some("commands" | "CLI" | "Group"))
        } else {
            false
        }
    };
    let setup = |c: &'a ExprCall| {
        constructor(c)
            .then(|| c.arguments.find_keyword("callback").map(|kw| &kw.value))
            .flatten()
    };
    let value = setup(call).or_else(|| {
        let (owner, method) = receiver(call)?;
        if *groups.get(owner)? > call.start() {
            return None;
        }
        match (owner, method) {
            ("hug", "mount") | (_, "include") => {
                let child = call
                    .arguments
                    .find_argument_value("group", 0)?
                    .as_call_expr()?;
                setup(child)
            }
            ("hug", _) => None,
            (_, "callback") => call.arguments.find_argument_value("function", 0),
            (_, "cli") => Some(&call.arguments.find_keyword("callback")?.value),
            _ => None,
        }
    })?;
    Some(value.as_name_expr()?.id.as_str())
}

fn kind(expression: &Expr, groups: &BTreeMap<&str, TextSize>) -> Option<&'static str> {
    if let Some(owner) = bare_cli(expression) {
        return (*groups.get(owner)? <= expression.start()).then_some("cli");
    }
    let Expr::Call(factory) = expression else {
        return None;
    };
    let (owner, label) = receiver(factory)?;
    if *groups.get(owner)? > factory.start() || (owner != "hug" && !group_method(label)) {
        return None;
    }
    if label == "ui"
        && match factory.arguments.find_argument_value("path", 0) {
            None => true,
            Some(Expr::StringLiteral(value)) => !value.value.to_str().starts_with('/'),
            _ => false,
        }
    {
        return Some("desktop");
    }
    if label == "route" {
        return Some(method(factory).unwrap_or("route"));
    }
    crate::AUTHORED_SURFACES
        .into_iter()
        .find(|&kind| kind == label)
}

// The decorator factory returns attach(function). Saving its result under
// another name still registers the original callable. Do not follow aliases.
fn binding<'a>(
    stmt: &'a Stmt,
    groups: &BTreeMap<&str, TextSize>,
) -> Option<(&'a str, &'static str)> {
    if matches!(stmt, Stmt::Assign(a) if !matches!(a.targets.as_slice(), [Expr::Name(_)])) {
        return None;
    }
    let call = outer(stmt)?;
    if call.arguments.args.len() + call.arguments.keywords.len() != 1 {
        return None;
    }
    let Expr::Name(target) = call.arguments.find_argument_value("function", 0)? else {
        return None;
    };
    Some((target.id.as_str(), kind(&call.func, groups)?))
}

pub(super) fn collect<'a>(body: &'a [Stmt], bindings: &mut Option<Names<'a>>) -> Surfaces<'a> {
    registrations(body, bindings, false, BTreeMap::new()).surfaces
}

/// A lifespan may use globals() while the module still declares pages.
/// This selects a launch mode only. Leave validation to the worker.
pub(super) fn registration(path: &Path, body: &[Stmt], inputs: Inputs<'_>) -> super::Registration {
    use super::Registration;
    let surfaces = registrations(
        body,
        &mut None,
        true,
        imported_groups(path, body, inputs, None),
    )
    .surfaces;
    if surfaces.values().any(|kinds| kinds.contains(&"page")) {
        Registration::Page
    } else if surfaces.values().any(|kinds| !kinds.is_empty())
        || hug_import(body, &mut None, true).is_some_and(|i| {
            body[i + 1..]
                .iter()
                .any(|s| outer(s).and_then(member) == Some("mount"))
        })
    {
        Registration::Other
    } else {
        Registration::Undeclared
    }
}

pub(super) fn ui_import(body: &[Stmt]) -> Option<usize> {
    body.iter().position(|stmt| {
        matches!(stmt,
            Stmt::ImportFrom(i) if i.level == 0 && i.module.as_deref() == Some("hug")
                && i.names.iter().any(|a| a.name.as_str() == "ui" && a.asname.is_none())
        )
    })
}

pub(super) fn component_page(call: &ExprCall, ui: bool, hug: bool) -> bool {
    if ui && receiver(call) == Some(("ui", "page")) {
        return true;
    }
    hug && matches!(call.func.as_ref(), Expr::Attribute(page) if page.attr.as_str() == "page"
        && matches!(page.value.as_ref(), Expr::Attribute(ns) if ns.attr.as_str() == "ui"
            && matches!(ns.value.as_ref(), Expr::Name(n) if n.id == "hug")))
}

pub(super) fn registrations<'a>(
    body: &'a [Stmt],
    bindings: &mut Option<Names<'a>>,
    launch_only: bool,
    mut groups: BTreeMap<&'a str, TextSize>,
) -> Registrations<'a> {
    let mut result = Registrations::default();
    let mut aliases = BTreeMap::new();
    let import = hug_import(body, bindings, launch_only).unwrap_or(usize::MAX);
    let ui = ui_import(body);
    if import == usize::MAX
        && groups.is_empty()
        && ui.is_none()
        && !body.iter().any(
            |stmt| matches!(stmt, Stmt::ImportFrom(i) if i.level == 0 && i.module.as_deref() == Some("hug"))
        )
    {
        return result;
    };
    let names = bindings.get_or_insert_with(|| Names::collect(body));
    // Imported constructors can withhold setup from inference, but only
    // canonical registrations may establish authored surfaces.
    let mut constructors = BTreeMap::new();
    let mut callback_groups = groups.clone();
    for (index, stmt) in body.iter().enumerate() {
        if let Stmt::ImportFrom(i) = stmt {
            if i.level == 0 && i.module.as_deref() == Some("hug") {
                for alias in &i.names {
                    let local = alias.asname.as_ref().unwrap_or(&alias.name).as_str();
                    let kind = alias.name.as_str();
                    if matches!(kind, "commands" | "CLI" | "Group") && names.unique(local) {
                        constructors.insert(local, kind);
                    }
                }
            }
        }
        if let Some(name) = outer(stmt).and_then(|c| c.func.as_name_expr()) {
            if constructors.contains_key(name.id.as_str()) {
                if let Some(group) = assigned_name(stmt, names) {
                    callback_groups.insert(group, stmt.end());
                }
            }
        }
        if index == import {
            callback_groups.insert("hug", stmt.end());
            groups.insert("hug", stmt.end());
        }
        if index > import {
            if let Some(name) = group_name(stmt, names) {
                callback_groups.insert(name, stmt.end());
                groups.insert(name, stmt.end());
            }
        }
        // Follow stable local aliases only to withhold inferred access. An
        // alias never grants an authored surface to the original function.
        if let Stmt::Assign(a) = stmt {
            if let ([Expr::Name(alias)], Expr::Name(target)) =
                (a.targets.as_slice(), a.value.as_ref())
            {
                let key = target.id.as_str();
                if names.unique(alias.id.as_str()) && names.unique(key) {
                    aliases.insert(alias.id.as_str(), aliases.get(key).copied().unwrap_or(key));
                }
            }
        }
        match stmt {
            Stmt::FunctionDef(f) => {
                let entry = result.surfaces.entry(f.name.as_str()).or_default();
                let imported_ui = ui.is_some_and(|i| i < index) && names.unique("ui");
                if (launch_only || !names.dynamic) && f.decorator_list.iter().any(|d| {
                    matches!(&d.expression, Expr::Call(c) if component_page(c, imported_ui, index > import))
                }) {
                    entry.push("page");
                }
                if !callback_groups.is_empty() {
                    for decorator in &f.decorator_list {
                        let expression = &decorator.expression;
                        if let Expr::Call(call) = expression {
                            let converter = index > import
                                && (matches!(member(call), Some("output_format" | "override"))
                                    || matches!(call.func.as_ref(), Expr::Attribute(attr) if attr.attr.as_str()=="json_convert"
                                    && matches!(attr.value.as_ref(),Expr::Attribute(base) if base.attr.as_str()=="output_format"
                                        && matches!(base.value.as_ref(),Expr::Name(n) if n.id.as_str()=="hug"))));
                            if converter
                                || group_attribute(&call.func, "format")
                                    .is_some_and(|name| groups.contains_key(name))
                            {
                                result.callbacks.insert(f.name.as_str());
                            }
                        }
                        if group_attribute(expression, "callback")
                            .and_then(|name| callback_groups.get(name))
                            .is_some_and(|start| *start <= expression.start())
                        {
                            result.callbacks.insert(f.name.as_str());
                        }
                        if let Some(name) = expression
                            .as_call_expr()
                            .and_then(|c| callback(c, &callback_groups, &constructors))
                        {
                            result
                                .callbacks
                                .insert(aliases.get(name).copied().unwrap_or(name));
                        }
                        if let Some(surface) = kind(expression, &groups) {
                            if !entry.contains(&surface) {
                                entry.push(surface);
                            }
                        }
                    }
                }
            }
            _ if !callback_groups.is_empty() || !constructors.is_empty() => {
                if let Some(call) = outer(stmt) {
                    if index > import && publishes_cli(call) {
                        for arg in &call.arguments.args {
                            let Expr::Name(n) = arg else { continue };
                            let key = n.id.as_str();
                            let Some(entry) = result.surfaces.get_mut(key) else {
                                continue;
                            };
                            if names.unique(key) && !entry.contains(&"cli") {
                                entry.push("cli");
                            }
                        }
                    }
                    if let Some(name) =
                        callback(call, &callback_groups, &constructors).or_else(|| {
                            callback(call.func.as_call_expr()?, &callback_groups, &constructors)
                        })
                    {
                        let original = aliases.get(name).copied().unwrap_or(name);
                        if result.surfaces.contains_key(original) {
                            result.callbacks.insert(original);
                        }
                    }
                }
                let Some((name, surface)) = binding(stmt, &groups) else {
                    continue;
                };
                if !names.unique(name) {
                    continue;
                }
                if let Some(entry) = result.surfaces.get_mut(name) {
                    if !entry.contains(&surface) {
                        entry.push(surface);
                    }
                }
            }
            _ => {}
        }
    }
    result
}

pub(super) fn hug_import<'a>(
    body: &'a [Stmt],
    bindings: &mut Option<Names<'a>>,
    launch_only: bool,
) -> Option<usize> {
    // Repeating a plain module import need not hide a previous registration.
    // Every binding must still be accounted for by a direct top-level import.
    let mut first = None;
    let mut count = 0;
    for (index, stmt) in body.iter().enumerate() {
        let Stmt::Import(i) = stmt else { continue };
        for alias in &i.names {
            if alias.name.as_str() == "hug" && alias.asname.is_none() {
                first.get_or_insert(index);
                count += 1;
            }
        }
    }
    let import = first?;
    let names = bindings.get_or_insert_with(|| Names::collect(body));
    if (names.dynamic && !launch_only) || !names.bound_exactly("hug", count) {
        return None;
    }
    Some(import)
}

pub(super) fn receiver(call: &ExprCall) -> Option<(&str, &str)> {
    let Expr::Attribute(attr) = call.func.as_ref() else {
        return None;
    };
    let Expr::Name(owner) = attr.value.as_ref() else {
        return None;
    };
    Some((owner.id.as_str(), attr.attr.as_str()))
}

pub(super) fn group_method(label: &str) -> bool {
    !matches!(label, "page" | "ui" | "desktop" | "web" | "tui" | "mcp")
        && crate::AUTHORED_SURFACES.contains(&label)
}

pub(super) fn outer(stmt: &Stmt) -> Option<&ExprCall> {
    let value = match stmt {
        Stmt::Expr(s) => s.value.as_ref(),
        Stmt::Assign(s) => s.value.as_ref(),
        Stmt::AnnAssign(s) => s.value.as_deref()?,
        _ => return None,
    };
    if let Expr::Call(call) = value {
        Some(call)
    } else {
        None
    }
}

/// Only inspect a directly referenced sibling. A method name alone does not
/// distinguish a Group from a mapping, a client or another web framework.
pub(super) fn imported_groups<'a>(
    path: &Path,
    body: &'a [Stmt],
    inputs: Inputs<'_>,
    mut dependencies: Option<&mut BTreeSet<String>>,
) -> BTreeMap<&'a str, TextSize> {
    let mut result = BTreeMap::new();
    if !body.iter().any(|s| matches!(s, Stmt::ImportFrom(_))) {
        return result;
    }
    let mut candidates = BTreeSet::new();
    let mut consider = |expr: &'a Expr| {
        if let Some(owner) = group_attribute(expr, "callback").or_else(|| bare_cli(expr)) {
            candidates.insert(owner);
        }
        if let Expr::Call(call) = expr {
            if let Some((owner, label)) = receiver(call) {
                if owner != "hug" && group_method(label) {
                    candidates.insert(owner);
                }
            }
        }
    };
    for stmt in body {
        if let Stmt::FunctionDef(f) = stmt {
            for decorator in &f.decorator_list {
                consider(&decorator.expression);
            }
        } else if let Some(call) = outer(stmt) {
            consider(&call.func);
        }
    }
    if candidates.is_empty() {
        return result;
    }
    let names = Names::collect(body);
    if names.dynamic {
        return result;
    }
    let Some(root) = path.parent() else {
        return result;
    };
    let package = match inputs {
        Inputs::Disk if path.is_symlink() => return result,
        Inputs::Disk => root.join("__init__.py").is_file(),
        Inputs::Buffers(files) => files.contains_key("__init__.py"),
        Inputs::Isolated => false,
    };
    let mut wanted = BTreeMap::<_, Vec<_>>::new();
    let mut explicit = BTreeSet::new();
    if let Some(import) = hug_import(body, &mut None, false) {
        let mut local = BTreeSet::new();
        for stmt in &body[import + 1..] {
            if let Some(name) = group_name(stmt, &names) {
                local.insert(name);
            }
            let Some(call) = outer(stmt) else { continue };
            if member(call) == Some("mount")
                || matches!(receiver(call), Some((name,"include")) if local.contains(name))
            {
                if let Some(Expr::Name(group)) = call.arguments.find_argument_value("group", 0) {
                    explicit.insert(group.id.as_str());
                }
            }
        }
    }
    for stmt in body {
        let Stmt::ImportFrom(import) = stmt else {
            continue;
        };
        for alias in &import.names {
            let name = alias.asname.as_ref().unwrap_or(&alias.name).as_str();
            if !candidates.contains(name) || !names.unique(name) {
                continue;
            }
            if explicit.contains(name) {
                result.insert(name, stmt.end());
                continue;
            }
            let Some(module) = &import.module else {
                continue;
            };
            if import.level == u32::from(package)
                && !module.contains(['.', '/', '\\', ':'])
                && !path.file_stem().is_some_and(|s| s == module.as_str())
            {
                wanted.entry(module.as_str()).or_default().push((
                    alias.name.as_str(),
                    name,
                    stmt.end(),
                ));
            }
        }
    }
    let mut remaining = 16 * 1024 * 1024;
    for (module, aliases) in wanted.into_iter().take(64) {
        let filename = format!("{module}.py");
        if let Some(deps) = &mut dependencies {
            deps.insert(filename.clone());
        }
        let sibling = root.join(&filename);
        let Some(text) = inputs.read(&sibling, &filename, &mut remaining) else {
            continue;
        };
        let Ok((parsed, _)) = super::parse_source(&sibling, &text) else {
            continue;
        };
        let statements = &parsed.syntax().body;
        let mut bindings = None;
        let Some(import) = hug_import(statements, &mut bindings, false) else {
            continue;
        };
        let bound = bindings.unwrap();
        let groups: BTreeSet<_> = statements[import + 1..]
            .iter()
            .filter_map(|s| group_name(s, &bound))
            .collect();
        for (original, name, start) in aliases {
            if groups.contains(original) {
                result.insert(name, start);
            }
        }
    }
    result
}
