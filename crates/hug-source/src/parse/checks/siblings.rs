//! Additional evidence for saved forms. No Python module search or recursive imports.
use super::{exports, form_target, member, source, Checks};
use ruff_python_ast::{
    visitor::source_order::{self, SourceOrderVisitor},
    Alias, Expr, ExprContext, Identifier, Stmt,
};
use ruff_text_size::{Ranged, TextRange};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

pub(super) type Fields<'a> = BTreeMap<&'a str, (TextRange, Vec<String>)>;

// Overcount on purpose. If another scope could supply the name, leave
// the field unresolved instead of promising the wrong signature.
#[derive(Default)]
struct Names<'a> {
    bindings: BTreeMap<&'a str, usize>,
    targets: BTreeSet<&'a str>,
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
            Expr::Call(call) if member(call) == Some("form") => {
                if let Some(name) = form_target(call) {
                    if call.arguments.find_keyword("clear_on_success").is_some()
                        || call.arguments.find_keyword("focus_on_success").is_some()
                    {
                        self.targets.insert(name);
                    }
                }
            }
            _ => {}
        }
        source_order::walk_expr(self, expr);
    }
}

impl Names<'_> {
    fn unique(&self, name: &str) -> bool {
        !self.bindings.contains_key("*") && self.bindings.get(name) == Some(&1)
    }
}

pub(super) fn resolve<'a>(checks: &mut Checks<'a>, body: &'a [Stmt], saved: bool) -> Fields<'a> {
    let mut result = Fields::new();
    let mut names = Names::default();
    names.visit_body(body);
    // A module-local function can itself be hidden by an import or a local
    // parameter. Apply the same rule to unsaved buffers before any file I/O.
    checks.functions.retain(|name, _| names.unique(name));
    let app = checks.path;
    if !saved || names.targets.is_empty() || app.is_symlink() {
        return result;
    }
    let Some(root) = app.parent() else {
        return result;
    };
    // An absolute import inside a package starts above its parent directory.
    if !missing(&root.join("__init__.py")) {
        return result;
    }
    let mut wanted = BTreeMap::<_, Vec<_>>::new();
    for stmt in body {
        let Stmt::ImportFrom(import) = stmt else {
            continue;
        };
        let Some(module) = &import.module else {
            continue;
        };
        if import.level != 0
            || module.contains(['.', '/', '\\', ':'])
            || app.file_stem().is_some_and(|s| s == module.as_str())
        {
            continue;
        }
        for alias in &import.names {
            let name = alias.asname.as_ref().unwrap_or(&alias.name).as_str();
            if names.targets.contains(name) && names.unique(name) && !name.starts_with('_') {
                wanted
                    .entry(module.as_str())
                    .or_default()
                    .push((alias, name));
            }
        }
    }

    // Parse each relevant sibling at most once within a fixed aggregate budget.
    let mut remaining = 16 * 1024 * 1024;
    for (module, aliases) in wanted.into_iter().take(64) {
        let path = root.join(module).with_extension("py");
        let Ok(info) = path.symlink_metadata() else {
            continue;
        };
        if !info.is_file() || info.len() > remaining || !missing(&root.join(module)) {
            continue;
        }
        remaining -= info.len();
        let Ok(text) = source::read(&path) else {
            continue;
        };
        let Ok((parsed, _)) = super::super::parse_source(&path, &text) else {
            continue;
        };
        let sibling = &parsed.syntax().body;
        let Ok(exports) = exports::read(sibling) else {
            continue;
        };
        let mut bound = Names::default();
        bound.visit_body(sibling);
        let functions: BTreeMap<_, _> = sibling
            .iter()
            .filter_map(|stmt| match stmt {
                Stmt::FunctionDef(f)
                    if f.decorator_list.is_empty()
                        && f.parameters.vararg.is_none()
                        && f.parameters.kwarg.is_none() =>
                {
                    Some((f.name.as_str(), f))
                }
                _ => None,
            })
            .collect();
        for (alias, name) in aliases {
            let original = alias.name.as_str();
            if exports.includes(original)
                && exports.remains_function(original)
                && bound.unique(original)
            {
                if let Some(f) = functions.get(original) {
                    result.insert(name, (alias.range(), super::public_fields(f)));
                }
            }
        }
    }
    result
}

fn missing(path: &Path) -> bool {
    path.symlink_metadata()
        .is_err_and(|e| e.kind() == std::io::ErrorKind::NotFound)
}
