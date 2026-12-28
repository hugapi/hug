//! Reject known incompatibilities before emitting a page.
//! The final workspace layout pass checks identity and rebinding in both files.
use crate::routes;
use hug_source::{StaticField, Symbol};
use ruff_python_ast::{helpers::any_over_body, Expr, Stmt, StmtFunctionDef};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, PartialEq)]
pub(super) enum Role {
    Form(bool),
    Table(bool),
    Provider,
}

/// One index per source module in a single draft. Discard it after planning.
/// Keep only callable signatures. Function bodies can be substantially larger.
pub(super) struct Index {
    functions: BTreeMap<String, StmtFunctionDef>,
    excluded: BTreeSet<String>,
    generators: BTreeSet<String>,
}

impl Index {
    pub(super) fn read(text: &str) -> Result<Self, String> {
        let mut excluded: BTreeSet<_> = routes::inspect("Selected module", text)?
            .into_iter()
            .map(|route| route.name)
            .collect();
        let body = ruff_python_parser::parse_module(text)
            .map_err(|_| "Check the selected Python module.")?
            .into_syntax()
            .body;
        // CLI has no HTTP route. Also account for assigned and nested calls.
        any_over_body(&body, |expr| {
            let Expr::Call(call) = expr else { return false };
            let Expr::Call(factory) = call.func.as_ref() else {
                return false;
            };
            if matches!(&*factory.func, Expr::Attribute(a) if a.attr.as_str()=="cli"
                && matches!(a.value.as_ref(),Expr::Name(n) if n.id=="hug"))
            {
                if let Some(Expr::Name(n)) = call.arguments.find_argument_value("function", 0) {
                    excluded.insert(n.id.to_string());
                }
            }
            false
        });
        let mut functions = BTreeMap::new();
        let mut generators = BTreeSet::new();
        for stmt in body {
            let Stmt::FunctionDef(mut f) = stmt else {
                continue;
            };
            let name = f.name.to_string();
            if !f.decorator_list.is_empty() {
                excluded.insert(name);
                continue;
            }
            if any_over_body(&f.body, |e| {
                matches!(e, Expr::Yield(_) | Expr::YieldFrom(_))
            }) {
                generators.insert(name);
                continue;
            }
            f.body = Default::default();
            if functions.insert(name.clone(), f).is_some() {
                excluded.insert(name);
            }
        }
        Ok(Self {
            functions,
            excluded,
            generators,
        })
    }

    /// Returns whether the control receives the authenticated account.
    pub(super) fn validate(&self, text: &str, symbol: &Symbol, role: Role) -> Result<bool, String> {
        let name = &symbol.name;
        let review = || {
            format!("Review the original bindings of {name} in Python before exposing it on a new page.")
        };
        if !symbol.public || !symbol.authored_surfaces.is_empty() || !symbol.warnings.is_empty() {
            return Err(review());
        }
        if self.excluded.contains(name) {
            return Err(review());
        }
        if self.generators.contains(name) {
            return Err(format!("Choose a regular return value for {name}. Generators cannot be used as page controls."));
        }
        let f = self.functions.get(name).ok_or_else(review)?;
        let guarded = matches!(role, Role::Form(true) | Role::Table(true));
        let mut inputs = BTreeSet::new();
        for input in f.parameters.iter() {
            if !inputs.insert(input.name().as_str()) {
                return Err(format!("Remove the duplicate parameter in {name}."));
            }
            if guarded
                && input.name() == "_actor"
                && (input.default().is_some()
                    || input
                        .annotation()
                        .is_some_and(|t| !matches!(t, Expr::Name(n) if n.id=="str")))
            {
                return Err("Use a required _actor parameter accepting text.".into());
            }
        }
        if role == Role::Provider {
            if hug_source::actor_provider(f) && hug_source::stable_binding(text, name) {
                return Ok(false);
            }
            return Err(
                "Choose a uniquely defined synchronous provider with signature (request) -> str."
                    .into(),
            );
        }
        // Source fields deliberately omit private dependencies. A default can
        // change authorization behavior just as much as a required argument.
        if f.parameters.iter().any(|p| {
            p.name().starts_with('_')
                && !(guarded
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
        if f.parameters.vararg.is_some() || f.parameters.kwarg.is_some() {
            return Err(format!(
                "Choose a function with fixed inputs and a regular return value for {name}."
            ));
        }
        if symbol.fields.iter().any(|field| field.has_file_hint()) {
            return Err(format!(
                "{name} takes a file. Use a standalone UI for file inputs."
            ));
        }
        if matches!(role, Role::Table(_)) {
            validate_reader(f, symbol)?;
        } else {
            for field in &symbol.fields {
                // hug-source expands a required local dataclass only after
                // checking its constructor fields and their defaults. The
                // dotted leaf is a control, not a second Python argument.
                let input = match field.name.split_once('.') {
                    Some((root, leaf)) if !leaf.contains('.') && field.item_fields.is_empty() => {
                        root
                    }
                    Some(_) => return Err(review()),
                    None => &field.name,
                };
                let parameter = f.parameters.find(input).ok_or_else(review)?;
                if field.control.is_none() || !compatible_default(field, parameter.default()) {
                    return Err(format!("Review {name} in Python. Each form input needs a supported public control and compatible default."));
                }
            }
        }
        Ok(inputs.contains("_actor"))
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
    crate::actors::looks_like_actor(symbol)
        && Index::read(source)
            .and_then(|index| index.validate(source, symbol, Role::Provider))
            .is_ok()
}
