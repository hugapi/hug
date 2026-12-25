use crate::{source, StaticField, Symbol};
use ruff_python_ast::{Expr, Parameter, Stmt, StmtFunctionDef};
use ruff_text_size::Ranged;
use std::path::Path;

mod checks;
mod exports;
mod script;
pub use checks::{check, Diagnostic, Span};
pub use script::ScriptMetadata;

pub(super) fn module(path: &Path, local: bool) -> Result<Vec<Symbol>, String> {
    let text = source::read(path)?;
    let parsed = ruff_python_parser::parse_module(&text).map_err(|error| {
        let line = 1 + newlines(&text[..error.location.start().to_usize()]);
        format!("{}:{line}: {}", path.display(), error.error)
    })?;
    let body = &parsed.syntax().body;
    let script = script::read(&text, parsed.tokens()).map_err(|issue| {
        let line = 1 + newlines(&text[..issue.range.start().to_usize()]);
        format!("{}:{line}: {}", path.display(), issue.reason)
    })?;
    let exports =
        exports::read(body).map_err(|err| format!("{}: {}", path.display(), err.reason))?;
    // A file picker must never offer two different line numbers that would
    // both resolve to the last Python binding after import.
    let mut lines = std::collections::BTreeMap::new();
    let mut result = Vec::new();
    let mut offset = 0;
    let mut line = 1;
    for statement in body {
        let Stmt::FunctionDef(function) = statement else {
            continue;
        };
        let name = function.name.as_str();
        if !exports.remains_function(name) || (!local && !exports.includes(name)) {
            continue;
        }
        let start = function.name.start().to_usize();
        line += newlines(&text[offset..start]);
        offset = start;
        if let Some(first) = lines.insert(name, line) {
            return Err(format!(
                "{} defines {name} at lines {first} and {line}. Give the functions distinct names.",
                path.display()
            ));
        }
        let (signature, fields) = signature(function);
        let mut warnings = exports.warnings.clone();
        if !function.decorator_list.is_empty() {
            warnings.push("Decorators may change the signature at runtime.".into());
        }
        result.push(Symbol {
            path: path.to_owned(),
            line,
            name: name.to_owned(),
            doc: summary(&function.body).to_owned(),
            signature,
            is_async: function.is_async,
            fields,
            warnings,
            script: script.clone(),
        });
    }
    Ok(result)
}

fn newlines(text: &str) -> usize {
    text.as_bytes()
        .iter()
        .filter(|&&byte| byte == b'\n')
        .count()
}

fn summary(body: &[Stmt]) -> &str {
    if let Some(Stmt::Expr(statement)) = body.first() {
        if let Expr::StringLiteral(doc) = statement.value.as_ref() {
            return doc.value.to_str().trim().lines().next().unwrap_or("");
        }
    }
    ""
}

// Render only supported facts. Copying an entire signature from source would
// expose private arguments, inline comments and executable default expressions.
fn signature(function: &StmtFunctionDef) -> (String, Vec<StaticField>) {
    let parameters = &function.parameters;
    let mut parts = vec![];
    let mut fields = vec![];
    for arg in &parameters.posonlyargs {
        parameter(&arg.parameter, arg.default(), "", &mut parts, &mut fields);
    }
    if !parts.is_empty() {
        parts.push("/".into());
    }
    for arg in &parameters.args {
        parameter(&arg.parameter, arg.default(), "", &mut parts, &mut fields);
    }
    if let Some(arg) = &parameters.vararg {
        parameter(arg, None, "*", &mut parts, &mut fields);
    }
    if !parameters
        .vararg
        .as_ref()
        .is_some_and(|arg| !arg.name.starts_with('_'))
        && parameters
            .kwonlyargs
            .iter()
            .any(|p| !p.name().starts_with('_'))
    {
        parts.push("*".into());
    }
    for arg in &parameters.kwonlyargs {
        parameter(&arg.parameter, arg.default(), "", &mut parts, &mut fields);
    }
    if let Some(arg) = &parameters.kwarg {
        parameter(arg, None, "**", &mut parts, &mut fields);
    }
    let mut signature = format!("({})", parts.join(", "));
    if let Some(result) = &function.returns {
        signature.push_str(" -> ");
        signature.push_str(&annotation(result).unwrap_or_else(|| "?".into()));
    }
    (signature, fields)
}

fn parameter(
    arg: &Parameter,
    default: Option<&Expr>,
    prefix: &str,
    parts: &mut Vec<String>,
    fields: &mut Vec<StaticField>,
) {
    let name = arg.name.as_str();
    if name.starts_with('_') {
        return;
    }
    // A Literal may repeat a secret default. Redact before deriving the
    // signature, field description or explanation from the annotation.
    let lower = name.to_lowercase();
    let blocked = [
        "password",
        "token",
        "secret",
        "credential",
        "api_key",
        "apikey",
        "passphrase",
        "passcode",
        "passwd",
    ]
    .iter()
    .any(|word| lower.contains(word))
        || lower
            .split('_')
            .any(|word| matches!(word, "pin" | "otp" | "pwd"));
    // A generic key remains usable as an input, but omit its values.
    let redact = blocked || lower.split('_').any(|word| word == "key");
    let hint = arg.annotation().and_then(|expr| {
        if redact && matches!(expr, Expr::Subscript(_)) {
            None
        } else {
            annotation(expr)
        }
    });
    let mut display = format!("{prefix}{name}");
    if arg.annotation.is_some() {
        display.push_str(": ");
        display.push_str(hint.as_deref().unwrap_or("?"));
    }
    if let Some(default) = default {
        display.push_str(" = ");
        if redact {
            display.push_str("...");
        } else {
            display.push_str(&default_display(default));
        }
    }
    parts.push(display);

    let required = default.is_none() && prefix.is_empty();
    let inferred = arg.annotation.is_none();
    let kind = if inferred {
        match default {
            Some(Expr::BooleanLiteral(_)) => Some("bool".into()),
            Some(Expr::StringLiteral(_)) => Some("str".into()),
            Some(Expr::NumberLiteral(number)) if number.value.is_int() => Some("int".into()),
            Some(Expr::NumberLiteral(number)) if number.value.is_float() => Some("float".into()),
            _ => None,
        }
    } else {
        hint
    };
    let control = if prefix.is_empty() && !blocked {
        match kind.as_deref() {
            Some("bool") if required => Some("select"),
            Some("bool") => Some("checkbox"),
            Some("float" | "int") => Some("number"),
            Some("str") => Some("text"),
            Some(value) if value.starts_with("Literal[") => Some("select"),
            _ => None,
        }
    } else {
        None
    };
    let reason = match (&kind, control) {
        _ if blocked => "Secret inputs require a custom interface".into(),
        (Some(t), Some(_)) if inferred => format!("{t} inferred from default"),
        (Some(t), Some(_)) if !required => format!("{t} with a default"),
        (Some(t), Some(_)) => format!("{t} annotation"),
        _ => "Control unresolved from source".to_string(),
    };
    fields.push(StaticField {
        name: name.into(),
        annotation: kind,
        required,
        reason,
        control,
    });
}

fn annotation(expr: &Expr) -> Option<String> {
    match expr {
        Expr::Name(name) => Some(name.id.to_string()),
        Expr::NoneLiteral(_) => Some("None".into()),
        Expr::StringLiteral(lit)
            if matches!(lit.value.to_str(), "str" | "float" | "int" | "bool") =>
        {
            Some(lit.value.to_string())
        }
        Expr::Subscript(sub) if matches!(sub.value.as_ref(), Expr::Name(n) if n.id == "Literal") => {
            let elts = match sub.slice.as_ref() {
                Expr::Tuple(tuple) => tuple.elts.as_slice(),
                single => std::slice::from_ref(single),
            };
            let values = elts
                .iter()
                .map(|e| match e {
                    Expr::StringLiteral(lit) => Some(format!("{:?}", lit.value.to_str())),
                    _ => None,
                })
                .collect::<Option<Vec<_>>>()?;
            Some(format!("Literal[{}]", values.join(", ")))
        }
        _ => None,
    }
}

fn default_display(expr: &Expr) -> String {
    match expr {
        Expr::BooleanLiteral(b) => if b.value { "True" } else { "False" }.into(),
        Expr::NoneLiteral(_) => "None".into(),
        Expr::NumberLiteral(n) => match &n.value {
            ruff_python_ast::Number::Int(i) => i.to_string(),
            ruff_python_ast::Number::Float(f) if f.is_finite() => format!("{f:?}"),
            _ => "...".into(),
        },
        _ => "...".into(),
    }
}
