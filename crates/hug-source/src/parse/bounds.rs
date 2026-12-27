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
    let [Expr::Name(base), Expr::Call(call)] = items.elts.as_slice() else {
        return None;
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
    let (scalar, call) = declaration(expr, aliases)?;
    if duration(expr, aliases).is_some() {
        return Some(Bounds::new(
            "int",
            BTreeMap::from([("ge".into(), 0.into())]),
        ));
    }
    if !matches!(
        (scalar, member(call)?),
        ("int" | "float", "Range") | ("str", "Length")
    ) || !call.arguments.args.is_empty()
    {
        return None;
    }
    let mut limits = BTreeMap::new();
    for kw in &call.arguments.keywords {
        let number = match literal(&kw.value).ok()? {
            ExampleValue::Int(v) => v.into(),
            ExampleValue::Float(v) => serde_json::Number::from_f64(v)?,
            _ => return None,
        };
        if limits
            .insert(kw.arg.as_ref()?.to_string(), number)
            .is_some()
        {
            return None;
        }
    }
    Some(Bounds::new(scalar, limits))
}
