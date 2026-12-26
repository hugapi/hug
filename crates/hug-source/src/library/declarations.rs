//! Collect references now. Resolve them on demand so imports never become
//! recursive package scans.
use super::{files, Callable};
use crate::symbols_from_text;
use ruff_python_ast::{
    visitor::source_order::{self, SourceOrderVisitor},
    Alias, Expr, Identifier, Stmt,
};
use ruff_text_size::Ranged;
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;
use std::rc::Rc;

#[derive(Clone)]
pub(super) enum Binding {
    Function(Rc<Callable>),
    Import(String, String),
}

pub(super) type Names = BTreeMap<String, Binding>;

fn imported_module(
    module: &str,
    package: bool,
    import: &ruff_python_ast::StmtImportFrom,
) -> Option<String> {
    let name = import.module.as_ref()?.as_str();
    if import.level == 0 {
        return Some(name.to_owned());
    }
    let mut parts: Vec<_> = module.split('.').collect();
    let up = import.level as usize - usize::from(package);
    if parts.len() <= up {
        return None;
    }
    parts.truncate(parts.len() - up);
    Some(format!("{}.{name}", parts.join(".")))
}

pub(super) fn read(
    path: &Path,
    module: &str,
    package: bool,
    stub: bool,
    mut text: String,
) -> Result<Names, String> {
    let error = "Some declarations could not be resolved statically.";
    let parsed = ruff_python_parser::parse_module(&text).map_err(|_| error)?;
    let body = &parsed.syntax().body;
    if body.len() > 8192 {
        return Err("Module exceeds the top-level declaration limit.".into());
    }

    // A module such as calendar can export generated enum members alongside
    // ordinary functions. Keep literal membership, but do not require that
    // every *other* exported name have a corresponding source declaration.
    let mut exports = None;
    let mut export_offset = None;
    let mut variants = BTreeMap::<String, Vec<String>>::new();
    // Work backwards so eliding an overload or literal __all__ declaration
    // cannot change the byte offsets still to be examined.
    for stmt in body.iter().rev() {
        let value = match stmt {
            Stmt::Assign(a) if matches!(a.targets.as_slice(), [Expr::Name(n)] if n.id == "__all__") => {
                a.value.as_ref()
            }
            Stmt::AnnAssign(a) if matches!(a.target.as_ref(), Expr::Name(n) if n.id == "__all__") => {
                a.value.as_deref().ok_or(error)?
            }
            Stmt::FunctionDef(f)
                if f.decorator_list.iter().any(|d| match &d.expression {
                    Expr::Name(n) => n.id == "overload",
                    Expr::Attribute(a) => a.attr.as_str() == "overload",
                    _ => false,
                }) =>
            {
                let range = stmt.start().to_usize()..stmt.end().to_usize();
                if let Some(s) = symbols_from_text(path, &text[range.clone()])
                    .map_err(|_| error)?
                    .pop()
                {
                    variants.entry(s.name).or_default().push(s.signature);
                }
                elide(&mut text, stmt);
                continue;
            }
            _ => continue,
        };
        let items = match value {
            Expr::Tuple(t) => &t.elts,
            Expr::List(l) => &l.elts,
            _ => return Err(error.into()),
        };
        let mut names = BTreeSet::new();
        for item in items {
            let Expr::StringLiteral(s) = item else {
                return Err(error.into());
            };
            if !names.insert(s.value.to_str()) {
                return Err(error.into());
            }
        }
        export_offset = Some(stmt.start());
        if exports.replace(names).is_some() {
            return Err(error.into());
        }
        elide(&mut text, stmt);
    }
    let mut symbols = symbols_from_text(path, &text)
        .map_err(|_| error)?
        .into_iter()
        .map(|s| (s.name.clone(), s))
        .collect::<BTreeMap<_, _>>();
    let mut wildcard = None;
    let mut names = Names::new();
    for stmt in body {
        match stmt {
            Stmt::FunctionDef(f) => {
                if f.parameters.iter().count() > 256 || !files::public(&f.name) {
                    continue;
                }
                let name = f.name.to_string();
                let mut overloads = variants.remove(&name).unwrap_or_default();
                overloads.reverse();
                let evidence = if stub { "stub" } else { "source" };
                let mut symbol = symbols.remove(&name);
                if let Some(s) = &mut symbol {
                    s.evidence = evidence;
                    for field in &mut s.fields {
                        field.raw_text_eligible = false;
                    }
                } else if overloads.is_empty() {
                    continue;
                }
                names.insert(
                    name.clone(),
                    Binding::Function(Rc::new(Callable {
                        origin: format!("{module}.{name}"),
                        name,
                        evidence,
                        signature: symbol.as_ref().map(|s| s.signature.clone()),
                        doc: symbol
                            .as_ref()
                            .map(|s| s.doc.chars().take(512).collect())
                            .unwrap_or_default(),
                        suggestions: if stub {
                            vec![]
                        } else {
                            symbol
                                .as_ref()
                                .map(|s| super::inference::collect(f, s))
                                .unwrap_or_default()
                        },
                        symbol: symbol.map(Into::into),
                        overloads,
                        stub_signature: None,
                        stub: None,
                    })),
                );
            }
            Stmt::ImportFrom(import) => {
                let target = imported_module(module, package, import);
                for alias in &import.names {
                    let local = alias.asname.as_ref().unwrap_or(&alias.name).as_str();
                    if local == "*" {
                        // A star import can replace earlier bindings, even
                        // __all__. Only a later literal list can bound it.
                        if wildcard.is_some()
                            || export_offset.is_none_or(|line| line <= stmt.start())
                        {
                            return Err("Cannot resolve wildcard imports without a later literal __all__ and a single source.".into());
                        }
                        names.clear();
                        wildcard = Some(target.clone().ok_or(error)?);
                        continue;
                    }
                    names.remove(local);
                    if let Some(target) = &target {
                        if (package || alias.asname.is_some() || exports.is_some())
                            && files::public(&alias.name)
                            && files::public(local)
                            && files::validate(target).is_ok()
                        {
                            names.insert(
                                local.to_owned(),
                                Binding::Import(target.clone(), alias.name.to_string()),
                            );
                        }
                    }
                }
            }
            Stmt::Assign(a) => {
                for target in &a.targets {
                    if let Expr::Name(n) = target {
                        let original = a
                            .value
                            .as_name_expr()
                            .and_then(|value| names.get(value.id.as_str()))
                            .cloned();
                        names.remove(n.id.as_str());
                        if let Some(original) = original {
                            names.insert(n.id.to_string(), original);
                        }
                    }
                }
            }
            Stmt::AnnAssign(a) if a.value.is_some() => {
                if let Expr::Name(n) = a.target.as_ref() {
                    names.remove(n.id.as_str());
                }
            }
            Stmt::Delete(d) => {
                for target in &d.targets {
                    if let Expr::Name(n) = target {
                        names.remove(n.id.as_str());
                    }
                }
            }
            Stmt::ClassDef(c) => {
                names.remove(c.name.as_str());
            }
            Stmt::Import(i) => {
                for alias in &i.names {
                    let name = alias.asname.as_ref().map_or_else(
                        || alias.name.split('.').next().unwrap_or_default(),
                        |name| name.as_str(),
                    );
                    names.remove(name);
                }
            }
            _ => {}
        }
    }
    if let (Some(target), Some(public)) = (wildcard, &exports) {
        let mut mentioned = Mentioned::default();
        mentioned.visit_body(body);
        if mentioned.stars != 1 {
            return Err("Multiple wildcard imports can replace the selected function.".into());
        }
        if files::validate(&target).is_ok() {
            for name in public.difference(&mentioned.names) {
                if files::public(name) {
                    names.insert(
                        name.to_string(),
                        Binding::Import(target.clone(), name.to_string()),
                    );
                }
            }
        }
    }
    names.retain(|name, _| {
        files::public(name)
            && exports
                .as_ref()
                .is_none_or(|set| set.contains(name.as_str()))
    });
    if let Some(public) = exports.filter(|_| names.is_empty()) {
        let classes: BTreeSet<_> = body
            .iter()
            .filter_map(|stmt| stmt.as_class_def_stmt().map(|class| class.name.as_str()))
            .collect();
        if !public.is_empty() && public.is_subset(&classes) {
            return Err("Only classes are exported. Select a module with public functions or write a wrapper.".into());
        }
    }
    Ok(names)
}

fn elide(text: &mut String, stmt: &Stmt) {
    let range = stmt.start().to_usize()..stmt.end().to_usize();
    let lines = text[range.clone()].bytes().filter(|b| *b == b'\n').count();
    text.replace_range(range, &format!("pass{}", "\n".repeat(lines)));
}

// A name in a literal export list is a candidate for a single wildcard
// re-export only when nothing else at module scope could supply its value.
#[derive(Default)]
struct Mentioned<'a> {
    names: BTreeSet<&'a str>,
    stars: usize,
}
impl<'a> SourceOrderVisitor<'a> for Mentioned<'a> {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        match stmt {
            Stmt::FunctionDef(f) => self.visit_identifier(&f.name),
            Stmt::ClassDef(c) => self.visit_identifier(&c.name),
            _ => source_order::walk_stmt(self, stmt),
        }
    }
    fn visit_alias(&mut self, alias: &'a Alias) {
        if alias.name.as_str() == "*" {
            self.stars += 1;
        } else {
            let local = alias.asname.as_ref().unwrap_or(&alias.name);
            self.names
                .insert(local.split('.').next().unwrap_or_default());
        }
    }
    fn visit_identifier(&mut self, id: &'a Identifier) {
        self.names.insert(id.as_str());
    }
    fn visit_expr(&mut self, expr: &'a Expr) {
        if let Expr::Name(n) = expr {
            self.names.insert(n.id.as_str());
        }
        source_order::walk_expr(self, expr);
    }
}
