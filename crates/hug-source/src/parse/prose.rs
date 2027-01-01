//! Read only strings attached to an unambiguous typing.Annotated import.
//! Never turn a constructor, a Literal choice or an arbitrary string type into help.
use super::{aliases::Aliases, nullable_member, redaction, typing_name};
use crate::StaticField;
use ruff_python_ast::Expr;
use ruff_text_size::Ranged;

pub(super) fn clean(text: &str) -> Option<String> {
    let text = text.split_whitespace().collect::<Vec<_>>().join(" ");
    (!text.is_empty() && text.len() <= 4096 && crate::printable(&text)).then_some(text)
}

fn parts<'a>(expr: &'a Expr, aliases: &Aliases<'a>) -> Option<(&'a Expr, &'a [Expr])> {
    let expr = match expr {
        Expr::Name(n) => aliases
            .values
            .get(n.id.as_str())
            .copied()
            .filter(|v| v.end() < n.start())?,
        _ => expr,
    };
    let sub = expr.as_subscript_expr()?;
    if typing_name(&sub.value)? != "Annotated" || !aliases.typing_annotation(&sub.value) {
        return None;
    }
    let items = sub.slice.as_tuple_expr()?;
    let (base, marks) = items.elts.split_first()?;
    Some((base, marks))
}

/// Only a prose-only wrapper is transparent. Rules still use their own readers.
pub(super) fn bare<'a>(expr: &'a Expr, aliases: &Aliases<'a>) -> &'a Expr {
    match parts(expr, aliases) {
        Some((base, [Expr::StringLiteral(_)])) => base,
        _ => expr,
    }
}

pub(super) fn description(expr: &Expr, aliases: &Aliases<'_>) -> Option<String> {
    let mut current = expr;
    let mut found = None;
    for _ in 0..16 {
        if let Some(inner) = nullable_member(current) {
            current = inner;
            continue;
        }
        let Some((base, marks)) = parts(current, aliases) else {
            return found.and_then(clean);
        };
        for mark in marks {
            if let Expr::StringLiteral(s) = mark {
                if found.is_some() {
                    return None;
                }
                found = Some(s.value.to_str());
            }
        }
        current = base;
    }
    None
}

pub(super) fn fallback(doc: &str, fields: &mut [StaticField], result: &mut Option<String>) {
    let mut section = "";
    for line in doc
        .split('\x0c')
        .next()
        .unwrap()
        .split(">>>")
        .next()
        .unwrap()
        .lines()
        .map(str::trim)
    {
        match line {
            "Args:" | "Returns:" => section = line,
            "" => section = "",
            _ if line.ends_with(':') => section = "",
            _ if section == "Returns:" => {
                if result.is_none() {
                    *result = clean(line);
                }
                section = "";
            }
            _ if section == "Args:" => {
                if let Some((name, value)) = line.split_once(": ") {
                    if let Some(field) = fields
                        .iter_mut()
                        .find(|f| f.name == name && f.description.is_none() && !redaction(name).1)
                    {
                        field.description = clean(value);
                    }
                }
            }
            _ => (),
        }
    }
}
