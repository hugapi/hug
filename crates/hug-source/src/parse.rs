use crate::{source, StaticField, Symbol};
use ruff_python_ast::{
    Arguments, Expr, ModModule, Number, Operator, Stmt, StmtFunctionDef, UnaryOp,
};
use ruff_python_parser::Parsed;
use ruff_text_size::Ranged;
use std::path::Path;

mod adjacent;
pub use adjacent::inspect_adjacent;
pub(crate) mod aliases;
mod bindings;
mod bounds;
mod checks;
pub(crate) mod commands;
mod composition;
mod dependencies;
mod enums;
mod exports;
mod files;
mod hover;
mod layouts;
pub use layouts::{
    actor_provider, ambiguous_module, numeric_page_path, numeric_pages_from_text, pages,
    pages_from_text, pages_in_workspace, pages_with_actor_in_workspace, stable_binding,
    ActorControl, ActorPageLayout, ActorReference, ByteSpan, LayoutNode, LayoutProperty,
    NumericPage, PageLayout, RowEdit,
};
pub use layouts::{
    control_section_catalog, table_section_catalog, FormSection, TableSection, TableSectionCatalog,
};
pub use layouts::{section_catalog, sections_in_workspace, Section, SectionCatalog, SectionUse};
mod imports;
#[path = "modeling.rs"]
pub mod modeling;
mod outputs;
mod prose;
mod records;
mod script;
mod security;
pub mod storage;
mod surfaces;
use checks::siblings::Inputs;
pub use checks::{
    analyze_editor, analyze_editor_workspace, check, check_report, check_text, check_with_examples,
    CheckedComposition, Diagnostic, EditorAnalysis, Span, StorageField,
};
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

/// Recognize direct page registrations on local functions, including private
/// and unexported ones. This selects an application launch, without claiming
/// a usable root route, inspecting the page body or exposing its name.
pub fn has_page_declaration(path: &Path) -> Result<bool, String> {
    has_page_declaration_from_text(path, &source::read(path)?)
}

/// Inspect a supplied revision without reopening the source or invoking Python.
pub fn has_page_declaration_from_text(path: &Path, text: &str) -> Result<bool, String> {
    let (parsed, _) = parse_source(path, text)?;
    Ok(surfaces::registration(path, &parsed.syntax().body, Inputs::Isolated) == Registration::Page)
}

/// Include registrations on private functions without exposing their names.
pub fn has_registration(path: &Path) -> Result<bool, String> {
    let (parsed, _) = parse_source(path, &source::read(path)?)?;
    Ok(
        surfaces::registration(path, &parsed.syntax().body, Inputs::Disk)
            != Registration::Undeclared,
    )
}

pub(super) fn module(path: &Path, local: bool) -> Result<Vec<Symbol>, String> {
    select(path, local, |_| true)
}

pub(super) fn select(
    path: &Path,
    local: bool,
    wanted: impl FnMut(&str) -> bool,
) -> Result<Vec<Symbol>, String> {
    select_text(path, &source::read(path)?, local, wanted, Inputs::Disk)
}

/// Inspect the declared public functions in one supplied project revision.
/// The path labels evidence only. There is no filesystem or Python access.
pub fn symbols_from_text(path: &Path, text: &str) -> Result<Vec<Symbol>, String> {
    select_text(path, text, false, |_| true, Inputs::Isolated)
}

/// Return public functions and the presence of an authored page, including
/// unexported pages, from the same source revision and parser pass.
pub fn module_from_text(path: &Path, text: &str) -> Result<(Vec<Symbol>, bool), String> {
    let (symbols, registration) = declarations_from_text(path, text, Inputs::Isolated)?;
    Ok((symbols, registration == Registration::Page))
}

/// Direct declarations only. Undeclared modules still require live checks.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Registration {
    Undeclared,
    Page,
    Other,
}

/// Include registrations on private functions without publishing their names.
pub fn declarations(path: &Path) -> Result<(Vec<Symbol>, Registration), String> {
    declarations_from_text(path, &source::read(path)?, Inputs::Disk)
}

fn declarations_from_text(
    path: &Path,
    text: &str,
    inputs: Inputs<'_>,
) -> Result<(Vec<Symbol>, Registration), String> {
    let (parsed, script) = parse_source(path, text)?;
    let body = &parsed.syntax().body;
    let symbols = select_body(path, text, body, script, false, |_| true, (inputs, None))?;
    Ok((symbols, surfaces::registration(path, body, inputs)))
}

/// Review explicitly named forms whose example decorators only validate
/// with adjacent types. Never add them to automatic module sections.
pub fn adjacent_example_forms(path: &Path, raw: &[Symbol]) -> Option<Vec<String>> {
    let candidates: std::collections::BTreeSet<_> = raw
        .iter()
        .filter(|s| !s.library_bindable && !s.warnings.is_empty() && !s.has_private_input)
        .map(|s| s.name.as_str())
        .collect();
    if candidates.is_empty() {
        return None;
    }
    let text = source::read(path).ok()?;
    let (parsed, script) = parse_source(path, &text).ok()?;
    let body = adjacent::example_body(path, &parsed.syntax().body)?;
    let symbols = select_body(
        path,
        &text,
        &body,
        script,
        false,
        |name| candidates.contains(name),
        (Inputs::Disk, None),
    )
    .ok()?;
    Some(
        symbols
            .into_iter()
            .filter(|s| {
                s.examples.iter().any(|e| e.source == "decorator")
                    && crate::adaptive::exclusion(s).is_none()
            })
            .map(|s| s.name)
            .collect(),
    )
}

/// File-level input and storage declarations from the same parsed revision.
pub fn inspect_data(
    root: &Path,
    file: &Path,
) -> Result<(Vec<crate::Symbol>, Vec<StorageField>), String> {
    let path = crate::python_file(root, file)?;
    let text = source::read(&path)?;
    let (parsed, script) = parse_source(&path, &text)?;
    let body = &parsed.syntax().body;
    let symbols = select_body(
        &path,
        &text,
        body,
        script,
        false,
        |_| true,
        (Inputs::Disk, None),
    )?;
    let mut fields = vec![];
    if text.contains("collection") && text.contains("dataclass") {
        let exports = exports::read(body).map_err(|e| e.reason.to_string())?;
        let mut bindings = None;
        let hints = aliases::collect(body, &exports, &mut bindings);
        fields = checks::storage::collect(
            body,
            &exports,
            &hints,
            bindings.get_or_insert_with(|| bindings::Names::collect(body)),
            |_, _, _, _| {},
        );
    }
    Ok((symbols, fields))
}

pub(super) fn index(
    path: &Path,
    classes: &mut Vec<crate::ClassDeclaration>,
) -> Result<Vec<Symbol>, String> {
    // This inventory is for inspection only. Discover and register from
    // source as before, regardless of adjacent type information.
    let text = source::read(path)?;
    let (parsed, script) = parse_source(path, &text)?;
    let body = &parsed.syntax().body;
    let mut raw = select_body(
        path,
        &text,
        body,
        script.clone(),
        false,
        |_| true,
        (Inputs::Disk, Some(classes)),
    )?;
    let Some(typed) = adjacent::example_body(path, body) else {
        return Ok(raw);
    };
    // A rejected hint must not make the underlying module disappear.
    if let Ok(checked) = select_body(
        path,
        &text,
        &typed,
        script,
        false,
        |_| true,
        (Inputs::Disk, None),
    ) {
        for (original, mut symbol) in raw.iter_mut().zip(checked) {
            if original.name == symbol.name
                && original.line == symbol.line
                && original.public
                && !original.has_private_input
                && original.evidence == "source"
            {
                adjacent::mark_fields(&mut symbol, original);
                *original = symbol;
            }
        }
    }
    Ok(raw)
}

fn select_text(
    path: &Path,
    text: &str,
    local: bool,
    wanted: impl FnMut(&str) -> bool,
    inputs: Inputs<'_>,
) -> Result<Vec<Symbol>, String> {
    let (parsed, script) = parse_source(path, text)?;
    select_body(
        path,
        text,
        &parsed.syntax().body,
        script,
        local,
        wanted,
        (inputs, None),
    )
}

fn select_body(
    path: &Path,
    text: &str,
    body: &[Stmt],
    script: Option<ScriptMetadata>,
    local: bool,
    mut wanted: impl FnMut(&str) -> bool,
    (inputs, mut classes): (Inputs<'_>, Option<&mut Vec<crate::ClassDeclaration>>),
) -> Result<Vec<Symbol>, String> {
    let exports =
        exports::read(body).map_err(|err| format!("{}: {}", path.display(), err.reason))?;
    // A file picker must never offer two different line numbers that would
    // both resolve to the last Python binding after import.
    let helpers = composition::helpers(body);
    let mut evidence = None;
    let mut lines = std::collections::BTreeMap::new();
    let mut result = Vec::new();
    let mut offset = 0;
    let mut line = 1;
    for statement in body {
        if let (Some(found), Stmt::ClassDef(c)) = (&mut classes, statement) {
            if exports.public_class(c) {
                let start = c.name.start().to_usize();
                line += newlines(&text[offset..start]);
                offset = start;
                found.push(crate::ClassDeclaration {
                    path: path.to_owned(),
                    name: c.name.to_string(),
                    line,
                });
            }
        }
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
        let (hints, registered, hug_import, security) = evidence.get_or_insert_with(|| {
            let mut bindings = None;
            (
                aliases::collect(body, &exports, &mut bindings),
                surfaces::registrations(
                    body,
                    &mut bindings,
                    false,
                    surfaces::imported_groups(path, body, inputs, None),
                ),
                surfaces::hug_import(body, &mut bindings, false).map(|i| body[i].start()),
                if text.contains("requires") {
                    security::collect(body, &mut bindings)
                } else {
                    Default::default()
                },
            )
        });
        // An exact local target may inspect setup just like a private helper,
        // but it cannot turn that setup into an inferred public surface.
        let authored_surfaces = registered.surfaces.remove(name).unwrap_or_default();
        let setup = registered.callbacks.contains(name) && authored_surfaces.is_empty();
        if !local && (setup || helpers.contains(name) && authored_surfaces.is_empty()) {
            continue;
        }
        let public = exports.includes(name) && !setup;
        let (signature, mut fields) = signature_with_aliases(function, hints);
        let composition = composition::expand(function, body, hints, &mut fields);
        files::restrict(&mut fields, !authored_surfaces.is_empty());
        let mut warnings = exports.warnings.clone();
        if let Some(reason) = composition.as_ref().and_then(|c| c.unresolved.as_ref()) {
            warnings.push(reason.clone());
        }
        let docstring = documentation(&function.body);
        let mut return_description = function
            .returns
            .as_deref()
            .and_then(|r| prose::description(r, hints));
        prose::fallback(docstring, &mut fields, &mut return_description);
        let examples = if public {
            crate::examples::collect(
                function,
                &fields,
                docstring,
                text,
                hug_import.is_some_and(|start| start < function.start()),
                hints,
                &mut warnings,
            )
        } else {
            vec![]
        };
        if function.decorator_list.iter().any(|d| matches!(&d.expression, Expr::Call(call) if checks::member(call) == Some("require"))) {
            warnings.push("A hug.require predicate is opaque to source inspection. Hug checks it only on submission.".into());
        }
        if function.decorator_list.iter().any(
            |d| matches!(&d.expression, Expr::Call(call) if checks::member(call) == Some("ensure")),
        ) {
            warnings.push("A hug.ensure postcondition is opaque to source inspection. Review the result check before trusted execution.".into());
        }
        // Only resolved examples and fixed relationships preserve the
        // signature. Opaque wrappers still need a trusted check.
        let dependencies = dependencies::count(&fields);
        let known = function
            .decorator_list
            .iter()
            .filter(|d| {
                composition.is_some()
                    && hug_import.is_some_and(|start| start < function.start())
                    && matches!(
                        d.expression.as_call_expr().and_then(checks::member),
                        Some("inject" | "managed")
                    )
            })
            .count();
        if function.decorator_list.len()
            != dependencies
                + known
                + examples
                    .iter()
                    .filter(|case| case.source == "decorator")
                    .count()
        {
            warnings.push("Decorators may change the signature at runtime.".into());
        }
        let output = hints.outputs.get(&function.start());
        result.push(Symbol {
            path: path.to_owned(),
            line,
            placeholder_line: if public && function.decorator_list.is_empty() {
                placeholder(&function.body).map(|at| line + newlines(&text[start..at]))
            } else {
                None
            },
            name: name.to_owned(),
            examples,
            library_bindable: !setup
                && function.decorator_list.is_empty()
                && authored_surfaces.is_empty()
                && function.parameters.vararg.is_none()
                && function.parameters.kwarg.is_none()
                && !function
                    .parameters
                    .iter()
                    .any(|p| p.name().starts_with('_') || hide_default(p.name())),
            example_eligible: public
                && authored_surfaces.is_empty()
                && !function
                    .parameters
                    .iter()
                    .any(|p| p.name().starts_with('_') || hide_default(p.name()))
                && fields.iter().all(|f| {
                    f.control.is_some()
                        && !f.reference
                        && !f.has_file_hint()
                        && !f.name.contains('.')
                }),
            doc: docstring
                .trim()
                .lines()
                .next()
                .filter(|line| !line.starts_with(">>>"))
                .unwrap_or("")
                .to_owned(),
            docstring: docstring.to_owned(),
            signature,
            composition,
            evidence: "source",
            public,
            return_description,
            return_type: return_annotation(function, hints),
            output_fields: output.map(|(_, fields)| fields.to_vec()),
            visual_list: hints.records.lists.remove(&function.start()),
            is_async: function.is_async,
            fields,
            requires_private_input: requires_private_input(function),
            has_private_input: function
                .parameters
                .iter()
                .any(|p| p.name().starts_with('_')),
            authored_surfaces,
            authored_security: security.remove(name).unwrap_or_default(),
            warnings,
            script: script.clone(),
        });
    }
    Ok(result)
}

fn placeholder(body: &[Stmt]) -> Option<usize> {
    let statement = match body {
        [Stmt::Raise(raise)] => raise,
        [Stmt::Expr(doc), Stmt::Raise(raise)] if doc.value.is_string_literal_expr() => raise,
        _ => return None,
    };
    if statement.cause.is_some() {
        return None;
    }
    let name = match statement.exc.as_deref()? {
        Expr::Name(name) => name,
        Expr::Call(call) if call.arguments.is_empty() => call.func.as_name_expr()?,
        _ => return None,
    };
    (name.id == "NotImplementedError").then(|| statement.start().to_usize())
}

fn requires_private_input(function: &StmtFunctionDef) -> bool {
    function
        .parameters
        .iter()
        .any(|arg| arg.name().starts_with('_') && arg.default().is_none())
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

fn return_annotation(function: &StmtFunctionDef, aliases: &aliases::Aliases<'_>) -> Option<String> {
    function.returns.as_deref().map(|r| {
        let r = prose::bare(r, aliases);
        aliases
            .outputs
            .get(&function.start())
            .map(|(ty, _)| ty.clone())
            .or_else(|| bounds::read(r, aliases).map(|rule| rule.annotation()))
            .or_else(|| annotation(r))
            .unwrap_or_else(|| "?".into())
    })
}

// Render only supported facts. Copying an entire signature from source would
// expose private arguments, inline comments and executable default expressions.
fn signature_with_aliases(
    function: &StmtFunctionDef,
    aliases: &aliases::Aliases<'_>,
) -> (String, Vec<StaticField>) {
    let parameters = &function.parameters;
    let mut parts = vec![];
    let mut fields = vec![];
    for arg in &parameters.posonlyargs {
        parameter(
            arg.parameter.name.as_str(),
            arg.parameter.annotation(),
            arg.default(),
            "positional_only",
            aliases,
            &mut parts,
            &mut fields,
        );
    }
    if !parts.is_empty() {
        parts.push("/".into());
    }
    for arg in &parameters.args {
        parameter(
            arg.parameter.name.as_str(),
            arg.parameter.annotation(),
            arg.default(),
            "positional_or_keyword",
            aliases,
            &mut parts,
            &mut fields,
        );
    }
    if let Some(arg) = &parameters.vararg {
        parameter(
            arg.name.as_str(),
            arg.annotation(),
            None,
            "var_positional",
            aliases,
            &mut parts,
            &mut fields,
        );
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
            arg.parameter.name.as_str(),
            arg.parameter.annotation(),
            arg.default(),
            "keyword_only",
            aliases,
            &mut parts,
            &mut fields,
        );
    }
    if let Some(arg) = &parameters.kwarg {
        parameter(
            arg.name.as_str(),
            arg.annotation(),
            None,
            "var_keyword",
            aliases,
            &mut parts,
            &mut fields,
        );
    }
    let mut signature = format!("({})", parts.join(", "));
    if let Some(result) = return_annotation(function, aliases) {
        signature.push_str(" -> ");
        signature.push_str(&result);
    }
    if !function.decorator_list.is_empty()
        || parameters.vararg.is_some()
        || parameters.kwarg.is_some()
    {
        for field in &mut fields {
            field.trusted_literal = false;
        }
    }
    if aliases.hug.is_some_and(|start| start < function.start()) {
        for decorator in &function.decorator_list {
            if let Expr::Call(call) = &decorator.expression {
                dependencies::apply(call, &mut fields);
            }
        }
    }
    (signature, fields)
}

/// Whether source tooling should omit a field's default from display.
pub fn hide_default(name: &str) -> bool {
    redaction(name).1
}

// Keep these words equal to python/_hug_dev/_sensitive.py. The shared corpus compares them.
fn redaction(name: &str) -> (bool, bool) {
    let lower = name.to_lowercase().replace('.', "_");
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
    (blocked, redact)
}

fn parameter(
    name: &str,
    ty: Option<&Expr>,
    default: Option<&Expr>,
    binding: &'static str,
    aliases: &aliases::Aliases<'_>,
    parts: &mut Vec<String>,
    fields: &mut Vec<StaticField>,
) {
    if name.starts_with('_') {
        return;
    }
    // A Literal may repeat a secret default. Redact before deriving the
    // signature, field description or explanation from the annotation.
    let (blocked, redact) = redaction(name);
    let prose = ty
        .filter(|_| !redact)
        .and_then(|e| prose::description(e, aliases));
    let ty = ty.map(|e| if redact { e } else { prose::bare(e, aliases) });
    let nullable = ty.and_then(nullable_member);
    let base = nullable
        .or(ty)
        .map(|e| if redact { e } else { prose::bare(e, aliases) });
    let is_reference = !redact && base.is_some_and(|expr| reference(expr, aliases));
    let bounds = base
        .filter(|_| !redact)
        .and_then(|expr| bounds::read(expr, aliases));
    let suffix = if nullable.is_some() { " | None" } else { "" };
    let rule_display = bounds
        .as_ref()
        .map(|rule| format!("{}{suffix}", rule.annotation()));
    let alias = match base {
        Some(Expr::Name(n)) if !redact => aliases
            .values
            .get(n.id.as_str())
            .copied()
            .filter(|value| value.end() < n.start()),
        _ => None,
    };
    let text = base
        .filter(|_| !redact)
        .and_then(|expr| {
            if let Some((exact, _)) = modeling::unique_text(alias.unwrap_or(expr), aliases) {
                return Some(TextMetadata {
                    display: if exact {
                        "Annotated[str, hug.Unique()]"
                    } else {
                        "Annotated[str, hug.Unique(case_sensitive=False)]"
                    }
                    .into(),
                    rows: None,
                    control: "text",
                    validation: "plain",
                });
            }
            text_metadata(expr)
        })
        .map(|mut text| {
            if nullable.is_some() {
                text.display.push_str(" | None");
            }
            text
        });
    let file_hint = base.is_some_and(files::hinted);
    let file = ty
        .filter(|_| !redact)
        .and_then(|expr| files::metadata(expr, aliases));
    let file_display = file.as_ref().map(files::display);
    let mut hint = ty.and_then(|expr| {
        if is_reference {
            return Some(format!("int{suffix}"));
        }
        if let Some(rule) = &bounds {
            return Some(format!("{}{suffix}", rule.scalar));
        }
        if file.is_some() {
            return Some("bytes".into());
        }
        if text.is_some() {
            let name = if nullable.is_some() {
                "str | None"
            } else {
                "str"
            };
            Some(name.into())
        } else if redact && matches!(base, Some(Expr::Subscript(_))) {
            None
        } else {
            aliases
                .records
                .row_annotation(expr, aliases)
                .or_else(|| annotation(expr))
                .or_else(|| {
                    let name = annotation(base?)?;
                    Some(format!("{name}{suffix}"))
                })
        }
    });
    let decimal = base.is_some_and(|e| aliases.constructor(e, "Decimal"));
    if decimal {
        hint = Some(format!("Decimal{suffix}"));
    }
    let enumeration = base
        .filter(|_| !redact)
        .and_then(|expr| aliases.enums.get(expr));
    let enum_choice = base.and_then(|expr| default.and_then(|d| aliases.enums.member(expr, d)));
    let valid_enum = enumeration.filter(|_| {
        default.is_none()
            || enum_choice.is_some()
            || (nullable.is_some() && matches!(default, Some(Expr::NoneLiteral(_))))
    });
    if valid_enum.is_some() {
        if let Some(Expr::Name(n)) = base {
            hint = Some(format!("{}{suffix}", n.id));
        }
    }
    let choices = alias
        .or(base)
        .filter(|_| !redact)
        .and_then(literal_choices)
        .or_else(|| valid_enum.map(|def| def.choices.clone()))
        .unwrap_or_default();
    let resolved = if alias.is_some() && !choices.is_empty() {
        let suffix = if nullable.is_some() { " | None" } else { "" };
        if let Some(Expr::Name(name)) = base {
            hint = Some(format!("{}{suffix}", name.id));
        }
        Some(format!("Literal{choices:?}{suffix}"))
    } else {
        None
    };
    let prefix = match binding {
        "var_positional" => "*",
        "var_keyword" => "**",
        _ => "",
    };
    let mut display = format!("{prefix}{name}");
    if ty.is_some() {
        display.push_str(": ");
        display.push_str(
            text.as_ref()
                .map(|t| t.display.as_str())
                .or(rule_display.as_deref())
                .or(file_display.as_deref())
                .or(hint.as_deref())
                .or(resolved.as_deref())
                .unwrap_or("?"),
        );
    }
    let visible = default.filter(|_| !redact);
    let choice = match visible {
        Some(Expr::StringLiteral(lit)) => choices.iter().position(|s| s == lit.value.to_str()),
        _ => None,
    };
    let decimal_default = visible
        .filter(|_| decimal)
        .and_then(|expr| crate::examples::constructor("Decimal", expr, aliases));
    let safe_default = visible.and_then(|expr| {
        if let Some((_, text)) = &decimal_default {
            return Some(format!("Decimal({text:?})"));
        }
        if let (Some(_), Some(_), Expr::Attribute(a)) = (valid_enum, enum_choice, expr) {
            let Expr::Name(n) = a.value.as_ref() else {
                return None;
            };
            return Some(format!("{}.{}", n.id, a.attr));
        }
        default_display(expr, choice.is_some())
    });
    // Keep the resolved index separate from the quoted display spelling.
    let default_choice = choice.filter(|_| {
        matches!(visible, Some(Expr::StringLiteral(lit)) if !lit.value.is_implicit_concatenated())
    }).or(valid_enum.and(enum_choice));
    if default.is_some() {
        display.push_str(" = ");
        display.push_str(safe_default.as_deref().unwrap_or("..."));
    }
    parts.push(display);

    let required = default.is_none() && prefix.is_empty();
    if required {
        if let Some(leaves) = ty.and_then(|ty| aliases.records.expand(ty, name)) {
            fields.extend(leaves);
            return;
        }
    }
    let inferred = ty.is_none();
    // A generic key can select a control by type without revealing its value.
    let literal_default = default.filter(|_| !blocked).and_then(|expr| match expr {
        Expr::NoneLiteral(_) => Some("None"),
        _ if decimal_default.is_some() => Some("Decimal"),
        _ => literal(expr),
    });
    let kind = if inferred {
        literal_default
            .filter(|ty| *ty != "None")
            .map(str::to_owned)
    } else {
        resolved.or(hint)
    };
    let control = if prefix.is_empty() && !blocked && (!file_hint || file.is_some()) {
        match kind.as_deref() {
            Some("bytes") if file.is_some() && required => Some("file"),
            Some(t) if scalar_sequence(t) && required => Some("repeatable_text"),
            Some("Decimal") if decimal => Some("text"),
            Some("Decimal | None") if decimal => Some("nullable_text"),
            Some("date") => Some("date"),
            Some("time") => Some("time"),
            Some("datetime") => Some("datetime-local"),
            Some("bool") if required => Some("select"),
            Some("bool") => Some("checkbox"),
            Some("float" | "int") => Some("number"),
            Some("str") => Some(text.as_ref().map_or("text", |t| t.control)),
            Some("str | None") => Some(match text.as_ref().map(|t| t.control) {
                Some("email") => "nullable_email",
                Some("textarea") => "nullable_textarea",
                _ => "nullable_text",
            }),
            Some(t)
                if t.strip_suffix(" | None").is_some_and(scalar_sequence)
                    && (required || literal_default == Some("None")) =>
            {
                Some("nullable_repeatable_text")
            }
            Some("int | None" | "float | None") => Some("nullable_number"),
            Some("bool | None") if required => Some("nullable_select"),
            Some("bool | None") => Some("nullable_checkbox"),
            Some("date | None") => Some("nullable_date"),
            Some("time | None") => Some("nullable_time"),
            Some("datetime | None") => Some("nullable_datetime-local"),
            Some(_) if !choices.is_empty() && nullable.is_some() => Some("nullable_select"),
            Some(_) if !choices.is_empty() => Some("select"),
            _ => None,
        }
    } else {
        None
    };
    let description = text
        .as_ref()
        .map(|t| &t.display)
        .or(rule_display.as_ref())
        .or(file_display.as_ref())
        .or(kind.as_ref());
    let reason = match (description, control) {
        _ if is_reference => "Explicit record reference. Search after launch or enter a current record ID.".into(),
        _ if blocked => "Secret inputs require a custom interface".into(),
        _ if file_hint && file.is_none() => "Unresolved hug.File hint. Use Annotated[bytes, hug.File(max_bytes=24_000)] with a limit from 1 to 49,152 and an optional MIME hint such as image/png.".into(),
        _ if file.is_some() && !required => {
            "Use a required hug.File input without a default.".into()
        }
        (Some(t), None) if default.is_some() && scalar_sequence(t.trim_end_matches(" | None")) => {
            "Cannot infer a repeated control with this default. Omit the default or use a nullable collection with default None.".into()
        }
        (Some(t), Some(_)) if inferred => format!("{t} inferred from default"),
        (Some(t), Some(_)) if !required => format!("{t} with a default"),
        (Some(t), Some(_)) => format!("{t} annotation"),
        _ => "Control unresolved from source".to_string(),
    };
    let validation = if control.is_some() && matches!(kind.as_deref(), Some("str" | "str | None")) {
        match &text {
            None => Some("plain"),
            Some(metadata) if base.is_some_and(|expr| aliases.trusted_text(expr)) => {
                Some(metadata.validation)
            }
            _ => None,
        }
    } else {
        None
    };
    fields.push(StaticField {
        description: prose,
        type_source: None,
        item_fields: Vec::new(),
        name: name.into(),
        reference: is_reference,
        duration_unit: base
            .filter(|_| !redact)
            .and_then(|ty| bounds::duration(ty, aliases)),
        requires_positive: None,
        requirement: None,
        raw_text_eligible: required && ty.is_none() && !redact && !name.contains('.'),
        literal_default,
        inferred_from_default: inferred && kind.is_some(),
        annotation: kind,
        binding,
        choices,
        default: safe_default,
        default_choice,
        trusted_literal: default_choice.is_some()
            && alias
                .or(base)
                .is_some_and(|expr| aliases.trusted_literal(expr)),
        required,
        reason,
        rows: text.and_then(|metadata| metadata.rows),
        file,
        file_hint,
        control,
        bounds,
        validation,
    });
    if required && !redact {
        if let Some(ty) = ty {
            aliases
                .records
                .apply_rows(ty, fields.last_mut().unwrap(), aliases);
        }
    }
}

pub(crate) fn literal(expr: &Expr) -> Option<&'static str> {
    let number = match expr {
        Expr::BooleanLiteral(_) => return Some("bool"),
        Expr::StringLiteral(_) => return Some("str"),
        Expr::UnaryOp(unary) if matches!(unary.op, UnaryOp::USub | UnaryOp::UAdd) => &unary.operand,
        _ => expr,
    };
    match number {
        Expr::NumberLiteral(n) if n.value.is_int() => Some("int"),
        Expr::NumberLiteral(n) if n.value.is_float() => Some("float"),
        _ => None,
    }
}

fn scalar_sequence(name: &str) -> bool {
    matches!(
        name,
        "list[str]"
            | "list[int]"
            | "list[float]"
            | "list[bool]"
            | "tuple[str, ...]"
            | "tuple[int, ...]"
            | "tuple[float, ...]"
            | "tuple[bool, ...]"
    )
}

fn simple_type(name: &str) -> Option<&str> {
    (scalar_sequence(name)
        || matches!(
            name,
            "str" | "int" | "float" | "bool" | "date" | "time" | "datetime"
        ))
    .then_some(name)
}

// Accept only the standard bare spelling or an explicit typing.<name>.
// An arbitrary module's Optional or Literal may mean something else.
fn typing_name(expr: &Expr) -> Option<&str> {
    match expr {
        Expr::Name(name) => Some(name.id.as_str()),
        Expr::Attribute(attr) if matches!(attr.value.as_ref(), Expr::Name(n) if n.id == "typing") => {
            Some(attr.attr.as_str())
        }
        _ => None,
    }
}

// Match the runtime adapter's one nullable layer outside the input type.
// In particular, Annotated[Optional[str], ...] is not a nullable text rule.
fn nullable_member(expr: &Expr) -> Option<&Expr> {
    let pair = match expr {
        Expr::BinOp(union) if union.op == Operator::BitOr => {
            (union.left.as_ref(), union.right.as_ref())
        }
        Expr::Subscript(sub) => match typing_name(&sub.value)? {
            "Optional" => return Some(&sub.slice),
            "Union" => {
                let Expr::Tuple(tuple) = sub.slice.as_ref() else {
                    return None;
                };
                let [left, right] = tuple.elts.as_slice() else {
                    return None;
                };
                (left, right)
            }
            _ => return None,
        },
        _ => return None,
    };
    match pair {
        (member, Expr::NoneLiteral(_)) | (Expr::NoneLiteral(_), member) => Some(member),
        _ => None,
    }
}

fn annotation(expr: &Expr) -> Option<String> {
    if let Some(member) = nullable_member(expr) {
        // A string inside Optional[...] may be a forward reference.
        if matches!(member, Expr::StringLiteral(_)) {
            return None;
        }
        let name = base_annotation(member)?;
        return (simple_type(&name).is_some() || name.starts_with("Literal["))
            .then(|| format!("{name} | None"));
    }
    base_annotation(expr)
}

fn base_annotation(expr: &Expr) -> Option<String> {
    match expr {
        Expr::Name(name) => Some(name.id.to_string()),
        Expr::Attribute(attr)
            if matches!(attr.value.as_ref(), Expr::Name(n) if n.id == "datetime")
                && matches!(attr.attr.as_str(), "date" | "time" | "datetime") =>
        {
            Some(attr.attr.to_string())
        }
        Expr::Subscript(sub) if matches!(sub.value.as_ref(),Expr::Name(n) if n.id=="tuple") => {
            let Expr::Tuple(parts) = sub.slice.as_ref() else {
                return None;
            };
            let [Expr::Name(item), Expr::EllipsisLiteral(_)] = parts.elts.as_slice() else {
                return None;
            };
            matches!(item.id.as_str(), "int" | "float" | "str" | "bool")
                .then(|| format!("tuple[{}, ...]", item.id))
        }
        Expr::Subscript(sub) if matches!(sub.value.as_ref(),Expr::Name(n) if n.id=="list") => {
            let Expr::Name(item) = sub.slice.as_ref() else {
                return None;
            };
            matches!(item.id.as_str(), "int" | "float" | "str" | "bool")
                .then(|| format!("list[{}]", item.id))
        }
        Expr::NoneLiteral(_) => Some("None".into()),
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
    validation: &'static str,
}

// Only describe complete, supported metadata. Never echo argument expressions
// or assume an unknown constructor preserves the behavior of the known ones.
fn text_metadata(expr: &Expr) -> Option<TextMetadata> {
    let Expr::Subscript(sub) = expr else {
        return None;
    };
    if typing_name(&sub.value)? != "Annotated" {
        return None;
    }
    let Expr::Tuple(tuple) = sub.slice.as_ref() else {
        return None;
    };
    let [Expr::Name(base), hints @ ..] = tuple.elts.as_slice() else {
        return None;
    };
    let strings = hints
        .iter()
        .filter(|m| matches!(m, Expr::StringLiteral(_)))
        .count();
    if base.id != "str" || strings > 1 || !(1..=2).contains(&(hints.len() - strings)) {
        return None;
    }
    let mut rule = None;
    let mut rows = None;
    for hint in hints {
        if matches!(hint, Expr::StringLiteral(_)) {
            continue;
        }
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
        validation: match rule {
            Some("Email") => "email",
            Some("NonEmpty") => "nonempty",
            _ => "plain",
        },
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
    if typing_name(&sub.value)? != "Literal" {
        return None;
    }
    let elts = match sub.slice.as_ref() {
        Expr::Tuple(tuple) => tuple.elts.as_slice(),
        single => std::slice::from_ref(single),
    };
    let mut choices = Vec::new();
    let mut seen = std::collections::BTreeSet::new();
    for element in elts {
        let Expr::StringLiteral(lit) = element else {
            return None;
        };
        let value = lit.value.to_str();
        if seen.insert(value) {
            choices.push(value.to_string());
        }
    }
    (!choices.is_empty()).then_some(choices)
}

fn default_display(expr: &Expr, public_choice: bool) -> Option<String> {
    Some(match expr {
        Expr::BooleanLiteral(b) => if b.value { "True" } else { "False" }.into(),
        Expr::NoneLiteral(_) => "None".into(),
        Expr::NumberLiteral(n) => match &n.value {
            ruff_python_ast::Number::Int(i) => i.to_string(),
            ruff_python_ast::Number::Float(f) if f.is_finite() => format!("{f:?}"),
            _ => return None,
        },
        Expr::UnaryOp(_) => match crate::examples::literal(expr).ok()? {
            crate::examples::ExampleValue::Int(i) => i.to_string(),
            crate::examples::ExampleValue::Float(f) => format!("{f:?}"),
            _ => return None,
        },
        Expr::StringLiteral(lit) if public_choice => {
            format!("{:?}", lit.value.to_str())
        }
        _ => return None,
    })
}
// The UI can offer a picker without reading a collection or copying its
// name, label or access rules into the public signature.
fn reference(expr: &Expr, aliases: &aliases::Aliases<'_>) -> bool {
    let expr = match expr {
        Expr::Name(name) => match aliases
            .values
            .get(name.id.as_str())
            .copied()
            .filter(|v| v.end() < name.start())
        {
            Some(value) => value,
            None => return false,
        },
        other => other,
    };
    let Expr::Subscript(sub) = expr else {
        return false;
    };
    let Expr::Tuple(items) = sub.slice.as_ref() else {
        return false;
    };
    let [Expr::Name(base), Expr::Call(call)] = items.elts.as_slice() else {
        return false;
    };
    if typing_name(&sub.value) != Some("Annotated")
        || base.id != "int"
        || !aliases.trusted_scalar(&sub.value, "int")
        || checks::member(call) != Some("Reference")
        || !matches!(call.arguments.args.as_slice(), [Expr::Name(_)])
    {
        return false;
    }
    let mut label = false;
    let mut owner = false;
    let mut archived = false;
    for kw in &call.arguments.keywords {
        let Expr::StringLiteral(value) = &kw.value else {
            return false;
        };
        let name = value.value.to_str();
        match kw.arg.as_ref().map(|a| a.as_str()) {
            Some("label")
                if !label && !name.starts_with('_') && !redaction(name).1 && !name.is_empty() =>
            {
                label = true
            }
            Some("owner") if !owner && !name.is_empty() => owner = true,
            Some("archived") if !archived && !name.is_empty() => archived = true,
            _ => return false,
        }
    }
    label
}
