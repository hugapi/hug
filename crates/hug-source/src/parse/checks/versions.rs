//! Bounded expansion of literal HTTP versions for source-only route claims.
use ruff_python_ast::{Expr, Number, UnaryOp};

fn integer(expr: &Expr) -> Option<i64> {
    let (negative, value) = match expr {
        Expr::UnaryOp(op) if matches!(op.op, UnaryOp::UAdd | UnaryOp::USub) => {
            (op.op == UnaryOp::USub, op.operand.as_ref())
        }
        _ => (false, expr),
    };
    let Expr::NumberLiteral(value) = value else {
        return None;
    };
    let Number::Int(number) = &value.value else {
        return None;
    };
    let n = number.as_i64()?;
    if negative {
        n.checked_neg()
    } else {
        Some(n)
    }
}

fn numbered(n: i64) -> Option<String> {
    (0..=999_999_999).contains(&n).then(|| format!("/v{n}"))
}

fn prefix(expr: &Expr) -> Option<String> {
    match expr {
        Expr::BooleanLiteral(flag) if !flag.value => Some(String::new()),
        Expr::StringLiteral(value) => {
            let digits = value.value.to_str();
            if digits.len() > 9 || !digits.bytes().all(|b| b.is_ascii_digit()) {
                return None;
            }
            numbered(digits.parse().ok()?)
        }
        _ => numbered(integer(expr)?),
    }
}

pub(super) fn prefixes(value: Option<&Expr>) -> Option<Vec<String>> {
    let items = match value {
        None | Some(Expr::NoneLiteral(_)) => return Some(vec![String::new()]),
        Some(Expr::Tuple(tuple)) => &tuple.elts,
        Some(Expr::List(list)) => &list.elts,
        Some(Expr::Call(call))
            if matches!(call.func.as_ref(), Expr::Name(n) if n.id == "range")
                && call.arguments.keywords.is_empty() =>
        {
            let (mut n, stop, step) = match call.arguments.args.as_ref() {
                [stop] => (0, integer(stop)?, 1),
                [start, stop] => (integer(start)?, integer(stop)?, 1),
                [start, stop, step] => (integer(start)?, integer(stop)?, integer(step)?),
                _ => return None,
            };
            let mut result = Vec::new();
            while (step > 0 && n < stop) || (step < 0 && n > stop) {
                if result.len() == 100 {
                    return None;
                }
                result.push(numbered(n)?);
                n = n.checked_add(step)?;
            }
            return (!result.is_empty()).then_some(result);
        }
        Some(expr) => return Some(vec![prefix(expr)?]),
    };
    if !(1..=100).contains(&items.len()) {
        return None;
    }
    items.iter().map(prefix).collect()
}
