//! Suggestions describe direct uses of parameters. They do not alter a
//! Symbol, validate input, or supply types to a worker.
use crate::{hide_default, library_docs, Symbol};
use ruff_python_ast::{
    visitor::{self, Visitor},
    CmpOp, Expr, ExprContext, Operator, Stmt, StmtFunctionDef, UnaryOp,
};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Suggestion {
    pub name: String,
    pub annotation: &'static str,
    /// Fixed vocabulary only. No source snippets, literal values or paths.
    pub style: &'static str,
    pub reason: &'static str,
    /// At least one declaration or observation suggests another type.
    pub conflict: bool,
}

type Evidence = (&'static str, &'static str, &'static str);
struct Uses<'a> {
    fields: BTreeMap<&'a str, BTreeSet<Evidence>>,
}

impl Uses<'_> {
    fn record(&mut self, target: &Expr, evidence: Evidence) {
        if let Expr::Name(n) = target {
            if let Some(items) = self.fields.get_mut(n.id.as_str()) {
                items.insert(evidence);
            }
        }
    }
    fn arithmetic(&mut self, target: &Expr, op: Operator, other: &Expr) {
        let kind = literal(other);
        let evidence = match (op, kind) {
            (Operator::Add, Some("str")) => ("str", "Concatenated with a string"),
            (_, Some("str" | "bool")) => return,
            (Operator::Mod, Some("int")) => ("int", "Remainder with an integer"),
            (Operator::FloorDiv, Some("int")) => ("int", "Floor division with an integer"),
            (Operator::Div, _) => ("float", "Used in division"),
            (Operator::Sub, Some("int")) => ("int", "Subtraction with an integer"),
            (Operator::Sub, _) => ("float", "Used in subtraction"),
            (Operator::Mult | Operator::Pow | Operator::Add | Operator::Mod, Some("float")) => {
                ("float", "Arithmetic with a floating-point number")
            }
            (Operator::Add, Some("int")) => ("int", "Addition with an integer"),
            (
                Operator::BitAnd
                | Operator::BitOr
                | Operator::LShift
                | Operator::RShift
                | Operator::BitXor,
                Some("int"),
            ) => ("int", "Bitwise operation with an integer"),
            _ => return,
        };
        self.record(target, (evidence.0, "arithmetic", evidence.1));
    }
}

fn literal(expr: &Expr) -> Option<&'static str> {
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

impl<'a> Visitor<'a> for Uses<'_> {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        match stmt {
            Stmt::FunctionDef(f) => {
                self.fields.remove(f.name.as_str());
            }
            Stmt::ClassDef(c) => {
                self.fields.remove(c.name.as_str());
            }
            // Avoid mistaking exception and pattern bindings for parameters.
            Stmt::Match(_) | Stmt::Try(_) => self.fields.clear(),
            _ => visitor::walk_stmt(self, stmt),
        }
    }

    fn visit_annotation(&mut self, _: &'a Expr) {}

    fn visit_alias(&mut self, alias: &'a ruff_python_ast::Alias) {
        let local = alias.asname.as_ref().unwrap_or(&alias.name);
        self.fields
            .remove(local.split('.').next().unwrap_or_default());
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        match expr {
            Expr::Lambda(_)
            | Expr::Generator(_)
            | Expr::SetComp(_)
            | Expr::ListComp(_)
            | Expr::DictComp(_) => return,
            Expr::Name(n) if n.ctx != ExprContext::Load => {
                self.fields.remove(n.id.as_str());
            }
            Expr::BinOp(b) => {
                self.arithmetic(&b.left, b.op, &b.right);
                self.arithmetic(&b.right, b.op, &b.left);
            }
            Expr::Compare(c) => {
                for (op, pair) in c.ops.iter().zip(c.operands.windows(2)) {
                    if matches!(op, CmpOp::In | CmpOp::NotIn) {
                        continue;
                    }
                    for (target, value) in [(&pair[0], &pair[1]), (&pair[1], &pair[0])] {
                        if let Some(ty) = literal(value) {
                            if ty == "bool" || !matches!(op, CmpOp::Is | CmpOp::IsNot) {
                                self.record(target, (ty, "comparison", "Compared with a literal"));
                            }
                        }
                    }
                }
            }
            Expr::Call(c) => {
                if let Expr::Attribute(a) = c.func.as_ref() {
                    if matches!(
                        a.attr.as_str(),
                        "casefold"
                            | "strip"
                            | "lower"
                            | "upper"
                            | "split"
                            | "startswith"
                            | "endswith"
                    ) {
                        self.record(&a.value, ("str", "call", "Used with a text method"));
                    }
                }
            }
            _ => {}
        }
        visitor::walk_expr(self, expr);
    }
}

pub(super) fn collect(function: &StmtFunctionDef, symbol: &Symbol) -> Vec<Suggestion> {
    let mut uses = Uses {
        fields: symbol
            .fields
            .iter()
            .filter(|f| {
                super::files::public(&f.name)
                    && !hide_default(&f.name)
                    && matches!(
                        f.binding,
                        "positional_only" | "positional_or_keyword" | "keyword_only"
                    )
            })
            .map(|f| (f.name.as_str(), BTreeSet::new()))
            .collect(),
    };
    uses.visit_body(&function.body);
    let docs = library_docs::suggestions(symbol);
    let mut out = Vec::new();
    for field in &symbol.fields {
        let mut found = uses.fields.remove(field.name.as_str()).unwrap_or_default();
        for detail in docs.iter().filter(|d| d.name == field.name) {
            let reason = match detail.style {
                "google" => "Google-style parameter documentation",
                "numpy" => "NumPy-style parameter documentation",
                _ => "Sphinx parameter documentation",
            };
            found.insert((detail.annotation, detail.style, reason));
        }
        for &(annotation, style, reason) in &found {
            out.push(Suggestion {
                name: field.name.clone(),
                annotation,
                style,
                reason,
                conflict: field
                    .annotation
                    .as_deref()
                    .is_some_and(|t| t.trim_end_matches(" | None") != annotation)
                    || found.iter().any(|(ty, ..)| *ty != annotation),
            });
        }
    }
    out
}
