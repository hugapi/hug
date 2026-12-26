//! Collect references now. Resolve them on demand so imports never become
//! recursive package scans.
use super::{files, Callable};
use crate::symbols_from_text;
use ruff_python_ast::{Expr, Stmt};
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

pub(super) fn read(path: &Path, module: &str, package: bool, stub: bool) -> Result<Names, String> {
    let error = "Some declarations could not be resolved statically.";
    let mut text = crate::source::read(path).map_err(|_| error)?;
    let parsed = ruff_python_parser::parse_module(&text).map_err(|_| error)?;
    let body = &parsed.syntax().body;
    if body.len() > 8192 {
        return Err("Module exceeds the top-level declaration limit.".into());
    }

    // A module such as calendar can export generated enum members alongside
    // ordinary functions. Keep literal membership, but do not require that
    // every *other* exported name have a corresponding source declaration.
    let mut exports = None;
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
                        return Err(error.into());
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
    names.retain(|name, _| {
        files::public(name)
            && exports
                .as_ref()
                .is_none_or(|set| set.contains(name.as_str()))
    });
    Ok(names)
}

fn elide(text: &mut String, stmt: &Stmt) {
    let range = stmt.start().to_usize()..stmt.end().to_usize();
    let lines = text[range.clone()].bytes().filter(|b| *b == b'\n').count();
    text.replace_range(range, &format!("pass{}", "\n".repeat(lines)));
}
