//! Reject known incompatibilities before emitting a page.
//! The final workspace layout pass checks identity and rebinding in both files.
use crate::routes;
use hug_source::{StaticField, Symbol};
use ruff_python_ast::{helpers::any_over_body, Expr, Stmt, StmtFunctionDef};

#[derive(Clone, Copy, PartialEq)]
pub(super) enum Role {
    Form(bool),
    Table,
    Provider,
}

pub(super) fn validate(text: &str, symbol: &Symbol, role: Role) -> Result<(), String> {
    let name = &symbol.name;
    let review = || {
        format!(
            "Review the original bindings of {name} in Python before exposing it on a new page."
        )
    };
    if !symbol.public || !symbol.authored_surfaces.is_empty() || !symbol.warnings.is_empty() {
        return Err(review());
    }
    // Covers assignments such as saved = hug.post(...)(function=submit).
    let claims = routes::inspect("Selected module", text).map_err(|_| review())?;
    if claims.iter().any(|route| route.name == *name) {
        return Err(review());
    }
    let parsed = ruff_python_parser::parse_module(text).map_err(|_| review())?;
    let body = &parsed.syntax().body;
    // Route inspection has no CLI entries. A command can also be attached
    // with an assignment or the function= keyword.
    if any_over_body(body, |expr| {
        let Expr::Call(call) = expr else { return false };
        let Expr::Call(factory) = call.func.as_ref() else {
            return false;
        };
        matches!(&*factory.func, Expr::Attribute(a) if a.attr.as_str() == "cli"
            && matches!(a.value.as_ref(), Expr::Name(n) if n.id == "hug"))
            && matches!(call.arguments.find_argument_value("function", 0), Some(Expr::Name(n)) if n.id.as_str() == name)
    }) {
        return Err(review());
    }
    let mut declarations = body.iter().filter_map(|stmt| match stmt {
        Stmt::FunctionDef(f) if f.name.as_str() == name => Some(f),
        _ => None,
    });
    let f = declarations.next().ok_or_else(review)?;
    if declarations.next().is_some() || !f.decorator_list.is_empty() {
        return Err(review());
    }
    let mut inputs = std::collections::BTreeSet::new();
    for input in f.parameters.iter() {
        if !inputs.insert(input.name().as_str()) {
            return Err(format!("Remove the duplicate parameter in {name}."));
        }
        if role == Role::Form(true)
            && input.name() == "_actor"
            && (input.default().is_some()
                || input
                    .annotation()
                    .is_some_and(|t| !matches!(t, Expr::Name(n) if n.id=="str")))
        {
            return Err("Use a required _actor parameter accepting text.".into());
        }
    }
    // Source fields deliberately omit private dependencies. A default can
    // change authorization behavior just as much as a required argument.
    if role == Role::Provider {
        let params = &f.parameters;
        if f.is_async
            || params.len() != 1
            || params.args.len() != 1
            || params.args[0].name().as_str() != "request"
            || params.args[0].default.is_some()
            || !matches!(f.returns.as_deref(),Some(Expr::Name(n)) if n.id=="str")
            || !hug_source::stable_binding(text, name)
        {
            return Err(
                "Choose a uniquely defined synchronous provider with signature (request) -> str."
                    .into(),
            );
        }
    }
    if f.parameters.iter().any(|p| {
        p.name().starts_with('_')
            && !(role == Role::Form(true)
                && p.name() == "_actor"
                && !f
                    .parameters
                    .posonlyargs
                    .iter()
                    .any(|p| p.name() == "_actor"))
    }) {
        return Err(format!(
            "{name} has private inputs. Bind its access requirements explicitly in Python."
        ));
    }
    if f.parameters.vararg.is_some()
        || f.parameters.kwarg.is_some()
        || any_over_body(&f.body, |e| {
            matches!(e, Expr::Yield(_) | Expr::YieldFrom(_))
        })
    {
        return Err(format!(
            "Choose a function with fixed inputs and a regular return value for {name}."
        ));
    }
    if role == Role::Provider {
        Ok(())
    } else if role == Role::Table {
        validate_reader(f, symbol)
    } else {
        for field in &symbol.fields {
            let parameter = f.parameters.find(&field.name).ok_or_else(review)?;
            if field.control.is_none() || !compatible_default(field, parameter.default()) {
                return Err(format!("Review {name} in Python. Each form input needs a supported public control and compatible default."));
            }
        }
        Ok(())
    }
}

// Only compare defaults whose kind is explicit in the source. Do not
// evaluate expressions or interpolate values into diagnostics.
fn compatible_default(field: &StaticField, default: Option<&Expr>) -> bool {
    let Some(value) = default else { return true };
    let annotation = field.annotation.as_deref().unwrap_or_default();
    let base = annotation.strip_suffix(" | None").unwrap_or(annotation);
    match value {
        Expr::NoneLiteral(_) => field.nullable(),
        Expr::StringLiteral(s) => {
            base == "str"
                || field
                    .choices
                    .iter()
                    .any(|choice| choice == s.value.to_str())
        }
        Expr::BooleanLiteral(_) => base == "bool",
        Expr::NumberLiteral(n) => {
            (base == "int" && n.value.is_int()) || (base == "float" && n.value.is_float())
        }
        Expr::List(_) | Expr::Dict(_) | Expr::Set(_) | Expr::Tuple(_) | Expr::BytesLiteral(_) => {
            false
        }
        _ => base != "list[str]",
    }
}

fn validate_reader(f: &StmtFunctionDef, symbol: &Symbol) -> Result<(), String> {
    let name = &symbol.name;
    let paged = f.parameters.includes("cursor") && f.parameters.includes("limit");
    for field in &symbol.fields {
        if paged && matches!(field.name.as_str(), "cursor" | "limit") {
            let expected = if field.name == "cursor" {
                "str | None"
            } else {
                "int"
            };
            if field.binding == "positional_only"
                || field.annotation.as_deref().is_some_and(|t| t != expected)
            {
                return Err(format!(
                    "{name} must accept cursor (text or None) and limit (integer) by keyword."
                ));
            }
        } else if field.required {
            return Err(format!(
                "Choose a reader callable without inputs or with cursor and limit for {name}."
            ));
        }
    }
    // The runtime calls paged readers with keyword arguments and requires
    // a Page back. Unpaged readers must return a list or tuple of rows.
    if let Some(annotation) = f.returns.as_deref() {
        let outer = match annotation {
            Expr::Subscript(sub) => sub.value.as_ref(),
            other => other,
        };
        let kind = match outer {
            Expr::Name(n) => n.id.as_str(),
            Expr::Attribute(a) if matches!(a.value.as_ref(),Expr::Name(n) if n.id=="hug" || n.id=="typing") => {
                a.attr.as_str()
            }
            _ => "",
        };
        let valid = if paged {
            kind == "Page"
        } else {
            matches!(kind, "list" | "tuple" | "List" | "Tuple")
        };
        if !valid {
            return Err(format!("Review {name}. A reader with cursor and limit must return a Page. Other readers must return a list or tuple of rows."));
        }
    }
    Ok(())
}

/// Check a single discovery result before offering it for explicit selection.
/// A matching signature cannot establish authorization or trust.
pub fn actor_candidate(source: &str, symbol: &Symbol) -> bool {
    crate::identifier(&symbol.name)
        && symbol.fields.len() == 1
        && symbol.fields[0].name == "request"
        && !symbol.is_async
        && validate(source, symbol, Role::Provider).is_ok()
}
