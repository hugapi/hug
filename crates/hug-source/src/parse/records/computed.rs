//! Recognize output assignments without resolving, executing or redisplaying
//! expressions. The runtime projector remains authoritative for the value.
use super::{clock, redaction, Record};
use ruff_python_ast::{
    ConversionFlag, Expr, InterpolatedStringElement, Operator, Stmt, StmtFunctionDef,
};
use std::collections::{BTreeMap, BTreeSet};

fn receiver(f: &StmtFunctionDef) -> bool {
    let [arg] = f.parameters.args.as_slice() else {
        return false;
    };
    !f.is_async
        && f.type_params.is_none()
        && f.parameters.len() == 1
        && arg.name() == "self"
        && arg.default.is_none()
        && arg.parameter.annotation.is_none()
}

/// Unrelated properties are never public data. Require the builtin decorator,
/// no setter and no magic methods. The caller also checks name collisions.
pub(super) fn property(f: &StmtFunctionDef) -> bool {
    receiver(f)
        && !f.name.starts_with("__")
        && matches!(f.decorator_list.as_slice(), [decorator] if matches!(&decorator.expression, Expr::Name(n) if n.id=="property"))
}

fn expression(expr: &Expr, available: &BTreeSet<&str>, depth: u8) -> bool {
    let Some(depth) = depth.checked_sub(1) else {
        return false;
    };
    let child = |v: &Expr| expression(v, available, depth);
    match expr {
        Expr::NumberLiteral(_) | Expr::BooleanLiteral(_) | Expr::StringLiteral(_) => true,
        Expr::Attribute(a) => {
            matches!(a.value.as_ref(),Expr::Name(n) if n.id=="self")
                && available.contains(a.attr.as_str())
        }
        Expr::BinOp(b) => {
            matches!(
                b.op,
                Operator::Add
                    | Operator::Sub
                    | Operator::Mult
                    | Operator::Div
                    | Operator::FloorDiv
                    | Operator::Mod
            ) && child(&b.left)
                && child(&b.right)
        }
        Expr::Compare(c) => c.operands.iter().all(child),
        Expr::FString(f) => f.value.elements().all(|el| match el {
            InterpolatedStringElement::Literal(_) => true,
            InterpolatedStringElement::Interpolation(i) => {
                i.format_spec.is_none()
                    && i.debug_text.is_none()
                    && i.conversion == ConversionFlag::None
                    && child(&i.expression)
            }
        }),
        _ => false,
    }
}

pub(super) fn assignments(
    f: &StmtFunctionDef,
    record: &Record,
    pending: &mut BTreeMap<&str, &str>,
    utc: bool,
) -> Option<()> {
    if f.name.as_str() != "__post_init__"
        || !receiver(f)
        || !f.decorator_list.is_empty()
        || !matches!(f.returns.as_deref(), None | Some(Expr::NoneLiteral(_)))
        || pending.is_empty()
        || f.body.len() != pending.len()
    {
        return None;
    }
    let mut available: BTreeSet<_> = record
        .columns
        .iter()
        .filter(|col| !pending.contains_key(col.name.as_str()) && !redaction(&col.name).1)
        .map(|col| col.name.as_str())
        .collect();
    for statement in &f.body {
        let Stmt::Assign(assign) = statement else {
            return None;
        };
        let [Expr::Attribute(target)] = assign.targets.as_slice() else {
            return None;
        };
        if !matches!(target.value.as_ref(),Expr::Name(n) if n.id=="self") {
            return None;
        }
        let name = target.attr.as_str();
        match pending.remove(name)? {
            "datetime" if clock(&assign.value, utc) => {}
            "int" | "float" | "str" | "bool" if expression(&assign.value, &available, 12) => {}
            _ => return None,
        }
        if !name.starts_with('_') {
            available.insert(name);
        }
    }
    Some(())
}
