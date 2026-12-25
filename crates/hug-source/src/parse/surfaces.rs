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
            // Only the direct, standalone hug.cli()(submit) shape can be
            // attached to an earlier definition by an unambiguous name.
            Stmt::Expr(e) if index > import => {
                let Expr::Call(call) = e.value.as_ref() else {
                    continue;
                };
                let [Expr::Name(target)] = call.arguments.args.as_ref() else {
                    continue;
                };
                let name = target.id.as_str();
                if !call.arguments.keywords.is_empty() || !names.unique(name) {
                    continue;
                }
                if let (Some(entry), Some(surface)) = (result.get_mut(name), kind(&call.func)) {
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
