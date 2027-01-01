//! Source-only diagnostics. Saved forms and groups may read adjacent Python source.
mod groups;
#[path = "keys.rs"]
mod keys;
mod needs;
mod record_types;
pub(super) mod siblings;
pub(super) mod storage;
mod versions;
pub use storage::StorageField;
#[path = "tables.rs"]
mod tables;
use super::{aliases, exports, hover, source, surfaces};
use hug_core::route;
use ruff_python_ast::{
    visitor::{self, Visitor},
    Expr, ExprCall, Stmt, StmtFunctionDef,
};
use ruff_text_size::{Ranged, TextRange};
use serde::Serialize;
use std::{
    borrow::Cow,
    collections::{BTreeMap, BTreeSet},
    path::Path,
    rc::Rc,
    sync::Arc,
};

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
    editor: Option<EditorIndex>,
    functions: BTreeMap<&'a str, &'a StmtFunctionDef>,
    compositions: BTreeMap<&'a str, Vec<crate::StaticField>>,
    file_targets: BTreeMap<&'a str, TextRange>,
    forms: siblings::Fields<'a>,
    readers: BTreeMap<&'a str, Rc<siblings::Reader>>,
    groups: BTreeMap<&'a str, groups::Group<'a>>,
    checked_limits: BTreeSet<ruff_text_size::TextSize>,
    imported: BTreeMap<&'a str, ruff_text_size::TextSize>,
    remaining_claims: usize,
    remaining_bytes: usize,
    hints: aliases::Aliases<'a>,
}

fn form_target(call: &ExprCall) -> Option<&str> {
    match call.arguments.find_argument_value("function", 0)? {
        Expr::Name(n) => Some(n.id.as_str()),
        _ => None,
    }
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

    fn companion(&mut self, target: &crate::Symbol, range: TextRange) {
        let issues = match crate::read_examples(target) {
            Ok(catalog) if catalog.issues.is_empty() => {
                // Keep guidance separate from blocking issues and strict failures.
                for case in catalog.cases {
                    let example = &case.example;
                    if matches!(example.source, "decorator" | "companion")
                        && (matches!(example.expectation, crate::ExampleExpectation::Returns(_))
                            || example.correction.is_some())
                    {
                        self.binding_notes(target, range, example);
                    }
                }
                return;
            }
            Ok(catalog) => catalog.issues,
            Err(issue) => vec![issue],
        };
        // Python declaration warnings already have their own spans. Keep
        // eligibility errors, even for a decorator plus an invalid companion.
        for correction in issues {
            if target.warnings.contains(&correction) {
                continue;
            }
            let reason = if !target.example_eligible && !target.examples.is_empty() {
                format!("Cannot reuse examples for {}.", target.name)
            } else {
                let file = self
                    .path
                    .with_extension(format!("{}.examples.json", target.name));
                format!("Cannot reuse examples from {}.", file.display())
            };
            self.report("HUG-EXAMPLE-003", "error", range, None, reason, correction);
        }
    }

    fn binding_notes(
        &mut self,
        target: &crate::Symbol,
        range: TextRange,
        example: &crate::Example,
    ) {
        for field in &target.fields {
            if !field.choices.is_empty()
                && !field
                    .annotation
                    .as_deref()
                    .unwrap_or_default()
                    .starts_with("Literal[")
                && matches!(
                    example.inputs.get(&field.name),
                    Some(crate::ExampleValue::Text(_))
                )
                && !example.typed.contains_key(&field.name)
            {
                self.report("HUG-EXAMPLE-004", "note", range, None,
                    format!("Example for {}.{} passes a str to direct Python calls. Typed adapters bind an enum member.", target.name, field.name),
                    "Use an explicit enum member in the decorator when identity matters.");
            }
            if matches!(field.annotation.as_deref(), Some("float" | "float | None"))
                && matches!(
                    example.inputs.get(&field.name),
                    Some(crate::ExampleValue::Int(_))
                )
            {
                let origin = if example.source == "companion" {
                    "Companion example".to_string()
                } else {
                    format!("Example at line {}", example.line)
                };
                self.report(
                    "HUG-EXAMPLE-004",
                    "note",
                    range,
                    None,
                    format!("{origin} for {}.{} passes an int to direct Python calls. Typed adapters bind a float.", target.name, field.name),
                    "Use a float literal such as 10.0 if you want float behavior across interfaces.",
                );
            }
        }
    }

    fn bounds(&mut self, hint: &Expr, default: Option<&Expr>) {
        let inner = super::nullable_member(hint).unwrap_or(hint);
        let Some(rule) = super::bounds::declared(inner, &self.hints) else {
            return;
        };
        let rule = match rule {
            Ok(rule) => rule,
            Err(reason) => {
                self.report(
                    "HUG-BOUNDS-001",
                    "error",
                    hint.range(),
                    None,
                    reason,
                    "Choose compatible literal bounds with at least one allowed value.",
                );
                return;
            }
        };
        let Some(default) = default else { return };
        if let Ok(value) = crate::examples::literal(default) {
            if matches!(value, crate::ExampleValue::Null) && super::nullable_member(hint).is_some()
            {
                return;
            }
            if !rule.accepts(&serde_json::json!(value)) {
                self.report(
                    "HUG-BOUNDS-002",
                    "error",
                    default.range(),
                    Some(hint.range()),
                    "This default violates its declared type or bounds.",
                    "Choose a valid default or review the rule.",
                );
            }
        }
    }

    fn examples(&mut self, function: &StmtFunctionDef, trusted_hug: bool) {
        let doc = super::documentation(&function.body);
        if function.decorator_list.is_empty() && !doc.contains(">>> ") {
            return;
        }
        let (_, fields) = super::signature_with_aliases(function, &self.hints);
        let mut issues = Vec::new();
        crate::examples::scan(
            function,
            &fields,
            doc,
            self.source,
            trusted_hug,
            &self.hints,
            |line, correction, unresolved| issues.push((line, correction, unresolved)),
        );
        for (line, correction, unresolved) in issues {
            let start = self.lines[line - 1];
            let raw = self.source[start..].lines().next().unwrap_or_default();
            let end = start + raw.len();
            let range = TextRange::new(
                (end - raw.trim_start().len()).try_into().unwrap(),
                end.try_into().unwrap(),
            );
            let (code, severity) = if unresolved {
                ("HUG-EXAMPLE-002", "unresolved")
            } else {
                ("HUG-EXAMPLE-001", "error")
            };
            self.report(
                code,
                severity,
                range,
                Some(function.name.range()),
                "This example cannot be reused from source.",
                correction,
            );
        }
    }

    fn route(&mut self, call: &'a ExprCall, range: TextRange, target: Option<&StmtFunctionDef>) {
        let Some((owner, kind)) = surfaces::receiver(call) else {
            return;
        };
        if owner != "hug" {
            if !surfaces::group_method(kind) {
                return;
            }
            if self
                .imported
                .get(owner)
                .is_some_and(|start| *start <= call.start())
            {
                self.unresolved_group(range);
            }
        }
        if !self.groups.contains_key(owner) {
            return;
        }
        if kind == "cli" {
            return self.command(owner, call, range, target);
        }
        let offset = usize::from(kind == "route");
        let kind = if kind == "route"
            || (kind == "stream" && call.arguments.find_keyword("method").is_some())
        {
            surfaces::method(call).unwrap_or_else(|| {
                self.report(
                    "HUG-ROUTE-002",
                    "unresolved",
                    range,
                    None,
                    "Cannot determine a supported HTTP method.",
                    "Use a literal method such as PUT or a named decorator.",
                );
                "route"
            })
        } else {
            kind
        };
        let methods: &[&'static str] = match kind {
            "get" | "stream" => &["GET"],
            "post" => &["POST"],
            "head" => &["HEAD"],
            "options" => &["OPTIONS"],
            "put" => &["PUT"],
            "delete" => &["DELETE"],
            "patch" => &["PATCH"],
            "ui" | "page" => &["GET", "POST"],
            "assets" | "route" => &[],
            _ => return,
        };
        if let Some(limit) = target
            .filter(|f| {
                !methods.is_empty()
                    && self.groups.contains_key("hug")
                    && self.checked_limits.insert(f.start())
            })
            .and_then(cli_limit)
        {
            self.report(
                    "HUG-CLI-002",
                    "note",
                    limit,
                    Some(range),
                    "These numeric settings apply only to CLI inputs. HTTP requests bypass them.",
                    "Use Annotated with hug.Range for shared numeric limits. Validate inside the function to include direct Python calls.",
                );
        }
        let keyword = call.arguments.find_keyword("include");
        let positional = call.arguments.find_positional(1 + offset);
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
        let mount = kind == "assets";
        let path = call
            .arguments
            .find_argument_value(if mount { "prefix" } else { "path" }, offset);
        if kind == "ui"
            && call.arguments.find_keyword("path").is_none()
            && (path.is_none()
                || matches!(path,Some(Expr::StringLiteral(v)) if !v.value.to_str().starts_with('/')))
        {
            return;
        }
        let http = matches!(
            kind,
            "get" | "post" | "put" | "patch" | "delete" | "head" | "options" | "route"
        );
        let version = call.arguments.find_keyword("versions").filter(|_| http);
        let mut prefixes = versions::prefixes(version.map(|kw| &kw.value)).unwrap_or_default();
        if prefixes.is_empty() {
            self.report(
                "HUG-ROUTE-002",
                "unresolved",
                range,
                None,
                "Cannot determine the versioned paths from source.",
                "Use up to 100 literal version numbers, False or a bounded integer range.",
            );
        };

        let default_path;
        let paths: Vec<(&str, TextRange)> = match (path, target) {
            (None | Some(Expr::NoneLiteral(_)), Some(function)) if http && kind != "route" => {
                default_path = format!("/{}", function.name);
                vec![(&default_path, range)]
            }
            (Some(Expr::StringLiteral(value)), _) => vec![(value.value.to_str(), value.range())],
            (Some(Expr::Tuple(tuple)), _) if http && (1..=64).contains(&tuple.elts.len()) => {
                let mut paths = Vec::new();
                for item in &tuple.elts {
                    if let Expr::StringLiteral(value) = item {
                        paths.push((value.value.to_str(), value.range()));
                    } else {
                        self.report(
                            "HUG-ROUTE-002",
                            "unresolved",
                            item.range(),
                            None,
                            "A route alias is unknown from source.",
                            "Use literal paths to check for duplicates.",
                        );
                    }
                }
                paths
            }
            _ => {
                return self.report(
                    "HUG-ROUTE-002",
                    "unresolved",
                    range,
                    None,
                    "The route path is unknown from source.",
                    "Use a literal path to check for duplicates.",
                )
            }
        };
        // A computed method cannot claim paths. Its literal aliases still
        // need the syntax and parameter checks below.
        if kind == "route" {
            prefixes.clear();
        }
        // Charge only additional claims against the shared expansion budget.
        let extra = (prefixes.len() * paths.len()).saturating_sub(1);
        if extra > self.remaining_claims {
            self.unresolved_group(range);
            prefixes.clear();
        } else {
            self.remaining_claims -= extra;
        }
        // Unknown versions prevent duplicate claims only. Literal path
        // syntax and parameter matching are independent of selection.
        let converters = call
            .arguments
            .find_keyword("args")
            .filter(|_| http)
            .map(|kw| &kw.value);
        if let Some(function) = target.filter(|_| http) {
            let composed = self.compositions.get(function.name.as_str()).map(|fields| {
                fields
                    .iter()
                    .map(|f| f.name.clone())
                    .collect::<BTreeSet<_>>()
            });
            let mut supplied = BTreeSet::new();
            let mut computed = false;
            for mapping in [
                converters,
                call.arguments.find_keyword("provide").map(|kw| &kw.value),
            ] {
                match mapping {
                    None | Some(Expr::NoneLiteral(_)) => (),
                    Some(Expr::Dict(dict)) if dict.items.len() <= 513 => {
                        for item in &dict.items {
                            if let Some(Expr::StringLiteral(key)) = &item.key {
                                supplied.insert(key.value.to_str());
                            } else {
                                computed = true;
                            }
                        }
                    }
                    _ => computed = true,
                }
            }
            let params = &function.parameters;
            for arg in params
                .posonlyargs
                .iter()
                .chain(&params.args)
                .chain(&params.kwonlyargs)
            {
                let name = arg.parameter.name.as_str();
                if arg.parameter.annotation().is_none()
                    && (name.starts_with("hug_") || name == "api_version")
                    && !supplied.contains(name)
                    && composed.as_ref().is_none_or(|fields| fields.contains(name))
                    && !(version.is_some() && matches!(name, "api_version" | "hug_api_version"))
                    && !matches!(name, "hug_timer" | "hug_api_version")
                {
                    self.report(
                        "HUG-ROUTE-004",
                        if computed { "unresolved" } else { "error" },
                        range,
                        None,
                        format!("{name} is reserved for a directive."),
                        "Use an explicit directive or provider, or annotate a public input.",
                    );
                }
            }
        }
        for (label, span) in paths {
            let patterned = !matches!(kind, "ui" | "assets");
            let names = route::parameters(label).ok().filter(|names| {
                (patterned || names.is_empty())
                    && (!mount
                        || label[1..]
                            .split('/')
                            .all(|p| !p.is_empty() && !p.starts_with('.') && !p.ends_with('.')))
            });
            let Some(names) = names else {
                let correction = if patterned {
                    "Start with / and use single slashes and ASCII path segments. Each {name} must be a distinct public parameter occupying one whole segment."
                } else if mount {
                    "Start with / and use a literal asset prefix such as /assets without trailing slashes or hidden segments."
                } else {
                    "Start with / and use a literal local route such as /timer without placeholders."
                };
                self.report(
                    "HUG-ROUTE-003",
                    "error",
                    span,
                    None,
                    "Invalid local route.",
                    correction,
                );
                continue;
            };
            let dynamic = !names.is_empty();
            if dynamic {
                self.route_inputs(target, &names, span, converters, http);
            }
            for prefix in &prefixes {
                if prefix.len() + label.len() > self.remaining_bytes {
                    self.unresolved_group(range);
                    break;
                }
                if prefix.is_empty() {
                    self.claim_route(owner, label, range, methods, mount, kind);
                } else {
                    self.claim_route(
                        owner,
                        &format!("{prefix}{label}"),
                        range,
                        methods,
                        mount,
                        kind,
                    );
                }
            }
        }
    }

    fn route_inputs(
        &mut self,
        target: Option<&StmtFunctionDef>,
        names: &[&str],
        span: TextRange,
        converters: Option<&Expr>,
        http: bool,
    ) {
        let Some(function) = target else {
            self.report(
                "HUG-ROUTE-004",
                "unresolved",
                span,
                None,
                "Cannot verify the route parameters without a local signature.",
                "Check the registered handler with hug check --runtime in a trusted project.",
            );
            return;
        };
        let params = &function.parameters;
        for name in names {
            let input = params
                .posonlyargs
                .iter()
                .chain(&params.args)
                .chain(&params.kwonlyargs)
                .find(|arg| arg.parameter.name.as_str() == *name);
            let supported = if let Some(fields) = self.compositions.get(function.name.as_str()) {
                fields
                    .iter()
                    .find(|f| f.name == *name)
                    .map_or(Some(false), |field| {
                        field.annotation.as_deref().map(|ty| {
                            field.required && matches!(ty, "str" | "int" | "float" | "bool")
                        })
                    })
            } else {
                input.map_or(Some(false), |arg| {
                    if arg.default.is_some() {
                        return Some(false);
                    }
                    // Literal entries in args= override ordinary scalar types.
                    // Never evaluate computed keys or converter expressions.
                    let mut hint = arg.parameter.annotation();
                    if let Some(previous) = hint {
                        let declared = self.path_scalar(previous);
                        if declared != Some(true) || converters.is_none() {
                            return declared;
                        }
                    }
                    match converters {
                        None | Some(Expr::NoneLiteral(_)) => {}
                        Some(Expr::Dict(mapping)) if mapping.items.len() <= 513 => {
                            for pair in mapping.items.iter().rev() {
                                let Expr::StringLiteral(key) = pair.key.as_ref()? else {
                                    return None;
                                };
                                if key.value.to_str() == *name {
                                    if matches!(pair.value, Expr::StringLiteral(_)) {
                                        return Some(false);
                                    }
                                    if let Some(old) = hint.and_then(super::annotation) {
                                        if matches!(old.as_str(), "date" | "time" | "datetime") {
                                            let new = super::annotation(&pair.value)?;
                                            return match new.as_str() {
                                                "int" | "str" | "float" | "bool" | "date"
                                                | "time" | "datetime" => Some(new == old),
                                                _ => None,
                                            };
                                        }
                                    }
                                    hint = Some(&pair.value);
                                    break;
                                }
                            }
                        }
                        _ => return None,
                    }
                    hint.map_or_else(
                        || {
                            Some(
                                http && !name.starts_with("hug_")
                                    && !matches!(*name, "api_version" | "request" | "response"),
                            )
                        },
                        |value| self.path_scalar(value),
                    )
                })
            };
            if supported != Some(true) {
                self.report("HUG-ROUTE-004", if supported.is_none() {"unresolved"} else {"error"},
                    span, input.map(|arg| arg.range()),
                    format!("Cannot match {{{name}}} to a required public scalar input."),
                    format!("Declare {name}: str or another supported scalar without a default. Verify custom annotations with hug check --runtime."));
            }
        }
    }

    fn path_scalar(&self, mut hint: &Expr) -> Option<bool> {
        if super::bounds::read(hint, &self.hints).is_some() {
            return Some(true);
        }
        if let Expr::Subscript(sub) = hint {
            if super::typing_name(&sub.value) == Some("Annotated") {
                if super::text_metadata(hint).is_some() || super::files::hinted(hint) {
                    return Some(false);
                }
                let Expr::Tuple(tuple) = sub.slice.as_ref() else {
                    return None;
                };
                if !tuple.elts.iter().skip(1).all(Expr::is_literal_expr) {
                    return None;
                }
                hint = tuple.elts.first()?;
            }
        }
        if super::nullable_member(hint).is_some()
            || self.hints.records.expand(hint, "field").is_some()
        {
            return Some(false);
        }
        let hint = match hint {
            Expr::Name(id) => self
                .hints
                .values
                .get(id.id.as_str())
                .copied()
                .unwrap_or(hint),
            _ => hint,
        };
        if let Expr::Subscript(sub) = hint {
            match super::typing_name(&sub.value) {
                Some("list" | "List") => return Some(false),
                Some("Literal") => {
                    return super::literal_choices(hint)
                        .map(|values| values.iter().all(|value| route::valid_segment(value)))
                }
                _ => {}
            }
        }
        let ty = super::annotation(hint)?;
        match ty.as_str() {
            "str" | "int" | "float" | "bool" | "date" | "time" | "datetime" => Some(true),
            "bytes" | "None" => Some(false),
            sequence if super::scalar_sequence(sequence) => Some(false),
            other if other.ends_with(" | None") => Some(false),
            _ => None,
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
        if let Some(&declaration) = form_target(call).and_then(|name| self.file_targets.get(name)) {
            self.report(
                "HUG-FILE-002",
                "error",
                call.range(),
                Some(declaration),
                "A composed form cannot receive a file.",
                "Open the unregistered function directly with hug ui.",
            );
        }
        for option in ["clear_on_success", "focus_on_success"] {
            let Some(keyword) = call.arguments.find_keyword(option) else {
                continue;
            };
            let Some((declaration, form)) = form_target(call)
                .and_then(|name| self.forms.get(name))
                .cloned()
            else {
                self.report(
                    "HUG-FORM-002",
                    "unresolved",
                    keyword.range(),
                    None,
                    format!("Cannot verify the form target for {option}."),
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
                let related = Some(declaration);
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
                let selected = form.fields.get(name).copied();
                if let (Some(editor), Some((sibling, start))) = (&mut self.editor, &form.location) {
                    // A dotted edit needs a verified record with public leaves.
                    if name.split_once('.').is_none_or(|(root, _)| {
                        let prefix = format!("{root}.");
                        form.fields
                            .range(prefix.clone()..)
                            .next()
                            .is_some_and(|(name, _)| name.starts_with(&prefix))
                    }) {
                        editor.link(
                            self.source,
                            keyword.start().to_usize(),
                            field,
                            name,
                            (sibling.clone(), *start..*start + form.fields.len()),
                            selected,
                        );
                    }
                }
                if selected.is_some() {
                    continue;
                }
                if let Some((root, members)) = name.split_once('.') {
                    if form.fields.contains_key(root)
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
                let correction = match &form.examples {
                    None => "Check the field against the local declaration's public parameters."
                        .to_owned(),
                    Some(_) if form.fields.is_empty() => {
                        format!("Remove {option}. {} has no public parameters.", form.origin)
                    }
                    Some(examples) => {
                        format!("Choose a public field from {} ({examples}).", form.origin)
                    }
                };
                // Literal arguments can contain arbitrary text. Quote only short,
                // public-looking names. The span identifies the exact edit either way.
                let reason = if name.len() <= 128
                    && name.starts_with(char::is_alphabetic)
                    && name.chars().all(|c| c == '_' || c.is_alphanumeric())
                {
                    format!("{option} refers to {name:?}, which is not a public parameter.")
                } else {
                    format!("{option} requires a public field name.")
                };
                self.report(
                    "HUG-FORM-001",
                    "error",
                    field.range(),
                    related,
                    reason,
                    correction,
                );
            }
        }
    }
}

/// Find the first explicit CLI limit without evaluating decorators or annotations.
fn cli_limit(function: &StmtFunctionDef) -> Option<TextRange> {
    fn limited(call: &ExprCall) -> bool {
        call.arguments.keywords.iter().any(|kw| {
            matches!(
                kw.arg.as_deref(),
                Some("bounds" | "minimum" | "maximum" | "ge" | "gt" | "le" | "lt" | "clamp")
            ) && !kw.value.is_none_literal_expr()
                && !matches!(&kw.value, Expr::BooleanLiteral(b) if !b.value)
        })
    }
    for decorator in &function.decorator_list {
        let Some(call) = decorator.expression.as_call_expr() else {
            continue;
        };
        match member(call) {
            Some("bounds") => return Some(call.range()),
            Some("option" | "argument") if limited(call) => return Some(call.range()),
            _ => {}
        }
    }
    for param in function.parameters.iter_non_variadic_params() {
        let Some(Expr::Subscript(sub)) = param.parameter.annotation() else {
            continue;
        };
        if super::typing_name(&sub.value) != Some("Annotated") {
            continue;
        }
        let Expr::Tuple(parts) = sub.slice.as_ref() else {
            continue;
        };
        for call in parts.elts.iter().skip(1).filter_map(Expr::as_call_expr) {
            if matches!(member(call), Some("Argument" | "Option")) && limited(call) {
                return Some(call.range());
            }
        }
    }
    None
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

#[derive(Serialize)]
pub struct CheckedComposition {
    pub name: String,
    pub signature: String,
    pub composition: crate::Composition,
}

/// Include public composition evidence from the exact syntax being checked.
/// An editor buffer never consults the filesystem, including for companions.
pub fn check_report(
    path: &Path,
    buffer: Option<&str>,
    examples: bool,
) -> Result<(Vec<Diagnostic>, Vec<CheckedComposition>), String> {
    let mut reviews = vec![];
    let diagnostics = match buffer {
        Some(text) => analyze(
            path,
            &normalize(text),
            None,
            siblings::Inputs::Isolated,
            false,
            Some(&mut reviews),
        ),
        None => analyze(
            path,
            &source::read(path)?,
            None,
            siblings::Inputs::Disk,
            examples,
            Some(&mut reviews),
        ),
    };
    Ok((diagnostics, reviews))
}

/// Parse the selected file once, checking direct form imports against saved
/// sibling declarations where available. Missing dependencies stay unresolved.
pub fn check(path: &Path) -> Result<Vec<Diagnostic>, String> {
    Ok(analyze(
        path,
        &source::read(path)?,
        None,
        siblings::Inputs::Disk,
        false,
        None,
    ))
}

/// Also validate companions of the selected file's public functions.
/// Missing companions are optional. No scanning for unrelated files.
pub fn check_with_examples(path: &Path) -> Result<Vec<Diagnostic>, String> {
    Ok(analyze(
        path,
        &source::read(path)?,
        None,
        siblings::Inputs::Disk,
        true,
        None,
    ))
}

/// Check a decoded Python document. The path is a diagnostic label only.
/// This entry point never reads a file or evaluates project code.
pub fn check_text(path: &Path, text: &str) -> Vec<Diagnostic> {
    analyze(
        path,
        &normalize(text),
        None,
        siblings::Inputs::Isolated,
        false,
        None,
    )
}

/// Locations refer to this normalized text. The editor can convert byte
/// offsets to its own encoding without another parse or a copy of LF input.
pub struct EditorAnalysis<'a> {
    pub text: Cow<'a, str>,
    pub diagnostics: Vec<Diagnostic>,
    pub fields: Vec<hover::FieldHover>,
    pub reset_targets: Vec<crate::ResetTarget>,
    /// Direct sibling filenames to invalidate on changes, including missing buffers.
    pub dependencies: BTreeSet<String>,
}

#[derive(Default)]
struct EditorIndex {
    fields: Vec<hover::FieldHover>,
    resets: Vec<crate::ResetTarget>,
    dependencies: BTreeSet<String>,
}

impl EditorIndex {
    fn link(
        &mut self,
        source: &str,
        group: usize,
        field: &Expr,
        name: &str,
        (sibling, fields): (Option<Arc<str>>, std::ops::Range<usize>),
        selected: Option<usize>,
    ) {
        if name.split('.').any(|part| part.starts_with('_')) {
            return;
        }
        // Only plain, single-line quoted identifiers can be replaced safely.
        let raw = &source[field.start().to_usize()..field.end().to_usize()];
        if !matches!(raw.as_bytes().first(), Some(b'\'' | b'"'))
            || raw.len() != name.len() + 2
            || !name
                .chars()
                .all(|ch| ch.is_alphanumeric() || matches!(ch, '_' | '.'))
        {
            return;
        }
        self.resets.push(crate::ResetTarget {
            span: field.start().to_usize() + 1..field.end().to_usize() - 1,
            sibling,
            selected: selected.map(|i| fields.start + i),
            fields,
            group,
        });
    }
}

/// Check the document and capture public field explanations from the same AST.
pub fn analyze_editor(text: &str) -> EditorAnalysis<'_> {
    editor_analysis(Path::new("buffer.py"), text, siblings::Inputs::Isolated)
}

/// Resolve direct imports from a caller-supplied snapshot of adjacent modules.
/// Keys are file names including the .py suffix. No path is opened.
pub fn analyze_editor_workspace<'a>(
    path: &Path,
    text: &'a str,
    files: &BTreeMap<&str, &str>,
) -> EditorAnalysis<'a> {
    editor_analysis(path, text, siblings::Inputs::Buffers(files))
}

fn editor_analysis<'a>(
    path: &Path,
    text: &'a str,
    inputs: siblings::Inputs<'_>,
) -> EditorAnalysis<'a> {
    let text = normalize(text);
    let mut editor = EditorIndex::default();
    let diagnostics = analyze(path, &text, Some(&mut editor), inputs, false, None);
    editor.resets.sort_by_key(|r| r.span.start);
    EditorAnalysis {
        text,
        diagnostics,
        fields: editor.fields,
        reset_targets: editor.resets,
        dependencies: editor.dependencies,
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
    editor: Option<&mut EditorIndex>,
    inputs: siblings::Inputs<'_>,
    companions: bool,
    mut reviews: Option<&mut Vec<CheckedComposition>>,
) -> Vec<Diagnostic> {
    let parsed = ruff_python_parser::parse_module(text);
    let mut checks = Checks {
        path,
        source: text,
        lines: std::iter::once(0)
            .chain(text.match_indices('\n').map(|(i, _)| i + 1))
            .collect(),
        findings: vec![],
        editor: editor.as_ref().map(|_| EditorIndex::default()),
        functions: BTreeMap::new(),
        compositions: BTreeMap::new(),
        file_targets: BTreeMap::new(),
        forms: BTreeMap::new(),
        readers: BTreeMap::new(),
        groups: BTreeMap::from([("hug", groups::Group::default())]),
        checked_limits: BTreeSet::new(),
        imported: BTreeMap::new(),
        remaining_claims: 4096,
        remaining_bytes: 16 * 1024 * 1024,
        hints: aliases::Aliases::default(),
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
    // Only explicit saved example checks read adjacent evidence. Keep source
    // positions and all unrelated diagnostics tied to the original syntax.
    let enriched = companions
        .then(|| super::adjacent::example_body(path, body))
        .flatten();
    let example_body = enriched.as_deref().unwrap_or(body);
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
    if text.contains("hug") && matches!(inputs, siblings::Inputs::Disk) {
        let declared = match &script {
            Ok(Some(script)) => needs::Declared::script(&script.dependencies),
            Ok(None) => needs::Declared::project(path),
            Err(_) => None,
        };
        if let Some(declared) = declared {
            for need in declared.missing(body) {
                let (shown, extra, place) = (need.shown, need.extra, declared.place);
                checks.report(
                    "HUG-NEED-001",
                    "unresolved",
                    need.range,
                    None,
                    format!("{shown} needs hug[{extra}], which {place} does not list."),
                    format!("Add \"hug[{extra}]\" to the dependencies."),
                );
            }
        }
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
    let mut columns = BTreeMap::new();
    if let (Ok(exports), Ok(_)) = (exports, &script) {
        let mut lookup_hovers = BTreeMap::new();
        let check_records = text.contains("dataclass");
        let check_columns = text.contains("columns") && check_records;
        let check_examples = text.contains("example") || text.contains(">>> ");
        let check_bounds =
            text.contains("Range") || text.contains("Length") || text.contains("pydantic");
        let check_dependencies = ["required_if", "requires_positive", "not_before"]
            .iter()
            .any(|name| text.contains(name));
        if text.contains("inject")
            || text.contains('{')
            || check_records
            || check_examples
            || check_bounds
            || check_dependencies
        {
            let mut bindings = None;
            checks.hints = aliases::collect(body, &exports, &mut bindings);
            if text.contains("inject") {
                for f in body.iter().filter_map(Stmt::as_function_def_stmt) {
                    let mut fields = vec![];
                    let Some(review) =
                        super::composition::expand(f, body, &checks.hints, &mut fields)
                    else {
                        continue;
                    };
                    let name = f.name.as_str();
                    if checks.editor.is_some() && review.unresolved.is_none() {
                        // Expose names only. The rendered signature may include defaults.
                        let public = fields
                            .iter()
                            .map(|field| field.name.as_str())
                            .collect::<Vec<_>>()
                            .join(", ");
                        for parameter in f.parameters.iter() {
                            let id = parameter.name();
                            let prefix = format!("{name}.{id} <- ");
                            if let Some(edge) =
                                review.dependencies.iter().find(|s| s.starts_with(&prefix))
                            {
                                lookup_hovers.insert(
                                    id.start().to_usize(),
                                    format!("{edge}\nHug inputs: {public}"),
                                );
                            }
                        }
                    }
                    checks.compositions.insert(name, fields);
                    if let Some(reason) = &review.unresolved {
                        checks.report(
                            "HUG-COMPOSE-001",
                            "unresolved",
                            f.name.range(),
                            None,
                            reason.as_str(),
                            "Use distinct named inputs and local loader definitions.",
                        );
                    }
                    if let Some(out) = reviews
                        .as_deref_mut()
                        .filter(|_| exports.includes(name) && exports.remains_function(name))
                    {
                        out.push(CheckedComposition {
                            name: name.to_owned(),
                            signature: super::signature_with_aliases(f, &checks.hints).0,
                            composition: review,
                        });
                    }
                }
            }
            if check_dependencies {
                for range in super::dependencies::unresolved(body, &checks.hints) {
                    checks.report("HUG-RULE-001","unresolved",range,None,
                        "Cannot verify the declared field relationship from source.",
                        "Use distinct public fields and one rule per target. Match equals to a declared choice, use a boolean trigger, or use matching date or time types for not_before.",
                    );
                }
            }
            if check_records {
                for range in std::mem::take(&mut checks.hints.records.unresolved_refresh) {
                    checks.report("HUG-REFRESH-001","unresolved",range,None,
                        "Cannot verify this record refresh from source.",
                        "Use hug.refresh(recent, after=save) once with a list reader or recent(cursor=None, limit=20) -> hug.Page[Record] and distinct earlier public writers. Only optional keyword-only string Literal filters are allowed. Use after=(save, correct) for several writers.",
                    );
                }
                if text.contains("collection") {
                    let mut issues = vec![];
                    storage::collect(
                        body,
                        &exports,
                        &checks.hints,
                        bindings.get_or_insert_with(|| super::bindings::Names::collect(body)),
                        |code, range, root, help| issues.push((code, range, root, help)),
                    );
                    for (code, range, root, help) in issues {
                        checks.report(
                            code,
                            "unresolved",
                            range,
                            Some(root),
                            "Unsupported stored field declaration.",
                            help,
                        );
                    }
                }
                record_types::check(
                    &mut checks,
                    body,
                    &exports,
                    bindings.get_or_insert_with(|| super::bindings::Names::collect(body)),
                );
            }
            if check_columns {
                columns = tables::declared(body, &exports, &checks.hints, bindings.as_ref());
            }
            if check_bounds {
                for stmt in body {
                    let Stmt::FunctionDef(function) = stmt else {
                        continue;
                    };
                    if !exports.includes(function.name.as_str()) {
                        continue;
                    }
                    let params = &function.parameters;
                    for arg in params
                        .posonlyargs
                        .iter()
                        .chain(&params.args)
                        .chain(&params.kwonlyargs)
                    {
                        if let Some(hint) = arg.parameter.annotation().filter(|_| {
                            !arg.parameter.name.starts_with('_')
                                && !super::hide_default(&arg.parameter.name)
                        }) {
                            checks.bounds(hint, arg.default());
                        }
                    }
                    if let Some(hint) = function.returns.as_deref() {
                        checks.bounds(hint, None);
                    }
                }
            }
            if check_examples {
                let import = super::surfaces::hug_import(body, &mut bindings, false)
                    .map(|i| body[i].start());
                for stmt in example_body {
                    let Stmt::FunctionDef(function) = stmt else {
                        continue;
                    };
                    if !exports.includes(function.name.as_str()) {
                        continue;
                    }
                    checks.examples(function, import.is_some_and(|i| i < function.start()));
                }
            }
        }
        if checks.editor.is_some() || text.contains("File") {
            let fields = hover::collect(body, &exports, |name, range, field| {
                if field.control.is_some() {
                    checks.file_targets.insert(name, range);
                } else {
                    checks.report(
                        "HUG-FILE-001",
                        if field.file.is_none() {
                            "unresolved"
                        } else {
                            "error"
                        },
                        range,
                        None,
                        "Cannot offer a file chooser for this input.",
                        field.reason.as_str(),
                    );
                }
            });
            if let Some(index) = &mut checks.editor {
                index.fields = fields;
                for field in &mut index.fields {
                    if let Some(reason) = lookup_hovers.get(&field.span.start) {
                        field.control = Some("injected");
                        field.reason.clone_from(reason);
                    }
                }
            }
        }
    }
    let mut bindings = None;
    let import = surfaces::hug_import(body, &mut bindings, false);
    // Snippets may omit the import. An explicitly unrelated binding is different.
    if import.is_none()
        && surfaces::hug_import(body, &mut bindings, true).is_none()
        && !bindings
            .get_or_insert_with(|| super::bindings::Names::collect(body))
            .unbound("hug")
    {
        checks.groups.remove("hug");
    }
    checks.imported = surfaces::imported_groups(
        path,
        body,
        inputs,
        checks.editor.as_mut().map(|e| &mut e.dependencies),
    );
    let mut command_claims = None;
    for (index, stmt) in body.iter().enumerate() {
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
                    checks.route(call, decorator.range(), Some(function));
                }
            }
        } else {
            // Imported functions can also be bound directly at module scope,
            // e.g. hug.get("/reports")(reports). A factory alone binds nothing.
            let Some(outer) = surfaces::outer(stmt) else {
                continue;
            };
            if import.is_some_and(|i| index > i) {
                if let Some(name) = surfaces::group_name(stmt, bindings.as_ref().unwrap()) {
                    checks.group(name, outer);
                    continue;
                }
            }
            if let Expr::Call(route) = outer.func.as_ref() {
                let target = form_target(outer)
                    .and_then(|name| checks.functions.get(name))
                    .copied();
                checks.route(route, outer.range(), target);
            } else if member(outer) == Some("mount") && checks.groups.contains_key("hug") {
                checks.compose("hug", outer);
            } else if let Some((owner, "include")) = surfaces::receiver(outer) {
                if owner != "hug" && checks.groups.contains_key(owner) {
                    if matches!(inputs, siblings::Inputs::Disk)
                        && !outer.arguments.args.is_empty()
                        && !outer
                            .arguments
                            .args
                            .first()
                            .and_then(Expr::as_name_expr)
                            .is_some_and(|n| checks.groups.contains_key(n.id.as_str()))
                    {
                        if let Some(labels) = command_claims
                            .get_or_insert_with(|| super::commands::contract(path))
                            .as_ref()
                            .and_then(|claims| claims.labels.get(&outer.start()))
                        {
                            for label in labels {
                                checks.claim_command(owner, label, outer.range());
                            }
                            continue;
                        }
                    }
                    checks.compose(owner, outer);
                }
            } else if let Some((owner, "cli")) = surfaces::receiver(outer).filter(|(owner, _)| {
                *owner != "hug"
                    && checks.groups.contains_key(owner)
                    && matches!(stmt, Stmt::Expr(_))
                    && !outer.arguments.args.is_empty()
                    && outer
                        .arguments
                        .args
                        .iter()
                        .all(|arg| matches!(arg, Expr::Name(_) | Expr::Attribute(_)))
            }) {
                if !matches!(inputs, siblings::Inputs::Disk) {
                    checks.unresolved_group(outer.range());
                    continue;
                }
                if let Some(labels) = command_claims
                    .get_or_insert_with(|| super::commands::contract(path))
                    .as_ref()
                    .and_then(|claims| claims.labels.get(&outer.start()))
                {
                    for label in labels {
                        checks.claim_command(owner, label, outer.range());
                    }
                } else {
                    checks.unresolved_group(outer.range());
                }
            } else if member(outer) == Some("assets") {
                checks.route(outer, outer.range(), None);
            } else if matches!(stmt, Stmt::Expr(_)) {
                // An assignment can save a decorator for later. A bare
                // expression discards it without registering a function.
                let Some((owner, kind)) = surfaces::receiver(outer) else {
                    continue;
                };
                if checks.groups.contains_key(owner)
                    && (surfaces::group_method(kind)
                        || owner == "hug" && matches!(kind, "ui" | "page" | "mcp" | "web" | "tui"))
                {
                    checks.report(
                        "HUG-BINDING-001",
                        "error",
                        outer.range(),
                        None,
                        format!("{owner}.{kind}(...) has no function to register."),
                        format!(
                            "Use {owner}.{kind}(...)(your_function) or put @{owner}.{kind}(...) above the function definition."
                        ),
                    );
                }
            }
        }
    }
    if matches!(inputs, siblings::Inputs::Disk)
        && (command_claims.is_some()
            || text.contains("Command")
            || text.contains("cli")
            || text.contains("include"))
    {
        if let Some(contract) =
            command_claims.get_or_insert_with(|| super::commands::contract(path))
        {
            for (range, message, hint) in &contract.errors {
                checks.report("HUG-CLI-001", "error", *range, None, message, *hint);
            }
        }
    }
    if let (true, Ok(metadata)) = (companions, script) {
        // Syntax, export, script and duplicate declaration failures already
        // have source diagnostics. Never guess a target in an ambiguous file.
        if let Ok(targets) = super::select_body(
            path,
            text,
            example_body,
            metadata,
            false,
            |_| true,
            (inputs, None),
        ) {
            for target in targets {
                if let Some(function) = checks.functions.get(target.name.as_str()) {
                    checks.companion(&target, function.name.range());
                }
            }
        }
    }
    if text.contains("clear_on_success")
        || text.contains("focus_on_success")
        || text.contains("filters")
        || text.contains("columns")
    {
        checks.forms = siblings::resolve(&mut checks, body, inputs, &mut columns);
    }
    for stmt in body {
        checks.visit_stmt(stmt);
    }
    let assigned_events = keys::check(&mut checks, body);
    tables::check(&mut checks, body, assigned_events, columns);
    if let (Some(output), Some(index)) = (editor, checks.editor) {
        *output = index;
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
    fn cli_limits_are_not_http_validation() {
        for marker in [
            "@hug.bounds(age=(18, None))",
            "@hug.option('age', minimum=18)",
            "@hug.argument('age', bounds=(18, None))",
        ] {
            let text =
                format!("@hug.get('/age')\n{marker}\n@hug.post('/age')\ndef adult(age: int): pass");
            let findings = analyze_editor(&text).diagnostics;
            assert_eq!(findings.len(), 1, "{text}");
            assert_eq!(findings[0].code, "HUG-CLI-002");
        }
        for marker in ["hug.Option(ge=18)", "hug.Argument(lt=18)"] {
            let text =
                format!("def adult(age: Annotated[int, {marker}]): pass\nhug.get('/age')(adult)");
            let findings = analyze_editor(&text).diagnostics;
            assert_eq!(findings.len(), 1, "{text}");
            assert_eq!(findings[0].code, "HUG-CLI-002");
        }
        for text in [
            "@hug.bounds(age=(18, None))\ndef adult(age: int): pass",
            "@hug.get('/age')\n@hug.option('age', help='Age')\ndef adult(age: Annotated[int, hug.Range(ge=18)]): pass",
            "hug = other\n@hug.get('/age')\n@hug.bounds(age=(18, None))\ndef adult(age: int): pass",
        ] {
            assert!(analyze_editor(text).diagnostics.is_empty(), "{text}");
        }
    }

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
    fn unsaved_source_never_uses_sibling_files() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("app.py");
        let text = "from send import send\nhug.form(function=send, focus_on_success='text')\n";
        std::fs::write(&path, text).unwrap();
        std::fs::write(dir.path().join("send.py"), "def send(text): pass").unwrap();
        assert!(check(&path).unwrap().is_empty());
        for findings in [check_text(&path, text), analyze_editor(text).diagnostics] {
            assert_eq!(findings.len(), 1);
            assert_eq!(findings[0].code, "HUG-FORM-002");
            assert_eq!(findings[0].severity, "unresolved");
        }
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
