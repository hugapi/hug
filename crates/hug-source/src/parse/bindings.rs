//! Conservative single-binding evidence for source-only checks and type hints.
use super::checks::member;
use ruff_python_ast::{
    visitor::source_order::{self, SourceOrderVisitor},
    Alias, Expr, ExprContext, Identifier, Stmt,
};
use std::collections::{BTreeMap, BTreeSet};

// Overcount on purpose. If another scope could supply the name, leave
// the field unresolved instead of promising the wrong signature.
#[derive(Default)]
pub(super) struct Names<'a> {
    pub(super) dynamic: bool,
    bindings: BTreeMap<&'a str, usize>,
    pub(super) targets: BTreeSet<&'a str>,
}

impl<'a> SourceOrderVisitor<'a> for Names<'a> {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        // `from send import send` binds only the second identifier.
        if let Stmt::ImportFrom(import) = stmt {
            for alias in &import.names {
                self.visit_alias(alias);
            }
        } else {
            source_order::walk_stmt(self, stmt);
        }
    }

    // A keyword label never binds its spelling in the caller's scope.
    // In particular hug.require(..., field=...) can coexist with
    // "from dataclasses import field". Its value can still bind a name.
    fn visit_keyword(&mut self, keyword: &'a ruff_python_ast::Keyword) {
        self.visit_expr(&keyword.value);
    }

    fn visit_identifier(&mut self, id: &'a Identifier) {
        *self.bindings.entry(id.as_str()).or_default() += 1;
    }

    fn visit_alias(&mut self, alias: &'a Alias) {
        let name = alias.asname.as_ref().unwrap_or(&alias.name);
        let first = name.split('.').next().unwrap_or_default();
        *self.bindings.entry(first).or_default() += 1;
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        match expr {
            Expr::Name(n) if n.ctx != ExprContext::Load => {
                *self.bindings.entry(n.id.as_str()).or_default() += 1;
            }
            Expr::Call(c) if matches!(&*c.func, Expr::Name(n) if matches!(n.id.as_str(), "exec" | "globals" | "setattr" | "delattr")) => {
                self.dynamic = true
            }
            Expr::Attribute(a) if a.ctx != ExprContext::Load => {
                if let Expr::Name(n) = a.value.as_ref() {
                    *self.bindings.entry(n.id.as_str()).or_default() += 1;
                }
            }
            // A read of typing.Literal does not bind the name Literal.
            Expr::Attribute(a) => return self.visit_expr(&a.value),
            Expr::Call(call) if member(call) == Some("form") => {
                if let Some(Expr::Name(name)) = call.arguments.find_argument_value("function", 0) {
                    if call.arguments.find_keyword("clear_on_success").is_some()
                        || call.arguments.find_keyword("focus_on_success").is_some()
                    {
                        self.targets.insert(name.id.as_str());
                    }
                }
            }
            Expr::Call(call)
                if member(call) == Some("table")
                    && (call.arguments.find_keyword("filters").is_some()
                        || call.arguments.find_keyword("columns").is_some()) =>
            {
                if let Some(Expr::Name(reader)) = call.arguments.find_argument_value("reader", 0) {
                    self.targets.insert(reader.id.as_str());
                }
            }
            _ => {}
        }
        source_order::walk_expr(self, expr);
    }
}

impl<'a> Names<'a> {
    pub(super) fn collect(body: &'a [Stmt]) -> Self {
        let mut names = Self::default();
        names.visit_body(body);
        names
    }

    // A command is selected by its module binding. Function locals,
    // including a variable with the same name, cannot shadow that binding.
    pub(super) fn module_bindings(body: &'a [Stmt]) -> Self {
        let mut names = Self::default();
        for stmt in body {
            if let Stmt::FunctionDef(function) = stmt {
                names.visit_identifier(&function.name);
                for decorator in &function.decorator_list {
                    names.visit_expr(&decorator.expression);
                }
            } else {
                names.visit_stmt(stmt);
            }
        }
        names
    }

    pub(super) fn unbound(&self, name: &str) -> bool {
        !self.dynamic && !self.bindings.contains_key("*") && !self.bindings.contains_key(name)
    }

    pub(super) fn unique(&self, name: &str) -> bool {
        self.bound_exactly(name, 1)
    }

    pub(super) fn bound_exactly(&self, name: &str, count: usize) -> bool {
        !self.bindings.contains_key("*") && self.bindings.get(name) == Some(&count)
    }
}
