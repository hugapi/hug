//! Only literal, unshadowed scalar metadata. Never resolve a computed boundary.
use super::{aliases::Aliases, checks::member, typing_name};
use crate::examples::{literal, ExampleValue};
use hug_core::Bounds;
use ruff_python_ast::Expr;
use ruff_text_size::Ranged;
use std::collections::BTreeMap;

pub(super) fn read(expr: &Expr, aliases: &Aliases<'_>) -> Option<Bounds> {
    declared(expr, aliases)?.ok()
}

fn declaration<'a>(
    expr: &'a Expr,
    aliases: &Aliases<'a>,
) -> Option<(&'a str, &'a ruff_python_ast::ExprCall)> {
    let expr = match expr {
        Expr::Name(name) => aliases
            .values
            .get(name.id.as_str())
            .copied()
            .filter(|v| v.end() < name.start())?,
        other => other,
    };
    let Expr::Subscript(sub) = expr else {
        return None;
    };
    let Expr::Tuple(items) = sub.slice.as_ref() else {
        return None;
    };
    let (base, call) = match items.elts.as_slice() {
        [Expr::Name(base), Expr::Call(call)]
        | [Expr::Name(base), Expr::Call(call), Expr::StringLiteral(_)]
        | [Expr::Name(base), Expr::StringLiteral(_), Expr::Call(call)] => (base, call),
        _ => return None,
    };
    let scalar = base.id.as_str();
    if typing_name(&sub.value)? != "Annotated" || !aliases.trusted_scalar(&sub.value, scalar) {
        return None;
    }
    Some((scalar, call))
}

pub(super) fn duration(expr: &Expr, aliases: &Aliases<'_>) -> Option<&'static str> {
    let ("int", call) = declaration(expr, aliases)? else {
        return None;
    };
    if member(call)? != "Duration" {
        return None;
    }
    let unit = match (
        call.arguments.args.as_ref(),
        call.arguments.keywords.as_ref(),
    ) {
        ([Expr::StringLiteral(s)], []) => s,
        ([], [kw]) if kw.arg.as_deref() == Some("unit") => {
            let Expr::StringLiteral(s) = &kw.value else {
                return None;
            };
            s
        }
        _ => return None,
    };
    match unit.value.to_str() {
        "minutes" => Some("minutes"),
        "seconds" => Some("seconds"),
        _ => None,
    }
}

pub(super) fn declared(expr: &Expr, aliases: &Aliases<'_>) -> Option<Result<Bounds, &'static str>> {
    if let Some(name) = aliases.pydantic_member(expr) {
        let (scalar, key) = match name {
            "PositiveInt" => ("int", "gt"),
            "NonNegativeInt" => ("int", "ge"),
            "NegativeInt" => ("int", "lt"),
            "NonPositiveInt" => ("int", "le"),
            "PositiveFloat" => ("float", "gt"),
            "NonNegativeFloat" => ("float", "ge"),
            "NegativeFloat" => ("float", "lt"),
            "NonPositiveFloat" => ("float", "le"),
            _ => return None,
        };
        return Some(Bounds::new(
            scalar,
            BTreeMap::from([(key.into(), 0.into())]),
        ));
    }
    let (scalar, call) = declaration(expr, aliases)?;
    if duration(expr, aliases).is_some() {
        return Some(Bounds::new(
            "int",
            BTreeMap::from([("ge".into(), 0.into())]),
        ));
    }
    let field = aliases.pydantic_member(&call.func) == Some("Field");
    if !call.arguments.args.is_empty()
        || (!field
            && !matches!(
                (scalar, member(call)?),
                ("int" | "float", "Range") | ("str", "Length")
            ))
    {
        return None;
    }
    literal_bounds(scalar, call, field)
}

pub(super) fn literal_bounds(
    scalar: &str,
    call: &ruff_python_ast::ExprCall,
    field: bool,
) -> Option<Result<Bounds, &'static str>> {
    let mut limits = BTreeMap::new();
    for kw in &call.arguments.keywords {
        let mut key = kw.arg.as_ref()?.as_str();
        if field {
            key = match key {
                "gt" | "ge" | "lt" | "le" => key,
                "min_length" => "min",
                "max_length" => "max",
                _ => return None,
            };
        }
        let number = match literal(&kw.value).ok()? {
            ExampleValue::Int(v) => v.into(),
            ExampleValue::Float(v) => serde_json::Number::from_f64(v)?,
            _ => return None,
        };
        if limits.insert(key.to_string(), number).is_some() {
            return None;
        }
    }
    if field && limits.is_empty() {
        return None;
    }
    Some(Bounds::new(scalar, limits))
}
