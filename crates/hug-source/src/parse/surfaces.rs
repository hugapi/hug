//! Direct registration spellings for source pickers. No argument values leave the tree.
use super::{bindings::Names, checks::member};
use ruff_python_ast::{Expr, Stmt};
use std::collections::{BTreeMap, BTreeSet};

pub(super) type Surfaces<'a> = BTreeMap<&'a str, Vec<&'static str>>;

pub(super) fn group_name<'a>(stmt: &'a Stmt, names: &Names<'a>) -> Option<&'a str> {
    let Stmt::Assign(a) = stmt else { return None };
    let [Expr::Name(n)] = a.targets.as_slice() else {
        return None;
    };
    let Expr::Call(call) = a.value.as_ref() else {
        return None;
    };
    (member(call) == Some("Group") && names.unique(n.id.as_str())).then_some(n.id.as_str())
}

pub(super) fn method(call: &ruff_python_ast::ExprCall) -> Option<&'static str> {
    let Expr::StringLiteral(value) = call.arguments.find_argument_value("method", 0)? else {
        return None;
    };
    ["get", "post", "put", "patch", "delete", "head", "options"]
        .into_iter()
        .find(|kind| kind.eq_ignore_ascii_case(value.value.to_str()))
}

fn kind(expression: &Expr, groups: &BTreeSet<&str>) -> Option<&'static str> {
    let Expr::Call(factory) = expression else {
        return None;
    };
    let Expr::Attribute(attr) = factory.func.as_ref() else {
        return None;
    };
    let Expr::Name(owner) = attr.value.as_ref() else {
        return None;
    };
    let label = attr.attr.as_str();
    if owner.id != "hug" && (!groups.contains(owner.id.as_str()) || matches!(label, "page" | "ui"))
    {
        return None;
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
fn binding<'a>(stmt: &'a Stmt, groups: &BTreeSet<&str>) -> Option<(&'a str, &'static str)> {
    let value = match stmt {
        Stmt::Expr(e) => &e.value,
        Stmt::Assign(a) if matches!(a.targets.as_slice(), [Expr::Name(_)]) => &a.value,
        _ => return None,
    };
    let Expr::Call(call) = value.as_ref() else {
        return None;
    };
    if call.arguments.args.len() + call.arguments.keywords.len() != 1 {
        return None;
    }
    let Expr::Name(target) = call.arguments.find_argument_value("function", 0)? else {
        return None;
    };
    Some((target.id.as_str(), kind(&call.func, groups)?))
}

pub(super) fn collect<'a>(body: &'a [Stmt], bindings: &mut Option<Names<'a>>) -> Surfaces<'a> {
    registrations(body, bindings, false)
}

/// A lifespan may use globals() while the module still declares pages.
/// This selects a launch mode only. Leave validation to the worker.
pub(super) fn registration(body: &[Stmt]) -> super::Registration {
    use super::Registration;
    let surfaces = registrations(body, &mut None, true);
    if surfaces.values().any(|kinds| kinds.contains(&"page")) {
        Registration::Page
    } else if surfaces.values().any(|kinds| !kinds.is_empty()) {
        Registration::Other
    } else {
        Registration::Undeclared
    }
}

fn registrations<'a>(
    body: &'a [Stmt],
    bindings: &mut Option<Names<'a>>,
    launch_only: bool,
) -> Surfaces<'a> {
    let mut result = Surfaces::new();
    let Some(import) = hug_import(body, bindings, launch_only) else {
        return result;
    };
    let names = bindings.as_ref().expect("checked import bindings");
    let mut groups = BTreeSet::new();
    for (index, stmt) in body.iter().enumerate() {
        if index > import {
            if let Some(name) = group_name(stmt, names) {
                groups.insert(name);
            }
        }
        match stmt {
            Stmt::FunctionDef(f) => {
                let entry = result.entry(f.name.as_str()).or_default();
                if index > import {
                    for decorator in &f.decorator_list {
                        if let Some(surface) = kind(&decorator.expression, &groups) {
                            if !entry.contains(&surface) {
                                entry.push(surface);
                            }
                        }
                    }
                }
            }
            _ if index > import => {
                let Some((name, surface)) = binding(stmt, &groups) else {
                    continue;
                };
                if !names.unique(name) {
                    continue;
                }
                if let Some(entry) = result.get_mut(name) {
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
