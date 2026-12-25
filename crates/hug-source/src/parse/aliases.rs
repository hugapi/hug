//! One direct, public assignment to a string Literal in the current module.
use super::{
    bindings::Names, exports::Exports, nullable_member, redaction, simple_type, typing_name,
};
use ruff_python_ast::{visitor::source_order::SourceOrderVisitor, Expr, Stmt};
use ruff_text_size::Ranged;
use std::collections::BTreeMap;

pub(super) type Aliases<'a> = BTreeMap<&'a str, &'a Expr>;

pub(super) fn collect<'a>(body: &'a [Stmt], exports: &Exports<'_>) -> Aliases<'a> {
    let mut aliases = Aliases::new();
    let mut literal = false;
    let mut typing = false;
    let mut bindings = None;
    for stmt in body {
        match stmt {
            Stmt::ImportFrom(i)
                if i.level == 0 && i.module.as_ref().is_some_and(|m| m == "typing") =>
            {
                literal |= i
                    .names
                    .iter()
                    .any(|a| a.name.as_str() == "Literal" && a.asname.is_none());
            }
            Stmt::Import(i) => {
                typing |= i
                    .names
                    .iter()
                    .any(|a| a.name.as_str() == "typing" && a.asname.is_none());
            }
            Stmt::Assign(a) => {
                let ([Expr::Name(name)], Expr::Subscript(sub)) =
                    (a.targets.as_slice(), a.value.as_ref())
                else {
                    continue;
                };
                if typing_name(&sub.value) != Some("Literal") {
                    continue;
                }
                let origin = match sub.value.as_ref() {
                    Expr::Name(_) if literal => "Literal",
                    Expr::Attribute(_) if typing => "typing",
                    _ => continue,
                };
                // Deferred annotations can see later assignments. Never choose
                // between bindings, even if the declarations look identical.
                let names = bindings.get_or_insert_with(|| {
                    let mut names = Names::default();
                    names.visit_body(body);
                    names
                });
                let id = name.id.as_str();
                if !names.dynamic
                    && names.unique(origin)
                    && names.unique(id)
                    && simple_type(id).is_none()
                    && exports.includes(id)
                    && !redaction(id).1
                {
                    aliases.insert(id, a.value.as_ref());
                }
            }
            _ => {}
        }
    }
    // A large choice set can be referenced thousands of times in a small
    // file. Bound expansion before copying values into per-field evidence.
    // Count the whole module so target selection and hover stay consistent.
    if !aliases.is_empty() {
        let mut remaining = 4 * 1024 * 1024;
        for stmt in body {
            let Stmt::FunctionDef(f) = stmt else { continue };
            for param in f.parameters.iter() {
                let Some(expr) = param.annotation() else {
                    continue;
                };
                let Expr::Name(n) = nullable_member(expr).unwrap_or(expr) else {
                    continue;
                };
                if let Some(value) = aliases.get(n.id.as_str()) {
                    let bytes = value.range().len().to_usize();
                    if bytes > remaining {
                        return Aliases::new();
                    }
                    remaining -= bytes;
                }
            }
        }
    }
    aliases
}
