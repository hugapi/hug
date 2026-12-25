use crate::{source, StaticField, Symbol};
use ruff_python_ast::{
    Arguments, Expr, ModModule, Number, Operator, Parameter, Stmt, StmtFunctionDef,
};
use ruff_python_parser::Parsed;
use ruff_text_size::Ranged;
use std::path::Path;

mod checks;
mod exports;
mod hover;
mod imports;
mod script;
pub use checks::{analyze_editor, check, check_text, Diagnostic, EditorAnalysis, Span};
pub use hover::FieldHover;
pub use imports::local_imports;
pub use script::ScriptMetadata;

fn parse_source(
    path: &Path,
    text: &str,
) -> Result<(Parsed<ModModule>, Option<ScriptMetadata>), String> {
    let parsed = ruff_python_parser::parse_module(text).map_err(|error| {
        let line = 1 + newlines(&text[..error.location.start().to_usize()]);
        format!("{}:{line}: {}", path.display(), error.error)
    })?;
    let script = script::read(text, parsed.tokens()).map_err(|issue| {
        let line = 1 + newlines(&text[..issue.range.start().to_usize()]);
        format!("{}:{line}: {}", path.display(), issue.reason)
    })?;
    Ok((parsed, script))
}

/// Validate a selected script even when it only registers imported handlers.
pub fn script_metadata(file: &Path) -> Result<Option<ScriptMetadata>, String> {
    let text = source::read(file)?;
    parse_source(file, &text).map(|(_, script)| script)
}

pub(super) fn module(path: &Path, local: bool) -> Result<Vec<Symbol>, String> {
    select(path, local, |_| true)
}

pub(super) fn select(
    path: &Path,
    local: bool,
    mut wanted: impl FnMut(&str) -> bool,
) -> Result<Vec<Symbol>, String> {
    let text = source::read(path)?;
    let (parsed, script) = parse_source(path, &text)?;
    let body = &parsed.syntax().body;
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
        // Even an unrelated definition must pass the ambiguity check.
        // Only materialize documentation and type facts for requested names.
        if !wanted(name) {
            continue;
        }
        let (signature, fields) = signature(function);
        let mut warnings = exports.warnings.clone();
        if !function.decorator_list.is_empty() {
            warnings.push("Decorators may change the signature at runtime.".into());
        }
        let docstring = documentation(&function.body);
        result.push(Symbol {
            path: path.to_owned(),
            line,
            name: name.to_owned(),
            doc: docstring.trim().lines().next().unwrap_or("").to_owned(),
            docstring: docstring.to_owned(),
            signature,
            evidence: "source",
            public: exports.includes(name),
            return_type: function
                .returns
                .as_deref()
                .map(|r| annotation(r).unwrap_or_else(|| "?".into())),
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

fn documentation(body: &[Stmt]) -> &str {
    if let Some(Stmt::Expr(statement)) = body.first() {
        if let Expr::StringLiteral(doc) = statement.value.as_ref() {
            return doc.value.to_str();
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
        parameter(
            &arg.parameter,
            arg.default(),
            "positional_only",
            &mut parts,
            &mut fields,
        );
    }
    if !parts.is_empty() {
        parts.push("/".into());
    }
    for arg in &parameters.args {
        parameter(
            &arg.parameter,
            arg.default(),
            "positional_or_keyword",
            &mut parts,
            &mut fields,
        );
    }
    if let Some(arg) = &parameters.vararg {
        parameter(arg, None, "var_positional", &mut parts, &mut fields);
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
        parameter(
            &arg.parameter,
            arg.default(),
            "keyword_only",
            &mut parts,
            &mut fields,
        );
    }
    if let Some(arg) = &parameters.kwarg {
        parameter(arg, None, "var_keyword", &mut parts, &mut fields);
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
    binding: &'static str,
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
    let text = arg.annotation().filter(|_| !redact).and_then(text_metadata);
    let hint = arg.annotation().and_then(|expr| {
        if text.is_some() {
            Some("str".into())
        } else if redact && matches!(expr, Expr::Subscript(_)) {
            None
        } else {
            annotation(expr)
        }
    });
    let choices = if redact {
        vec![]
    } else {
        arg.annotation()
            .and_then(literal_choices)
            .unwrap_or_default()
    };
    let prefix = match binding {
        "var_positional" => "*",
        "var_keyword" => "**",
        _ => "",
    };
    let mut display = format!("{prefix}{name}");
    if arg.annotation.is_some() {
        display.push_str(": ");
        display.push_str(
            text.as_ref()
                .map(|t| t.display.as_str())
                .or(hint.as_deref())
                .unwrap_or("?"),
        );
    }
    let safe_default = default
        .filter(|_| !redact)
        .and_then(|expr| default_display(expr, &choices));
    if default.is_some() {
        display.push_str(" = ");
        display.push_str(safe_default.as_deref().unwrap_or("..."));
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
            Some("list[str]") => Some("repeatable_text"),
            Some("date") => Some("date"),
            Some("time") => Some("time"),
            Some("datetime") => Some("datetime-local"),
            Some("bool") if required => Some("select"),
            Some("bool") => Some("checkbox"),
            Some("float" | "int") => Some("number"),
            Some("str") => Some(text.as_ref().map_or("text", |t| t.control)),
            Some("str | None") => Some("nullable_text"),
            Some("list[str] | None") => Some("nullable_repeatable_text"),
            Some("int | None" | "float | None") => Some("nullable_number"),
            Some("bool | None") if required => Some("nullable_select"),
            Some("bool | None") => Some("nullable_checkbox"),
            Some("date | None") => Some("nullable_date"),
            Some("time | None") => Some("nullable_time"),
            Some("datetime | None") => Some("nullable_datetime-local"),
            Some(value) if value.starts_with("Literal[") => Some("select"),
            _ => None,
        }
    } else {
        None
    };
    let description = text.as_ref().map(|t| &t.display).or(kind.as_ref());
    let reason = match (description, control) {
        _ if blocked => "Secret inputs require a custom interface".into(),
        (Some(t), Some(_)) if inferred => format!("{t} inferred from default"),
        (Some(t), Some(_)) if !required => format!("{t} with a default"),
        (Some(t), Some(_)) => format!("{t} annotation"),
        _ => "Control unresolved from source".to_string(),
    };
    fields.push(StaticField {
        name: name.into(),
        annotation: kind,
        binding,
        choices,
        default: safe_default,
        required,
        reason,
        rows: text.and_then(|metadata| metadata.rows),
        control,
    });
}

fn simple_type(name: &str) -> Option<&str> {
    matches!(
        name,
        "str" | "int" | "float" | "bool" | "date" | "time" | "datetime" | "list[str]"
    )
    .then_some(name)
}

fn annotation(expr: &Expr) -> Option<String> {
    match expr {
        Expr::Name(name) => Some(name.id.to_string()),
        Expr::Subscript(sub)
            if matches!(sub.value.as_ref(),Expr::Name(n) if n.id=="list")
                && matches!(sub.slice.as_ref(),Expr::Name(n) if n.id=="str") =>
        {
            Some("list[str]".into())
        }
        Expr::NoneLiteral(_) => Some("None".into()),
        Expr::BinOp(union) if union.op == Operator::BitOr => {
            let member = match (union.left.as_ref(), union.right.as_ref()) {
                (other, Expr::NoneLiteral(_)) | (Expr::NoneLiteral(_), other)
                    if matches!(other, Expr::Name(_) | Expr::Subscript(_)) =>
                {
                    other
                }
                _ => return None,
            };
            simple_type(&annotation(member)?).map(|name| format!("{name} | None"))
        }
        Expr::StringLiteral(lit) => {
            let value = lit.value.to_str();
            match value.split_once('|').map(|(a, b)| (a.trim(), b.trim())) {
                Some((name, "None") | ("None", name)) => {
                    simple_type(name).map(|name| format!("{name} | None"))
                }
                None => simple_type(value.trim()).map(str::to_owned),
                _ => None,
            }
        }
        _ => literal_choices(expr).map(|values| format!("Literal{values:?}")),
    }
}

struct TextMetadata {
    rows: Option<u16>,
    display: String,
    control: &'static str,
}

// Only describe complete, supported metadata. Never echo argument expressions
// or assume an unknown constructor preserves the behavior of the known ones.
fn text_metadata(expr: &Expr) -> Option<TextMetadata> {
    let Expr::Subscript(sub) = expr else {
        return None;
    };
    match sub.value.as_ref() {
        Expr::Name(name) if name.id == "Annotated" => {}
        Expr::Attribute(attr)
            if attr.attr.as_str() == "Annotated"
                && matches!(attr.value.as_ref(), Expr::Name(name) if name.id == "typing") => {}
        _ => return None,
    }
    let Expr::Tuple(tuple) = sub.slice.as_ref() else {
        return None;
    };
    let [Expr::Name(base), hints @ ..] = tuple.elts.as_slice() else {
        return None;
    };
    if base.id != "str" || !(1..=2).contains(&hints.len()) {
        return None;
    }
    let mut rule = None;
    let mut rows = None;
    for hint in hints {
        let Expr::Call(call) = hint else { return None };
        match checks::member(call)? {
            name @ ("Email" | "NonEmpty") if rule.is_none() && call.arguments.is_empty() => {
                rule = Some(name);
            }
            "TextArea" if rows.is_none() => rows = Some(textarea_rows(&call.arguments)?),
            _ => return None,
        }
    }
    let control = match (rule, rows) {
        (Some("Email"), Some(_)) => return None,
        (Some("Email"), None) => "email",
        (_, Some(_)) => "textarea",
        _ => "text",
    };
    let mut display = String::from("Annotated[str");
    if let Some(rule) = rule {
        display.push_str(&format!(", hug.{rule}()"));
    }
    if let Some(rows) = rows {
        display.push_str(&format!(", hug.TextArea(rows={rows})"));
    }
    display.push(']');
    Some(TextMetadata {
        display,
        control,
        rows,
    })
}

fn textarea_rows(arguments: &Arguments) -> Option<u16> {
    let value = match (arguments.args.as_slice(), arguments.keywords.as_slice()) {
        ([], []) => return Some(4),
        ([value], []) => value,
        ([], [kw]) if kw.arg.as_deref() == Some("rows") => &kw.value,
        _ => return None,
    };
    let Expr::NumberLiteral(number) = value else {
        return None;
    };
    let Number::Int(rows) = &number.value else {
        return None;
    };
    rows.as_u16().filter(|n| *n > 0)
}

fn literal_choices(expr: &Expr) -> Option<Vec<String>> {
    let Expr::Subscript(sub) = expr else {
        return None;
    };
    if !matches!(sub.value.as_ref(), Expr::Name(n) if n.id == "Literal") {
        return None;
    }
    let elts = match sub.slice.as_ref() {
        Expr::Tuple(tuple) => tuple.elts.as_slice(),
        single => std::slice::from_ref(single),
    };
    elts.iter()
        .map(|e| match e {
            Expr::StringLiteral(lit) => Some(lit.value.to_string()),
            _ => None,
        })
        .collect()
}

fn default_display(expr: &Expr, choices: &[String]) -> Option<String> {
    Some(match expr {
        Expr::BooleanLiteral(b) => if b.value { "True" } else { "False" }.into(),
        Expr::NoneLiteral(_) => "None".into(),
        Expr::NumberLiteral(n) => match &n.value {
            ruff_python_ast::Number::Int(i) => i.to_string(),
            ruff_python_ast::Number::Float(f) if f.is_finite() => format!("{f:?}"),
            _ => return None,
        },
        Expr::StringLiteral(lit) if choices.iter().any(|s| s == lit.value.to_str()) => {
            format!("{:?}", lit.value.to_str())
        }
        _ => return None,
    })
}
