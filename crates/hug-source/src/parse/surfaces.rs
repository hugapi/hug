//! Direct registration spellings for source pickers. No argument values leave the tree.
use super::{bindings::Names, checks::member};
use ruff_python_ast::{Expr, Stmt};
use std::collections::BTreeMap;

pub(super) type Surfaces<'a> = BTreeMap<&'a str, Vec<&'static str>>;

fn kind(expression: &Expr) -> Option<&'static str> {
    let Expr::Call(factory) = expression else {
        return None;
    };
    ["cli", "ui", "get", "post", "stream", "page"]
        .into_iter()
        .find(|&kind| Some(kind) == member(factory))
}

// The decorator factory returns attach(function). Saving its result under
// another name still registers the original callable. Do not follow aliases.
fn binding(stmt: &Stmt) -> Option<(&str, &'static str)> {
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
    Some((target.id.as_str(), kind(&call.func)?))
}

pub(super) fn collect<'a>(body: &'a [Stmt], bindings: &mut Option<Names<'a>>) -> Surfaces<'a> {
    let mut result = Surfaces::new();
    let Some(import) = body.iter().position(|stmt| {
        matches!(stmt, Stmt::Import(i) if i.names.iter().any(|a| a.name.as_str()=="hug" && a.asname.is_none()))
    }) else { return result };
    let names = bindings.get_or_insert_with(|| Names::collect(body));
    if names.dynamic || !names.unique("hug") {
        return result;
    }
    for (index, stmt) in body.iter().enumerate() {
        match stmt {
            Stmt::FunctionDef(f) => {
                let entry = result.entry(f.name.as_str()).or_default();
                if index > import {
                    for decorator in &f.decorator_list {
                        if let Some(surface) = kind(&decorator.expression) {
                            if !entry.contains(&surface) {
                                entry.push(surface);
                            }
                        }
                    }
                }
            }
            _ if index > import => {
                let Some((name, surface)) = binding(stmt) else {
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
