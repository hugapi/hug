//! Fixed public dependencies are hints. Keep arbitrary predicates, actor
//! references and even application-authored error messages out of inspection.
use super::{checks::member, redaction};
use crate::{Requirement, StaticField};
use ruff_python_ast::{Expr, ExprCall};

pub(super) fn recognized(call: &ExprCall) -> bool {
    matches!(
        member(call),
        Some("not_before" | "required_if" | "requires_positive")
    )
}

pub(super) struct Dependency<'a> {
    source: &'a str,
    field: &'a str,
    op: &'static str,
    equals: Option<&'a str>,
}

pub(super) fn literal(call: &ExprCall) -> Option<Dependency<'_>> {
    let [Expr::StringLiteral(source)] = call.arguments.args.as_slice() else {
        return None;
    };
    let source = source.value.to_str();
    let arg = |key| match &call.arguments.find_keyword(key)?.value {
        Expr::StringLiteral(value) => Some(value.value.to_str()),
        _ => None,
    };
    let field = arg("field")?;
    let message = arg("message")?;
    let equals = arg("equals");
    if source == field
        || [source, field]
            .iter()
            .any(|s| s.starts_with('_') || s.contains('.') || redaction(s).1)
        || call.arguments.keywords.len() != 2 + usize::from(equals.is_some())
        || message.trim().is_empty()
        || !crate::printable(message)
        || message.chars().count() > 512
    {
        return None;
    }
    let op = match (member(call)?, equals) {
        ("requires_positive", None) => "positive",
        ("required_if", None) => "true",
        ("required_if", Some(value))
            if !value.is_empty() && crate::printable(value) && value.chars().count() <= 128 =>
        {
            "equals"
        }
        ("not_before", None) => "not_before",
        _ => return None,
    };
    Some(Dependency {
        source,
        field,
        op,
        equals,
    })
}

pub(super) fn apply(call: &ExprCall, fields: &mut [StaticField]) -> Option<()> {
    let Dependency {
        source,
        field,
        op,
        equals,
    } = literal(call)?;
    let source_field = fields.iter().find(|f| f.name == source)?;
    let index = fields.iter().position(|f| f.name == field)?;
    let target = &fields[index];
    let source_control = source_field.control?;
    let target_control = target.control?;
    if source_field.nullable()
        || source_field.reference
        || target.reference
        || target.requirement.is_some()
        || target.requires_positive.is_some()
    {
        return None;
    }
    match op {
        "positive"
            if source_control == "number"
                && source_field.annotation.as_deref() == Some("int")
                && target_control == "checkbox"
                && target.default.as_deref() == Some("False") =>
        {
            fields[index].requires_positive = Some(source.to_owned());
            return Some(());
        }
        "not_before"
            if matches!(source_control, "date" | "time" | "datetime-local")
                && source_control == target_control.trim_start_matches("nullable_") => {}
        "true" | "equals"
            if (matches!(target_control, "text" | "textarea")
                || (target.nullable() && target_control != "nullable_repeatable_text"))
                && match equals {
                    Some(value) => source_field.choices.iter().any(|s| s == value),
                    None => source_field.annotation.as_deref() == Some("bool"),
                } => {}
        _ => return None,
    }
    fields[index].requirement = Some(Requirement {
        field: source.to_owned(),
        op,
        equals: equals.map(str::to_owned),
    });
    Some(())
}

pub(super) fn unresolved(
    body: &[ruff_python_ast::Stmt],
    hints: &super::aliases::Aliases<'_>,
) -> Vec<ruff_text_size::TextRange> {
    use ruff_text_size::Ranged;
    let mut issues = hints.records.unresolved.clone();
    let Some(import) = hints.hug else {
        return issues;
    };
    for stmt in body {
        let ruff_python_ast::Stmt::FunctionDef(f) = stmt else {
            continue;
        };
        if import >= f.start() {
            continue;
        }
        let calls = f
            .decorator_list
            .iter()
            .filter(|d| matches!(&d.expression,Expr::Call(c) if recognized(c)))
            .collect::<Vec<_>>();
        if calls.is_empty() {
            continue;
        }
        let (_, fields) = super::signature_with_aliases(f, hints);
        if count(&fields) != calls.len() {
            issues.extend(calls.iter().map(|d| d.range()));
        }
    }
    issues
}

pub(super) fn count(fields: &[StaticField]) -> usize {
    fields
        .iter()
        .filter(|f| {
            !f.name.contains('.') && (f.requirement.is_some() || f.requires_positive.is_some())
        })
        .count()
}
