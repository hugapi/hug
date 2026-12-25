//! Resolve __all__ only when its meaning is known without executing Python.

use ruff_python_ast::{
    visitor::{self, Visitor},
    Expr, Stmt,
};
use ruff_text_size::{Ranged, TextRange};
use std::collections::BTreeSet;

#[derive(Default)]
pub(super) struct Exports<'a> {
    names: Option<BTreeSet<&'a str>>,
    classes: std::collections::BTreeMap<&'a str, ruff_text_size::TextSize>,
    functions: BTreeSet<&'a str>,
    pub(super) warnings: Vec<String>,
}

impl Exports<'_> {
    pub(super) fn public_class(&self, c: &ruff_python_ast::StmtClassDef) -> bool {
        self.includes(c.name.as_str()) && self.classes.get(c.name.as_str()) == Some(&c.start())
    }

    pub(super) fn remains_function(&self, name: &str) -> bool {
        self.functions.contains(name)
    }

    pub(super) fn includes(&self, name: &str) -> bool {
        !name.starts_with('_') && self.names.as_ref().is_none_or(|set| set.contains(name))
    }
}

const DYNAMIC: &str = "Unresolved __all__. Use one literal list or tuple of names, or an explicit application binding.";

pub(super) struct ExportError {
    pub(super) reason: String,
    pub(super) range: TextRange,
    pub(super) unresolved: bool,
}

pub(super) fn read(body: &[Stmt]) -> Result<Exports<'_>, ExportError> {
    let mut declaration_range = TextRange::default();
    let mut exports = Exports::default();
    let mut defined = BTreeSet::new();
    for stmt in body {
        let dynamic = || ExportError {
            reason: DYNAMIC.into(),
            range: stmt.range(),
            unresolved: true,
        };
        let declaration = match stmt {
            Stmt::Assign(a) if matches!(a.targets.as_slice(), [Expr::Name(n)] if n.id == "__all__") => {
                Some(a.value.as_ref())
            }
            Stmt::AnnAssign(a) if matches!(a.target.as_ref(), Expr::Name(n) if n.id == "__all__") => {
                a.value.as_deref()
            }
            _ => None,
        };
        if let Some(value) = declaration {
            declaration_range = stmt.range();
            if exports.names.is_some() {
                return Err(dynamic());
            }
            let items = match value {
                Expr::List(x) => &x.elts,
                Expr::Tuple(x) => &x.elts,
                _ => return Err(dynamic()),
            };
            let mut names = BTreeSet::new();
            for value in items {
                let Expr::StringLiteral(s) = value else {
                    return Err(dynamic());
                };
                let name = s.value.to_str();
                if !names.insert(name) {
                    return Err(ExportError {
                        reason: format!("Duplicate export {name:?} in __all__."),
                        range: value.range(),
                        unresolved: false,
                    });
                }
                if name.starts_with('_') {
                    exports
                        .warnings
                        .push(format!("Private export {name:?} excluded from discovery."));
                }
            }
            exports.names = Some(names);
            continue;
        }

        // Treat references outside the declaration conservatively. Even simple
        // aliasing could allow subsequent mutations to change visibility.
        let mut references = ExportReference(false);
        references.visit_stmt(stmt);
        if references.0 {
            return Err(dynamic());
        }
        // A later import or assignment can replace a definition. Don't
        // advertise its old signature or invoke the replacement by name.
        let mut bind_other = |name| {
            defined.insert(name);
            exports.functions.remove(name);
            exports.classes.remove(name);
        };
        match stmt {
            Stmt::FunctionDef(f) => {
                defined.insert(f.name.as_str());
                exports.functions.insert(f.name.as_str());
                exports.classes.remove(f.name.as_str());
            }
            Stmt::ClassDef(c) => {
                bind_other(c.name.as_str());
                exports.classes.insert(c.name.as_str(), c.start());
            }
            Stmt::Assign(a) => {
                for target in &a.targets {
                    if let Expr::Name(n) = target {
                        bind_other(n.id.as_str());
                    }
                }
            }
            Stmt::AnnAssign(a) => {
                if let Expr::Name(n) = a.target.as_ref() {
                    if a.value.is_some() {
                        bind_other(n.id.as_str());
                    }
                }
            }
            Stmt::ImportFrom(i) => {
                for alias in &i.names {
                    bind_other(alias.asname.as_ref().unwrap_or(&alias.name).as_str());
                }
            }
            Stmt::Import(i) => {
                for alias in &i.names {
                    bind_other(alias.asname.as_ref().map_or_else(
                        || alias.name.split('.').next().unwrap_or_default(),
                        |name| name.as_str(),
                    ));
                }
            }
            Stmt::Delete(d) => {
                for target in &d.targets {
                    if let Expr::Name(n) = target {
                        defined.remove(n.id.as_str());
                        exports.functions.remove(n.id.as_str());
                        exports.classes.remove(n.id.as_str());
                    }
                }
            }
            _ => {}
        }
        if defined.contains("__all__") {
            return Err(dynamic());
        }
    }
    if let Some(names) = &exports.names {
        if let Some(name) = names.difference(&defined).next() {
            return Err(ExportError {
                reason: format!("No declaration for {name:?} listed in __all__."),
                range: declaration_range,
                unresolved: false,
            });
        }
    }
    Ok(exports)
}

struct ExportReference(bool);
impl<'a> Visitor<'a> for ExportReference {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        if !matches!(stmt, Stmt::FunctionDef(_) | Stmt::ClassDef(_)) {
            visitor::walk_stmt(self, stmt);
        }
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        if matches!(expr, Expr::Name(n) if n.id == "__all__") {
            self.0 = true;
        } else {
            visitor::walk_expr(self, expr);
        }
    }
}
