//! Source-only diagnostics for a single module. No import resolution or evaluation.
use super::{exports, hover, source};
use ruff_python_ast::{
    visitor::{self, Visitor},
    Expr, ExprCall, Stmt, StmtFunctionDef,
};
use ruff_text_size::{Ranged, TextRange};
use serde::Serialize;
use std::{borrow::Cow, collections::BTreeMap, path::Path};

/// One-based Unicode scalar positions, exclusive end, on decoded Python text.
#[derive(Debug, Serialize)]
pub struct Span {
    pub file: String,
    pub line: usize,
    pub column: usize,
    pub end_line: usize,
    pub end_column: usize,
}

#[derive(Debug, Serialize)]
pub struct Diagnostic {
    pub code: &'static str,
    pub severity: &'static str,
    #[serde(flatten)]
    pub span: Span,
    pub related: Option<Span>,
    pub reason: String,
    pub correction: String,
    pub evidence: &'static str,
}

struct Checks<'a> {
    path: &'a Path,
    source: &'a str,
    lines: Vec<usize>,
    findings: Vec<Diagnostic>,
    functions: BTreeMap<&'a str, &'a StmtFunctionDef>,
    routes: BTreeMap<(&'static str, &'a str), TextRange>,
}

impl<'a> Checks<'a> {
    fn span(&self, range: TextRange) -> Span {
        let position = |offset: usize| {
            let line = self.lines.partition_point(|start| *start <= offset);
            (
                line,
                self.source[self.lines[line - 1]..offset].chars().count() + 1,
            )
        };
        let (line, column) = position(range.start().to_usize());
        let (end_line, end_column) = position(range.end().to_usize());
        Span {
            file: self.path.display().to_string(),
            line,
            column,
            end_line,
            end_column,
        }
    }

    fn report(
        &mut self,
        code: &'static str,
        severity: &'static str,
        range: TextRange,
        related: Option<TextRange>,
        reason: impl Into<String>,
        correction: impl Into<String>,
    ) {
        self.findings.push(Diagnostic {
            code,
            severity,
            span: self.span(range),
            related: related.map(|r| self.span(r)),
            reason: reason.into(),
            correction: correction.into(),
            evidence: "source",
        });
    }

    fn route(&mut self, call: &'a ExprCall, range: TextRange) {
        let Some(kind) = member(call) else { return };
        let methods: &[&'static str] = match kind {
            "get" | "stream" => &["GET"],
            "post" => &["POST"],
            "put" => &["PUT"],
            "delete" => &["DELETE"],
            "patch" => &["PATCH"],
            "ui" | "page" => &["GET", "POST"],
            _ => return,
        };
        let keyword = call.arguments.find_keyword("include");
        let positional = call.arguments.find_positional(1);
        if matches!(kind, "ui" | "page") {
            if let Some(include) = keyword.map(|k| &k.value).or(positional) {
                self.report(
                    "HUG-OUTPUT-001",
                    "error",
                    include.range(),
                    None,
                    "This registration only accepts the path as a positional argument and cannot use include.",
                    "Remove include and pass any page options by keyword.",
                );
            }
        } else if let (Some(value), Some(option)) = (positional, keyword) {
            self.report(
                "HUG-OUTPUT-001",
                "error",
                option.range(),
                Some(value.range()),
                "The public field selection is supplied twice.",
                "Provide include either by position or by keyword.",
            );
        } else if let Some(value) = positional.or_else(|| keyword.map(|k| &k.value)) {
            self.selection(value);
        }
        let path = call.arguments.find_argument_value("path", 0);
        let Some(Expr::StringLiteral(path)) = path else {
            self.report(
                "HUG-ROUTE-002",
                "unresolved",
                range,
                None,
                "The route path is unknown from source.",
                "Use a literal path to check for duplicates.",
            );
            return;
        };
        for method in methods {
            let key = (*method, path.value.to_str());
            if let Some(first) = self.routes.get(&key) {
                self.report(
                    "HUG-ROUTE-001",
                    "error",
                    range,
                    Some(*first),
                    format!("{method} {:?} is already declared.", key.1),
                    "Give the handlers distinct routes or remove the duplicate.",
                );
            } else {
                self.routes.insert(key, range);
            }
        }
    }

    fn invalid_selection(&mut self, value: &Expr) {
        if value.is_literal_expr()
            || matches!(
                value,
                Expr::Dict(_) | Expr::Set(_) | Expr::List(_) | Expr::Tuple(_)
            )
        {
            self.report(
                "HUG-OUTPUT-001",
                "error",
                value.range(),
                None,
                "Invalid public field selection.",
                "Use None or a list or tuple of nonempty public field names for include.",
            );
        } else {
            self.report(
                "HUG-OUTPUT-002",
                "unresolved",
                value.range(),
                None,
                "The public field selection is computed.",
                "Use a literal list to check for private or duplicate names.",
            );
        }
    }

    fn selection(&mut self, include: &Expr) {
        let fields: &[Expr] = match include {
            Expr::List(list) => &list.elts,
            Expr::Tuple(tuple) => &tuple.elts,
            Expr::NoneLiteral(_) => return,
            value => return self.invalid_selection(value),
        };
        let mut seen = BTreeMap::new();
        for field in fields {
            let Expr::StringLiteral(literal) = field else {
                self.invalid_selection(field);
                continue;
            };
            let name = literal.value.to_str();
            if name.is_empty() {
                self.invalid_selection(field);
                continue;
            }
            if name.starts_with('_') {
                self.report(
                    "HUG-OUTPUT-001",
                    "error",
                    field.range(),
                    None,
                    "The selection contains a private field.",
                    "Remove the private name from include.",
                );
            } else if let Some(first) = seen.get(name) {
                self.report(
                    "HUG-OUTPUT-001",
                    "error",
                    field.range(),
                    Some(*first),
                    "The selection includes a field twice.",
                    "List each public name only once.",
                );
            } else {
                seen.insert(name, field.range());
            }
        }
    }

    fn form(&mut self, call: &ExprCall) {
        for option in ["clear_on_success", "focus_on_success"] {
            let Some(keyword) = call.arguments.find_keyword(option) else {
                continue;
            };
            let target = call
                .arguments
                .args
                .first()
                .or_else(|| call.arguments.find_keyword("function").map(|k| &k.value));
            let Some(function) = target.and_then(|value| match value {
                Expr::Name(n) => self.functions.get(n.id.as_str()).copied(),
                _ => None,
            }) else {
                self.report(
                    "HUG-FORM-002",
                    "unresolved",
                    keyword.range(),
                    None,
                    "The form target is unknown in this module.",
                    "Check the fields against the target's public parameters.",
                );
                continue;
            };
            let fields: &[Expr] = match &keyword.value {
                Expr::List(l) if option == "clear_on_success" => &l.elts,
                Expr::Tuple(t) if option == "clear_on_success" => &t.elts,
                value => std::slice::from_ref(value),
            };
            for field in fields {
                let related = Some(function.name.range());
                let Expr::StringLiteral(literal) = field else {
                    self.report(
                        "HUG-FORM-002",
                        "unresolved",
                        field.range(),
                        related,
                        format!("{option} is computed."),
                        "Use literal field names to check them here.",
                    );
                    continue;
                };
                let name = literal.value.to_str();
                if !name.starts_with('_') && function.parameters.find(name).is_some() {
                    continue;
                }
                if let Some((root, members)) = name.split_once('.') {
                    if !root.starts_with('_')
                        && function.parameters.find(root).is_some()
                        && members
                            .split('.')
                            .all(|part| !part.is_empty() && !part.starts_with('_'))
                    {
                        self.report(
                            "HUG-FORM-002",
                            "unresolved",
                            field.range(),
                            related,
                            format!("{option} needs the record fields of {root:?}."),
                            "Verify the dotted field against the generated form.",
                        );
                        continue;
                    }
                }
                let public = function
                    .parameters
                    .iter_non_variadic_params()
                    .map(|p| p.name().as_str())
                    .filter(|s| !s.starts_with('_'))
                    .collect::<Vec<_>>();
                let correction = if public.is_empty() {
                    format!("Remove {option}. The function has no public parameters.")
                } else {
                    format!(
                        "Choose a field from {}: {}.",
                        function.name,
                        public.join(", ")
                    )
                };
                self.report(
                    "HUG-FORM-001",
                    "error",
                    field.range(),
                    related,
                    format!("{option} refers to {name:?}, which is not a public parameter."),
                    correction,
                );
            }
        }
    }
}

// Scope is deliberately limited to the documented hug.<name> spelling.
pub(super) fn member(call: &ExprCall) -> Option<&str> {
    let Expr::Attribute(attr) = call.func.as_ref() else {
        return None;
    };
    matches!(attr.value.as_ref(), Expr::Name(n) if n.id == "hug").then_some(attr.attr.as_str())
}

impl<'a> Visitor<'a> for Checks<'a> {
    fn visit_expr(&mut self, expr: &'a Expr) {
        if let Expr::Call(call) = expr {
            if member(call) == Some("form") {
                self.form(call);
            }
        }
        visitor::walk_expr(self, expr);
    }
}

/// Read once, parse once and return findings in source order. IO failures
/// are distinct from check failures because no source evidence exists.
pub fn check(path: &Path) -> Result<Vec<Diagnostic>, String> {
    Ok(check_text(path, &source::read(path)?))
}

/// Check a decoded Python document. The path is a diagnostic label only.
/// This entry point never reads a file or evaluates project code.
pub fn check_text(path: &Path, text: &str) -> Vec<Diagnostic> {
    analyze(path, &normalize(text), None)
}

/// Locations refer to this normalized text. The editor can convert byte
/// offsets to its own encoding without another parse or a copy of LF input.
pub struct EditorAnalysis<'a> {
    pub text: Cow<'a, str>,
    pub diagnostics: Vec<Diagnostic>,
    pub fields: Vec<hover::FieldHover>,
}

/// Check the document and capture public field explanations from the same AST.
pub fn analyze_editor(text: &str) -> EditorAnalysis<'_> {
    let text = normalize(text);
    let mut fields = Vec::new();
    let diagnostics = analyze(Path::new("buffer.py"), &text, Some(&mut fields));
    EditorAnalysis {
        text,
        diagnostics,
        fields,
    }
}

fn normalize(text: &str) -> Cow<'_, str> {
    let text = text.strip_prefix('\u{feff}').unwrap_or(text);
    if text.contains('\r') {
        Cow::Owned(text.replace("\r\n", "\n").replace('\r', "\n"))
    } else {
        Cow::Borrowed(text)
    }
}

fn analyze(
    path: &Path,
    text: &str,
    fields: Option<&mut Vec<hover::FieldHover>>,
) -> Vec<Diagnostic> {
    let parsed = ruff_python_parser::parse_module(text);
    let mut checks = Checks {
        path,
        source: text,
        lines: std::iter::once(0)
            .chain(text.match_indices('\n').map(|(i, _)| i + 1))
            .collect(),
        findings: vec![],
        functions: BTreeMap::new(),
        routes: BTreeMap::new(),
    };
    let module = match &parsed {
        Ok(module) => module,
        Err(error) => {
            checks.report(
                "HUG-SOURCE-001",
                "error",
                error.location,
                None,
                error.error.to_string(),
                "Correct the Python syntax and run check again.",
            );
            return checks.findings;
        }
    };
    let body = &module.syntax().body;
    let script = super::script::read(text, module.tokens());
    if let Err(issue) = &script {
        checks.report(
            "HUG-SCRIPT-001",
            "error",
            issue.range,
            issue.previous,
            issue.reason,
            "Fix the inline script declaration before running this file.",
        );
    }
    let exports = exports::read(body);
    if let Err(error) = &exports {
        let (code, severity) = if error.unresolved {
            ("HUG-EXPORT-002", "unresolved")
        } else {
            ("HUG-EXPORT-001", "error")
        };
        checks.report(
            code,
            severity,
            error.range,
            None,
            error.reason.as_str(),
            "List each declared export once in a literal __all__.",
        );
    }
    if let (Some(fields), Ok(exports), Ok(_)) = (fields, exports, script) {
        *fields = hover::collect(body, &exports);
    }
    for stmt in body {
        if let Stmt::FunctionDef(function) = stmt {
            if let Some(previous) = checks.functions.insert(function.name.as_str(), function) {
                checks.report(
                    "HUG-SOURCE-002",
                    "error",
                    function.name.range(),
                    Some(previous.name.range()),
                    format!("Multiple definitions of {}.", function.name),
                    "Give the functions distinct names.",
                );
            }
            for decorator in &function.decorator_list {
                if let Expr::Call(call) = &decorator.expression {
                    checks.route(call, decorator.range());
                }
            }
        } else {
            // Imported functions can also be bound directly at module scope,
            // e.g. hug.get("/reports")(reports). A factory alone binds nothing.
            let value = match stmt {
                Stmt::Expr(statement) => Some(statement.value.as_ref()),
                Stmt::Assign(statement) => Some(statement.value.as_ref()),
                Stmt::AnnAssign(statement) => statement.value.as_deref(),
                _ => None,
            };
            let Some(Expr::Call(outer)) = value else {
                continue;
            };
            if let Expr::Call(route) = outer.func.as_ref() {
                checks.route(route, outer.range());
            } else if matches!(stmt, Stmt::Expr(_)) {
                // An assignment can save a decorator for later. A bare
                // expression discards it without registering a function.
                if let Some(kind @ ("ui" | "page" | "get" | "post" | "stream" | "cli")) =
                    member(outer)
                {
                    checks.report(
                        "HUG-BINDING-001",
                        "error",
                        outer.range(),
                        None,
                        format!("hug.{kind}(...) has no function to register."),
                        format!(
                            "Use hug.{kind}(...)(your_function) or put @hug.{kind}(...) above the function definition."
                        ),
                    );
                }
            }
        }
    }
    for stmt in body {
        checks.visit_stmt(stmt);
    }
    checks
        .findings
        .sort_by_key(|d| (d.span.line, d.span.column));
    checks.findings
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn registration_calls_and_decorators_share_route_identity() {
        let text = r#"from board import home, send
factory = hug.get("/board")
hug.page("/board")(home)
@hug.stream("/board")
def events(): pass
saved = hug.post(path="/board")(send)
"#;
        let report = analyze_editor(text);
        let findings = &report.diagnostics;
        assert_eq!(findings.len(), 2);
        for (index, method) in ["GET", "POST"].iter().enumerate() {
            let item = &findings[index];
            assert_eq!(item.code, "HUG-ROUTE-001");
            assert!(item.reason.contains(method));
            assert_eq!(item.span.line, 4 + 2 * index);
            assert_eq!(item.related.as_ref().unwrap().line, 3);
        }
    }

    #[test]
    fn only_discarded_registration_factories_are_errors() {
        let code = r#"from shipping import calculate
hug.assets("/assets", directory="public")
saved = hug.ui("/later")
saved(calculate)
hug.ui("/calculator")
hug.ui("/calculator")(calculate)
@hug.page("/")
def home(): return hug.form(calculate)
"#;
        let report = analyze_editor(code);
        let [issue] = report.diagnostics.as_slice() else {
            panic!("expected one unused decorator: {:?}", report.diagnostics);
        };
        assert_eq!(issue.code, "HUG-BINDING-001");
        assert_eq!(issue.span.line, 5);
        assert!(issue.correction.contains("@hug.ui"));
    }

    #[test]
    fn positional_selection_literals_are_checked_without_evaluating_names() {
        let text = r#"@hug.get("/all", None)
@hug.post("/default", include=None)
@hug.stream("/private", ("valid", "_secret", selected, "valid"))
@hug.get("/unresolved", include=load())
def show(): pass
"#;
        let findings = check_text(Path::new("sample.py"), text);
        assert_eq!(
            findings.iter().map(|d| d.severity).collect::<Vec<_>>(),
            ["error", "unresolved", "error", "unresolved"]
        );
        assert!(!findings[0].reason.contains("_secret"));
        assert_eq!(findings[2].related.as_ref().unwrap().line, 3);
        assert!(findings[2].related.as_ref().unwrap().column < findings[2].span.column);
    }
}
