//! Mirror flatten's component identities only where a page places literal controls.
use super::{member, Checks};
use crate::parse::bindings::Names;
use ruff_python_ast::{helpers::any_over_expr, Expr, ExprCall, Stmt};
use ruff_text_size::{Ranged, TextRange, TextSize};
use std::collections::{BTreeMap, BTreeSet};

pub(super) fn check<'a>(checks: &mut Checks<'a>, body: &'a [Stmt]) -> BTreeSet<TextSize> {
    let mut events = BTreeSet::new();
    let mut names = None;
    for stmt in body {
        let Stmt::FunctionDef(page) = stmt else {
            continue;
        };
        if !page.decorator_list.iter().any(|d| {
            matches!(&d.expression, Expr::Call(c)
            if member(c) == Some("page") && c.arguments.find_keyword("template")
                .is_none_or(|kw| matches!(kw.value, Expr::NoneLiteral(_))))
        }) {
            continue;
        }
        let Some((Stmt::Return(ret), prefix)) = page.body.split_last() else {
            continue;
        };
        let Some(root) = ret.value.as_deref() else {
            continue;
        };
        if any_over_expr(root, |e| matches!(e, Expr::Named(_))) {
            continue;
        }
        let mut layout = Layout {
            checks,
            names: names.get_or_insert_with(|| Names::collect(body)),
            locals: BTreeMap::new(),
            placed: BTreeMap::new(),
        };
        // Unconditional named controls, as used by generated pages. Do not
        // expand aliases, loops or expressions that may choose another tree.
        for stmt in prefix {
            if let Some((name, call)) = local(stmt) {
                layout.locals.insert(name, call);
            } else {
                layout.locals.clear();
            }
        }
        layout.place(root, &mut Scope::default());
        layout.assigned_events(&mut events);
    }
    events
}

fn local(stmt: &Stmt) -> Option<(&str, &ExprCall)> {
    let Stmt::Assign(a) = stmt else { return None };
    let ([Expr::Name(n)], Expr::Call(c)) = (a.targets.as_slice(), a.value.as_ref()) else {
        return None;
    };
    (matches!(member(c), Some("form" | "table"))
        && !any_over_expr(&a.value, |e| matches!(e, Expr::Named(_))))
    .then_some((n.id.as_str(), c))
}

struct Layout<'c, 'a> {
    checks: &'c mut Checks<'a>,
    names: &'c Names<'a>,
    locals: BTreeMap<&'a str, &'a ExprCall>,
    placed: BTreeMap<&'a str, (&'a ExprCall, TextRange)>,
}

// Unkeyed groups are transparent. An explicit group key claims its own
// slot in this namespace, then starts a fresh one for its children.
#[derive(Default)]
struct Scope<'a> {
    keys: BTreeMap<&'a str, TextRange>,
    handlers: BTreeMap<&'a str, (bool, TextRange)>,
}

impl<'a> Layout<'_, 'a> {
    // Resolve an assignment only after walking the return tree. The form
    // placed there must be the same instance that preceded the table.
    fn assigned_events(&self, events: &mut BTreeSet<TextSize>) {
        for (table, _) in self.placed.values() {
            if member(table) != Some("table") {
                continue;
            }
            for option in ["refresh_on", "invalidate_on"] {
                let Some(event) = table.arguments.find_keyword(option) else {
                    continue;
                };
                let sources = match &event.value {
                    Expr::Tuple(group) => group.elts.as_slice(),
                    one => std::slice::from_ref(one),
                };
                for source in sources {
                    let Some(owner) = super::tables::event_name(source) else {
                        continue;
                    };
                    if self.placed.get(owner).is_some_and(|(c, _)| {
                        member(c) == Some("form") && c.start() < table.start()
                    }) {
                        events.insert(source.start());
                    }
                }
            }
        }
    }

    fn resolve(&mut self, node: &'a Expr) -> Option<&'a ExprCall> {
        match node {
            Expr::Call(c) => Some(c),
            Expr::Name(n) => {
                let &c = self.locals.get(n.id.as_str())?;
                if let Some((_, first)) = self.placed.insert(n.id.as_str(), (c, node.range())) {
                    if member(c) == Some("form") {
                        self.locals.remove(n.id.as_str());
                        self.placed.remove(n.id.as_str());
                        self.checks.report(
                            "HUG-KEY-003",
                            "error",
                            node.range(),
                            Some(first),
                            "The same form instance is placed twice.",
                            "Create a separate hug.form for each placement.",
                        );
                        return None;
                    }
                }
                Some(c)
            }
            _ => None,
        }
    }

    fn key(&mut self, node: &Expr, call: &'a ExprCall) -> Result<Option<(&'a str, TextRange)>, ()> {
        match call.arguments.find_keyword("key").map(|kw| &kw.value) {
            None if call.arguments.keywords.iter().any(|kw| kw.arg.is_none()) => Err(()),
            None | Some(Expr::NoneLiteral(_)) => Ok(None),
            Some(Expr::StringLiteral(s)) if crate::valid_component_key(s.value.to_str()) => {
                Ok(Some((s.value.to_str(), s.range())))
            }
            Some(expr) => {
                // One finding for an invalid declaration even if a named
                // table is placed in several groups.
                if let Expr::Name(n) = node {
                    self.locals.remove(n.id.as_str());
                }
                if super::tables::literal(expr) {
                    self.checks.report(
                        "HUG-KEY-001",
                        "error",
                        expr.range(),
                        None,
                        "Invalid component key.",
                        "Use letters, numbers, underscores or hyphens in a nonempty key.",
                    );
                } else {
                    self.checks.report(
                        "HUG-KEY-004",
                        "unresolved",
                        expr.range(),
                        None,
                        "Cannot verify the computed component key.",
                        "Use a literal key or check the generated page at runtime.",
                    );
                }
                Err(())
            }
        }
    }

    fn place(&mut self, node: &'a Expr, scope: &mut Scope<'a>) {
        let Some(call) = self.resolve(node) else {
            return;
        };
        let Some(kind @ ("form" | "table" | "row" | "column")) = member(call) else {
            return;
        };
        let Ok(key) = self.key(node, call) else {
            return;
        };
        let placement = matches!(node, Expr::Name(_)).then(|| node.range());
        let explicit = key.is_some();
        let mut claimed = key;
        if matches!(kind, "form" | "table") {
            let parameter = if kind == "form" { "function" } else { "reader" };
            if let Some(Expr::Name(n)) = call.arguments.find_argument_value(parameter, 0) {
                let name = n.id.as_str();
                let at = placement.unwrap_or(n.range());
                if let Some(&(first_explicit, first)) = scope.handlers.get(name) {
                    if !(explicit && first_explicit) {
                        self.checks.report(
                            "HUG-KEY-003",
                            "error",
                            at,
                            Some(first),
                            "A repeated handler has an unkeyed placement.",
                            "Give every placement of this handler a distinct key.",
                        );
                        return;
                    }
                } else {
                    scope.handlers.insert(name, (explicit, at));
                }
                // Imported aliases and decorators can change __name__.
                if !explicit
                    && !self.names.dynamic
                    && self.names.unique(name)
                    && self
                        .checks
                        .functions
                        .get(name)
                        .is_some_and(|f| f.decorator_list.is_empty())
                {
                    claimed = Some((name, at));
                }
            }
        }
        if let Some((name, span)) = claimed {
            let at = placement.unwrap_or(span);
            if let Some(first) = scope.keys.get(name) {
                self.checks.report(
                    "HUG-KEY-002",
                    "error",
                    at,
                    Some(*first),
                    "Two components claim the same key.",
                    "Choose distinct keys or place the controls in separately keyed groups.",
                );
                return;
            }
            scope.keys.insert(name, at);
        }
        if matches!(kind, "row" | "column") {
            let mut nested = Scope::default();
            let children = if explicit { &mut nested } else { scope };
            for child in &call.arguments.args {
                self.place(child, children);
            }
        }
    }
}
