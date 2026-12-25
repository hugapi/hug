//! Local and adjacent reader and form evidence. No Python module search.
use super::{exports, source, Checks};
use crate::parse::{aliases, bindings::Names, signature_with_aliases};
use ruff_python_ast::{visitor::source_order::SourceOrderVisitor, Stmt, StmtFunctionDef};
use ruff_text_size::{Ranged, TextRange};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

pub(super) type Fields<'a> = BTreeMap<&'a str, Imported>;

pub(super) struct Imported {
    pub(super) import: TextRange,
    pub(super) fields: Vec<String>,
    pub(super) origin: String,
}

// Retain field names only. An unverifiable default or annotation cannot
// establish eligibility, but may still resolve when the application runs.
#[derive(Default)]
pub(super) struct Reader {
    pub(super) allowed: BTreeSet<String>,
    pub(super) unknown: BTreeSet<String>,
}

fn reader(f: &StmtFunctionDef, hints: &aliases::Aliases<'_>) -> Reader {
    let mut result = Reader::default();
    for field in signature_with_aliases(f, hints).1 {
        if field.table_filter() {
            result.allowed.insert(field.name);
        } else if field.binding == "keyword_only"
            && !field.required
            && (field.annotation.is_none()
                || (field.control == Some("select")
                    && field.printable_choices()
                    && (field.default_choice.is_some()
                        || f.parameters
                            .find(&field.name)
                            .and_then(|p| p.default())
                            .is_some_and(|d| !d.is_literal_expr()))))
        {
            result.unknown.insert(field.name);
        }
    }
    result
}

pub(super) fn resolve<'a>(checks: &mut Checks<'a>, body: &'a [Stmt], saved: bool) -> Fields<'a> {
    let mut result = Fields::new();
    let mut names = Names::default();
    names.visit_body(body);
    // A module-local function can itself be hidden by an import or a local
    // parameter. Apply the same rule to unsaved buffers before any file I/O.
    checks.functions.retain(|name, _| names.unique(name));
    if checks.source.contains("filters") && !names.dynamic {
        if let Ok(public) = exports::read(body) {
            let hints = aliases::collect(body, &public, &mut None);
            for &name in &names.targets {
                if let Some(f) = checks.functions.get(name) {
                    if public.includes(name)
                        && public.remains_function(name)
                        && f.decorator_list.is_empty()
                        && f.parameters.vararg.is_none()
                        && f.parameters.kwarg.is_none()
                    {
                        checks.readers.insert(name, reader(f, &hints));
                    }
                }
            }
        }
    }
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
        let hints = aliases::collect(sibling, &exports, &mut None);
        let (mut offset, mut line) = (0, 1);
        let functions: BTreeMap<_, _> = sibling
            .iter()
            .filter_map(|stmt| match stmt {
                Stmt::FunctionDef(f)
                    if f.decorator_list.is_empty()
                        && f.parameters.vararg.is_none()
                        && f.parameters.kwarg.is_none() =>
                {
                    let start = f.name.start().to_usize();
                    line += super::super::newlines(&text[offset..start]);
                    offset = start;
                    Some((f.name.as_str(), (f, line)))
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
                if let Some((f, line)) = functions.get(original) {
                    if checks.source.contains("filters") && !names.dynamic && !bound.dynamic {
                        checks.readers.insert(name, reader(f, &hints));
                    }
                    result.insert(
                        name,
                        Imported {
                            import: alias.range(),
                            fields: super::public_fields(f),
                            origin: format!("{original} in {module}.py:{line}"),
                        },
                    );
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
