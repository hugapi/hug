//! Narrow hints for missing record types. Point to source, never repeat a
//! literal, expression or identifier from it in a startup diagnostic.
use super::Checks;
use crate::parse::{
    bindings::Names, exports::Exports, hide_default, nullable_member, records, typing_name,
};
use ruff_python_ast::{Expr, Stmt};
use ruff_text_size::{Ranged, TextRange};
use std::collections::{BTreeMap, BTreeSet};

pub(super) fn imported(body: &[Stmt], module: Option<&str>, name: &str) -> bool {
    body.iter().any(|stmt| match stmt {
        Stmt::ImportFrom(i) if i.level == 0 && i.module.as_deref() == module => i
            .names
            .iter()
            .any(|n| n.name.as_str() == name && n.asname.is_none()),
        Stmt::Import(i) if module.is_none() => i
            .names
            .iter()
            .any(|n| n.name.as_str() == name && n.asname.is_none()),
        _ => false,
    })
}

fn missing(names: &Names, name: &str) -> bool {
    // Limit this to simple type spellings. Leave built-in exceptions and
    // non-type constants alone, even where they would be unusual choices.
    name.starts_with(char::is_uppercase)
        && names.unbound(name)
        && !name.ends_with("Error")
        && !name.ends_with("Exception")
        && !name.ends_with("Warning")
        && !matches!(
            name,
            "Ellipsis"
                | "NotImplemented"
                | "BaseExceptionGroup"
                | "ExceptionGroup"
                | "GeneratorExit"
                | "KeyboardInterrupt"
                | "SystemExit"
                | "StopAsyncIteration"
                | "StopIteration"
        )
}

fn clock(hint: &Expr) -> bool {
    let target = match hint {
        Expr::Call(call) => &*call.func,
        other => other,
    };
    matches!(target, Expr::Attribute(a) if matches!(a.attr.as_str(), "now" | "utcnow" | "today")
        && matches!(&*a.value, Expr::Name(n) if n.id == "datetime"))
}

// Limit advice to proven simple declarations. Never evaluate a factory,
// call an alias or inspect the contents of a private field.
fn defaults(
    checks: &mut Checks<'_>,
    class: &ruff_python_ast::StmtClassDef,
    names: &Names,
    datetime: bool,
    field: bool,
) {
    for stmt in &class.body {
        let Stmt::AnnAssign(a) = stmt else { continue };
        let (Expr::Name(n), Expr::Name(hint), Some(value)) =
            (&*a.target, &*a.annotation, a.value.as_deref())
        else {
            continue;
        };
        if n.id.starts_with('_') || hide_default(&n.id) {
            continue;
        }
        let timestamp = hint.id == "datetime" && datetime;
        let mut default = value;
        if let Expr::Call(call) = value {
            if field && matches!(&*call.func,Expr::Name(f) if f.id=="field") {
                let arg = |key| call.arguments.find_keyword(key).map(|kw| &kw.value);
                if let Some(factory) = arg("default_factory") {
                    let generated =
                        matches!(arg("init"), Some(Expr::BooleanLiteral(b)) if !b.value);
                    if timestamp
                        && (clock(factory) && matches!(factory, Expr::Call(_))
                            || !generated && (clock(factory) || matches!(factory, Expr::Lambda(_))))
                    {
                        timestamp_hint(checks, factory);
                    }
                    continue;
                }
                let Some(v) = arg("default") else { continue };
                default = v;
            }
        }
        if timestamp && clock(default) {
            timestamp_hint(checks, default);
            continue;
        }
        if !matches!(
            default,
            Expr::NumberLiteral(_)
                | Expr::StringLiteral(_)
                | Expr::BooleanLiteral(_)
                | Expr::NoneLiteral(_)
        ) {
            continue;
        }
        let valid = match hint.id.as_str() {
            "datetime" if timestamp => false,
            kind if !names.unbound(kind) => continue,
            "str" => matches!(default, Expr::StringLiteral(_)),
            "bool" => matches!(default, Expr::BooleanLiteral(_)),
            "int" => matches!(default,Expr::NumberLiteral(v) if v.value.is_int()),
            "float" => matches!(default,Expr::NumberLiteral(v) if v.value.is_float()),
            _ => continue,
        };
        if !valid {
            checks.report(
                "HUG-RECORD-006",
                "unresolved",
                default.range(),
                None,
                "The field's default does not match its declared type.",
                "Remove the default to require input or use a matching value. For None, allow it explicitly with T | None.",
            );
        }
    }
}

fn timestamp_hint(checks: &mut Checks<'_>, value: &Expr) {
    checks.report(
        "HUG-RECORD-005",
        "unresolved",
        value.range(),
        None,
        "A generated time needs a callable factory outside the form.",
        "Import field from dataclasses and UTC, datetime from datetime. Use field(init=False, default_factory=lambda: datetime.now(UTC)) to compute a fresh time for each record.",
    );
}

pub(super) fn check<'a>(
    checks: &mut Checks<'a>,
    body: &'a [Stmt],
    exports: &Exports,
    names: &Names,
) {
    if names.dynamic
        || !names.unique("dataclass")
        || !imported(body, Some("dataclasses"), "dataclass")
    {
        return;
    }
    let classes: BTreeSet<_> = body
        .iter()
        .filter_map(|stmt| match stmt {
            Stmt::ClassDef(c) if exports.public_class(c) && records::plain(c) => {
                Some(c.name.as_str())
            }
            _ => None,
        })
        .collect();
    if classes.is_empty() {
        return;
    }

    let annotation = |name: &str| names.unique(name) && imported(body, Some("typing"), name);
    let literal = annotation("Literal");
    let annotated = annotation("Annotated");
    let typing = names.unique("typing") && imported(body, None, "typing");
    let mut aliases: BTreeMap<_, TextRange> = BTreeMap::new();
    for stmt in body {
        let Stmt::AnnAssign(a) = stmt else { continue };
        let (Expr::Name(alias), Expr::Subscript(s), None) = (&*a.target, &*a.annotation, &a.value)
        else {
            continue;
        };
        let name = alias.id.as_str();
        if !name.starts_with(char::is_uppercase) || !names.unique(name) {
            continue;
        }
        let recognized = match (&*s.value, typing_name(&s.value)) {
            (Expr::Name(_), Some("Literal")) => literal,
            (Expr::Name(_), Some("Annotated")) => annotated,
            (Expr::Attribute(_), Some("Literal" | "Annotated")) => typing,
            _ => false,
        };
        if recognized {
            aliases.insert(name, alias.range());
        }
    }
    let module = names.unique("datetime") && imported(body, None, "datetime");
    let datetime =
        module || (names.unique("datetime") && imported(body, Some("datetime"), "datetime"));
    let field = names.unique("field") && imported(body, Some("dataclasses"), "field");
    for stmt in body {
        if let Stmt::ClassDef(c) = stmt {
            if classes.contains(c.name.as_str()) && records::plain(c) {
                defaults(checks, c, names, datetime && !module, field);
            }
        }
    }
    let mut checked = BTreeSet::new();
    let mut inspect = |hint: &Expr, field: bool| {
        let hint = nullable_member(hint).unwrap_or(hint);
        let list_error = match hint {
            Expr::Subscript(s) if matches!(&*s.value, Expr::Name(n) if n.id == "list" && names.unbound("list")) =>
            {
                matches!(&*s.slice, Expr::Name(n) if missing(names,&n.id))
            }
            Expr::Name(n) if missing(names, &n.id) => {
                n.id.strip_prefix("List")
                    .is_some_and(|name| classes.contains(name))
            }
            _ => false,
        };
        if list_error {
            checks.report(
                "HUG-RECORD-002",
                "unresolved",
                hint.range(),
                None,
                "The list annotation refers to an unknown record type.",
                "Use list[Record] with the exact class name inside the brackets. Define or import that class.",
            );
        } else if field {
            let resolved = match hint {
                Expr::Name(n) => checks
                    .hints
                    .values
                    .get(n.id.as_str())
                    .copied()
                    .unwrap_or(hint),
                _ => hint,
            };
            if checked.insert(resolved.start()) && checks.hints.trusted_literal(resolved) {
                if let Expr::Subscript(s) = resolved {
                    let non_text = |e: &Expr| {
                        matches!(
                            e,
                            Expr::NumberLiteral(_) | Expr::BooleanLiteral(_) | Expr::NoneLiteral(_)
                        )
                    };
                    if typing_name(&s.value) == Some("Literal")
                        && (non_text(&s.slice)
                            || matches!(&*s.slice, Expr::Tuple(t) if t.elts.iter().any(non_text)))
                    {
                        checks.report(
                            "HUG-RECORD-007",
                            "unresolved",
                            resolved.range(),
                            None,
                            "Automatic record choices need string Literal values.",
                            "Use text choices such as Literal[\"A\", \"B\"] or a scalar field with explicit validation.",
                        );
                    }
                }
            }
            if (datetime && clock(hint))
                || matches!(hint, Expr::Name(n) if n.id == "datetime" && (module || names.unbound("datetime")))
            {
                checks.report(
                    "HUG-RECORD-003",
                    "unresolved",
                    hint.range(),
                    None,
                    "The timestamp annotation must name the datetime type.",
                    "Use from datetime import datetime. For an automatic timestamp, import field from dataclasses and use recorded: datetime = field(default_factory=datetime.now, init=False).",
                );
            } else if let Expr::Name(n) = hint {
                if let Some(span) = aliases.remove(n.id.as_str()) {
                    checks.report(
                        "HUG-RECORD-001",
                        "unresolved",
                        span,
                        Some(n.range()),
                        "A colon annotates a variable without assigning the type alias used by this record.",
                        "Use = instead of : for the type alias, for example Choice = Literal[\"A\", \"B\"].",
                    );
                } else if missing(names, &n.id) {
                    checks.report(
                        "HUG-RECORD-004",
                        "unresolved",
                        hint.range(),
                        None,
                        "The dataclass field refers to an unknown type.",
                        "Check the spelling of the field type and define or import it in this module.",
                    );
                }
            }
        }
    };
    for stmt in body {
        match stmt {
            Stmt::ClassDef(c) if exports.public_class(c) && records::plain(c) => {
                for item in &c.body {
                    if let Stmt::AnnAssign(a) = item {
                        if matches!(&*a.target, Expr::Name(n) if !n.id.starts_with('_') && !hide_default(&n.id))
                        {
                            inspect(&a.annotation, true);
                        }
                    }
                }
            }
            Stmt::AnnAssign(a) if a.value.is_some() => inspect(&a.annotation, false),
            Stmt::FunctionDef(f) if exports.includes(&f.name) => {
                if let Some(hint) = &f.returns {
                    inspect(hint, false);
                }
            }
            _ => {}
        }
    }
}
