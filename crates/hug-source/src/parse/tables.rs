//! Literal table options and form events in literal layouts. Never execute a reader.
use super::{member, Checks};
use crate::parse::{
    aliases::Aliases,
    bindings::Names,
    exports::Exports,
    layouts::{peer_name, BindingChanges},
};
use ruff_python_ast::{
    visitor::{self, Visitor},
    Expr, ExprCall, Number, Stmt, UnaryOp,
};
use ruff_text_size::{Ranged, TextRange, TextSize};
use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;

pub(super) type Columns<'a> = BTreeMap<&'a str, (TextRange, Rc<BTreeSet<String>>)>;

pub(super) fn uses_hug(body: &[Stmt], names: &Names<'_>) -> bool {
    names.unique("hug") && body.iter().any(|stmt| {
        matches!(stmt, Stmt::Import(import) if import.names.iter().any(|a| a.name.as_str() == "hug" && a.asname.is_none()))
    })
}

// Keep only the public names of a known sequence of records. All aliases
// of the same reader share the same allocation.
pub(super) fn row(hints: &Aliases<'_>, start: TextSize) -> Option<Rc<BTreeSet<String>>> {
    let (ty, fields) = hints.outputs.get(&start)?;
    (ty.starts_with("hug.Page[") || ty.starts_with("list["))
        .then(|| Rc::new(fields.iter().map(|field| field.name.clone()).collect()))
}

pub(super) fn declared<'a>(
    body: &'a [Stmt],
    exports: &Exports<'_>,
    hints: &Aliases<'_>,
    names: Option<&Names<'_>>,
) -> Columns<'a> {
    let mut columns = Columns::new();
    let Some(names) = names else { return columns };
    if hints.outputs.is_empty() || !uses_hug(body, names) {
        return columns;
    }
    for stmt in body {
        let Stmt::FunctionDef(f) = stmt else { continue };
        let name = f.name.as_str();
        if f.decorator_list.is_empty()
            && names.unique(name)
            && exports.includes(name)
            && exports.remains_function(name)
        {
            if let Some(fields) = row(hints, f.start()) {
                columns.insert(name, (f.name.range(), fields));
            }
        }
    }
    if !columns.is_empty() && !BindingChanges::stable(body, columns.keys().copied()) {
        columns.clear();
    }
    columns
}

pub(super) fn check<'a>(
    checks: &mut Checks<'a>,
    body: &'a [Stmt],
    assigned_events: BTreeSet<TextSize>,
    columns: Columns<'a>,
) {
    Tables {
        checks,
        forms: BTreeSet::new(),
        assigned_events,
        columns,
        layout: None,
    }
    .visit_body(body);
}

struct Tables<'c, 'a> {
    checks: &'c mut Checks<'a>,
    forms: BTreeSet<&'a str>,
    assigned_events: BTreeSet<TextSize>,
    layout: Option<Layout<'a>>,
    columns: Columns<'a>,
}

// Index each literal layout once, even when many readers share one form.
// Only positional children of rows and columns establish membership.
#[derive(Default)]
struct Layout<'a> {
    names: BTreeMap<&'a str, usize>,
    tables: BTreeSet<TextSize>,
}

impl<'a> Layout<'a> {
    fn collect(&mut self, group: &'a ExprCall) {
        for child in &group.arguments.args {
            match child {
                Expr::Name(name) => *self.names.entry(name.id.as_str()).or_default() += 1,
                Expr::Call(call) => match member(call) {
                    Some("row" | "column") => self.collect(call),
                    Some("table") => {
                        self.tables.insert(call.start());
                    }
                    _ => {}
                },
                _ => {}
            }
        }
    }
}

impl<'a> Visitor<'a> for Tables<'_, 'a> {
    fn visit_body(&mut self, body: &'a [Stmt]) {
        self.forms.clear();
        for stmt in body {
            // Only carry straight-line, single-name assignments forward.
            // An import, branch, nested scope or unpacking can change bindings.
            if let Stmt::Assign(assignment) = stmt {
                if let [Expr::Name(name)] = assignment.targets.as_slice() {
                    self.visit_expr(&assignment.value);
                    self.forms.remove(name.id.as_str());
                    if matches!(&*assignment.value, Expr::Call(call) if member(call) == Some("form"))
                    {
                        self.forms.insert(name.id.as_str());
                    }
                    continue;
                }
            }
            if !matches!(stmt, Stmt::Expr(_) | Stmt::Return(_)) {
                self.forms.clear();
            }
            visitor::walk_stmt(self, stmt);
            self.forms.clear();
        }
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        match expr {
            Expr::Named(_)
            | Expr::Lambda(_)
            | Expr::Generator(_)
            | Expr::ListComp(_)
            | Expr::DictComp(_)
            | Expr::SetComp(_) => self.forms.clear(),
            Expr::Call(call)
                if self.layout.is_none() && matches!(member(call), Some("column" | "row")) =>
            {
                let mut layout = Layout::default();
                layout.collect(call);
                self.layout = Some(layout);
                visitor::walk_expr(self, expr);
                self.layout = None;
                return;
            }
            _ => {}
        }
        visitor::walk_expr(self, expr);
        if let Expr::Call(call) = expr {
            if member(call) == Some("table") {
                self.table(call);
            }
        }
    }
}

fn reader_name(call: &ExprCall) -> Option<&str> {
    match call.arguments.find_argument_value("reader", 0) {
        Some(Expr::Name(n)) => Some(n.id.as_str()),
        _ => None,
    }
}

pub(super) fn literal(value: &Expr) -> bool {
    value.is_literal_expr()
        || matches!(
            value,
            Expr::List(_) | Expr::Tuple(_) | Expr::Set(_) | Expr::Dict(_)
        )
}

pub(super) fn event_name(value: &Expr) -> Option<&str> {
    let Expr::Attribute(attr) = value else {
        return None;
    };
    let Expr::Name(name) = attr.value.as_ref() else {
        return None;
    };
    (attr.attr.as_str() == "success").then_some(name.id.as_str())
}

impl Tables<'_, '_> {
    fn unresolved(&mut self, value: &Expr, option: &str, correction: &str) {
        self.checks.report(
            "HUG-TABLE-005",
            "unresolved",
            value.range(),
            None,
            format!("Cannot verify {option} from source."),
            correction,
        );
    }

    fn table(&mut self, call: &ExprCall) {
        let mut event = None;
        for keyword in &call.arguments.keywords {
            let value = &keyword.value;
            match keyword.arg.as_deref() {
                Some("columns") => self.columns(call, value),
                Some("filters") => self.filters(call, value),
                Some("notify_peers") if !matches!(value, Expr::NoneLiteral(_)) => {
                    let present = |name| {
                        call.arguments
                            .find_keyword(name)
                            .is_some_and(|kw| !matches!(kw.value, Expr::NoneLiteral(_)))
                    };
                    let correction = "Name the audience with 1–64 ASCII letters, digits, _ or -. Connect refresh_on or invalidate_on and omit refresh_every.";
                    if (!present("refresh_on") && !present("invalidate_on"))
                        || present("refresh_every")
                        || (literal(value) && !peer_name(value))
                    {
                        self.checks.report(
                            "HUG-TABLE-004",
                            "error",
                            value.range(),
                            None,
                            "Check the shared table notice.",
                            correction,
                        );
                    } else if !peer_name(value) {
                        self.unresolved(value, "notify_peers", correction);
                    }
                }
                Some(name @ ("page_size" | "refresh_every")) => self.limit(value, name),
                Some(name @ ("refresh_on" | "invalidate_on"))
                    if !matches!(value, Expr::NoneLiteral(_)) =>
                {
                    let sources = match (name, value) {
                        ("refresh_on", Expr::Tuple(group)) => group.elts.as_slice(),
                        _ => std::slice::from_ref(value),
                    };
                    // A tuple may contain valid events passed to a helper.
                    // Only reject mistakes visible without resolving names.
                    let mut seen = BTreeSet::new();
                    if sources.is_empty()
                        || sources.iter().any(|source| {
                            literal(source)
                                || event_name(source).is_some_and(|owner| !seen.insert(owner))
                        })
                    {
                        self.checks.report(
                            "HUG-TABLE-004",
                            "error",
                            value.range(),
                            None,
                            format!("{name} needs a form success event."),
                            "Use a form's .success on this page. For multiple refresh_on events, list each once in a tuple.",
                        );
                    } else if let Some(source) = sources.iter().find(|s| !self.form_event(call, s))
                    {
                        self.unresolved(
                            source,
                            name,
                            "Place each named form in the same row or column tree and use its .success event.",
                        );
                    } else {
                        if let Some(first) = event {
                            self.checks.report(
                                "HUG-TABLE-004",
                                "error",
                                value.range(),
                                Some(first),
                                "This table sets both refresh_on and invalidate_on.",
                                "Choose either refresh_on or invalidate_on.",
                            );
                        }
                        event = Some(value.range());
                    }
                }
                None => self.unresolved(
                    value,
                    "unpacked table options",
                    "Write the table options as explicit keywords.",
                ),
                _ => {}
            }
        }
    }

    fn form_event(&self, table: &ExprCall, value: &Expr) -> bool {
        if self.assigned_events.contains(&value.start()) {
            return true;
        }
        let (Some(layout), Some(name)) = (&self.layout, event_name(value)) else {
            return false;
        };
        self.forms.contains(name)
            && layout.tables.contains(&table.start())
            && layout.names.get(name) == Some(&1)
    }

    fn filters(&mut self, call: &ExprCall, value: &Expr) {
        const CORRECTION: &str = "List each public keyword-only reader filter once. Use a string Literal with a default from its choices. Exclude private, sensitive, cursor and limit parameters.";
        let items = match value {
            Expr::List(list) => &list.elts,
            Expr::Tuple(tuple) => &tuple.elts,
            _ => return self.invalid_filter(value, CORRECTION),
        };
        let reader = reader_name(call);
        let mut seen = BTreeSet::new();
        for item in items {
            let Expr::StringLiteral(text) = item else {
                self.invalid_filter(item, CORRECTION);
                continue;
            };
            let name = text.value.to_str();
            if name.is_empty()
                || name.starts_with('_')
                || name.contains('.')
                || crate::hide_default(name)
                || matches!(name, "cursor" | "limit")
                || !seen.insert(name)
            {
                self.invalid_filter(item, CORRECTION);
                continue;
            }
            match reader.and_then(|target| self.checks.readers.get(target)) {
                Some(fields) if fields.allowed.contains(name) => {}
                Some(fields) if !fields.unknown.contains(name) => {
                    self.invalid_filter(item, CORRECTION)
                }
                _ => self.unresolved(item, "filters", CORRECTION),
            }
        }
    }

    fn invalid_filter(&mut self, value: &Expr, correction: &str) {
        if literal(value) {
            self.checks.report(
                "HUG-TABLE-006",
                "error",
                value.range(),
                None,
                "Invalid table filter.",
                correction,
            );
        } else {
            self.unresolved(value, "filters", correction);
        }
    }

    fn columns(&mut self, call: &ExprCall, value: &Expr) {
        let columns = match value {
            Expr::NoneLiteral(_) => return,
            Expr::List(list) => &list.elts,
            Expr::Tuple(tuple) => &tuple.elts,
            _ => return self.invalid_column(value),
        };
        let reader = reader_name(call);
        let mut seen = BTreeMap::new();
        for column in columns {
            let Expr::StringLiteral(text) = column else {
                self.invalid_column(column);
                continue;
            };
            let name = text.value.to_str();
            if name.trim().is_empty() || name.starts_with('_') {
                self.invalid_column(column);
            } else if let Some(first) = seen.get(name) {
                self.checks.report(
                    "HUG-TABLE-001",
                    "error",
                    column.range(),
                    Some(*first),
                    "A column is listed twice.",
                    "List each public column once.",
                );
            } else {
                seen.insert(name, column.range());
                if let Some((origin, _)) = reader
                    .and_then(|r| self.columns.get(r))
                    .filter(|(_, fields)| !fields.contains(name))
                {
                    let correction = reader
                        .and_then(|r| self.checks.forms.get(r))
                        .map(|(_, form)| {
                            format!(
                                "Choose a public field of the row declared by {}.",
                                form.origin
                            )
                        })
                        .unwrap_or_else(|| {
                            "Choose a public field of the reader's declared row type.".to_owned()
                        });
                    self.checks.report(
                        "HUG-TABLE-001",
                        "error",
                        column.range(),
                        Some(*origin),
                        "This column is absent from the reader's declared row.",
                        correction,
                    );
                }
            }
        }
    }

    fn invalid_column(&mut self, value: &Expr) {
        let correction =
            "Use a list or tuple of nonblank public column names without a leading underscore.";
        if literal(value) {
            self.checks.report(
                "HUG-TABLE-001",
                "error",
                value.range(),
                None,
                "Invalid table columns.",
                correction,
            );
        } else {
            self.unresolved(value, "columns", correction);
        }
    }

    fn limit(&mut self, value: &Expr, option: &str) {
        let page = option == "page_size";
        let (code, correction) = if page {
            (
                "HUG-TABLE-002",
                "Set page_size to an integer from 1 to 100.",
            )
        } else {
            (
                "HUG-TABLE-003",
                "Set refresh_every to an integer from 1 to 4_294_967_295 seconds or None.",
            )
        };
        let (operand, negative) = match value {
            Expr::NoneLiteral(_) if !page => return,
            Expr::UnaryOp(op)
                if matches!(op.op, UnaryOp::UAdd | UnaryOp::USub)
                    && matches!(&*op.operand, Expr::NumberLiteral(_)) =>
            {
                (&*op.operand, op.op == UnaryOp::USub)
            }
            _ => (value, false),
        };
        if let Expr::NumberLiteral(number) = operand {
            if let Number::Int(int) = &number.value {
                let max = if page { 100 } else { u64::from(u32::MAX) };
                if !negative && int.as_u64().is_some_and(|v| (1..=max).contains(&v)) {
                    return;
                }
            }
        } else if !literal(operand) {
            return self.unresolved(value, option, correction);
        }
        self.checks.report(
            code,
            "error",
            value.range(),
            None,
            format!("Invalid {option} for a table."),
            correction,
        );
    }
}

#[cfg(test)]
mod tests {
    use crate::check_text;
    use std::path::Path;

    #[test]
    fn table_bounds_include_the_maximum_but_reject_overflow() {
        let check =
            |options: &str| check_text(Path::new("app.py"), &format!("hug.table(rows, {options})"));
        assert!(check("page_size=1, refresh_every=1").is_empty());
        assert!(check("page_size=+100, refresh_every=+0xffff_ffff").is_empty());
        assert!(check("refresh_every=None").is_empty());
        for (options, code, maximum) in [
            ("page_size=101", "HUG-TABLE-002", "100"),
            ("refresh_every=4294967296", "HUG-TABLE-003", "4_294_967_295"),
            (
                "refresh_every=18446744073709551616",
                "HUG-TABLE-003",
                "4_294_967_295",
            ),
        ] {
            let findings = check(options);
            assert_eq!(findings.len(), 1, "{options}");
            assert_eq!(findings[0].code, code);
            assert!(findings[0].correction.contains(maximum));
        }
    }
}
