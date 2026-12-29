//! Local and adjacent reader and form evidence. No Python module search.
use super::{exports, source, tables, Checks};
use crate::parse::{aliases, bindings::Names, layouts::BindingChanges, signature_with_aliases};
use ruff_python_ast::{Stmt, StmtFunctionDef};
use ruff_text_size::{Ranged, TextRange};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
    rc::Rc,
    sync::Arc,
};

pub(super) type Fields<'a> = BTreeMap<&'a str, (TextRange, Rc<Form>)>;

#[derive(Clone, Copy)]
pub(in crate::parse) enum Inputs<'a> {
    Disk,
    Isolated,
    Buffers(&'a BTreeMap<&'a str, &'a str>),
}

// One parameter index per declaration, shared across aliases and placements.
// Bound the correction text independently of the number of stale reset names.
pub(super) struct Form {
    pub(super) location: Option<(Option<Arc<str>>, usize)>,
    pub(super) fields: BTreeMap<String, usize>,
    pub(super) origin: String,
    pub(super) examples: Option<String>,
}

impl Form {
    fn new(
        f: &StmtFunctionDef,
        sibling: Option<(&Arc<str>, usize)>,
        hover: &[super::hover::FieldHover],
        composed: Option<&[crate::StaticField]>,
    ) -> Self {
        let params = &f.parameters;
        let mut fields = BTreeMap::new();
        let mut examples = String::new();
        let start = hover.partition_point(|h| h.span.start < params.start().to_usize());
        let end = hover.partition_point(|h| h.span.start < params.end().to_usize());
        let names: Vec<_> = if let Some(inputs) = composed {
            inputs.iter().map(|f| f.name.as_str()).collect()
        } else if start < end && params.vararg.is_none() && params.kwarg.is_none() {
            hover[start..end].iter().map(|h| h.name.as_str()).collect()
        } else {
            params
                .iter_non_variadic_params()
                .map(|p| p.name().as_str())
                .filter(|n| !n.starts_with('_'))
                .collect()
        };
        for name in names {
            if examples.len() + name.len() <= 192 && !examples.ends_with('…') {
                if !examples.is_empty() {
                    examples.push_str(", ");
                }
                examples.push_str(name);
            } else if !examples.ends_with('…') {
                examples.push('…');
            }
            fields.insert(name.to_owned(), fields.len());
        }
        let location = (start < end
            && end - start == fields.len()
            && f.decorator_list.is_empty()
            && params.vararg.is_none()
            && params.kwarg.is_none()
            && hover[start..end]
                .iter()
                .enumerate()
                .all(|(i, h)| fields.get(&h.name) == Some(&i)))
        .then(|| (sibling.map(|(file, _)| file.clone()), start));
        let name = f.name.as_str();
        let origin = match sibling {
            Some((file, line)) if name.len() + file.len() <= 192 => {
                format!("{name} in {file}:{line}")
            }
            None if name.len() <= 192 => name.to_owned(),
            _ => "the target function".to_owned(),
        };
        Self {
            location,
            fields,
            origin,
            examples: Some(examples),
        }
    }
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

pub(super) fn resolve<'a>(
    checks: &mut Checks<'a>,
    body: &'a [Stmt],
    inputs: Inputs<'_>,
    columns: &mut tables::Columns<'a>,
) -> Fields<'a> {
    let mut result = Fields::new();
    let names = Names::collect(body);
    // A module-local function can itself be hidden by an import or a local
    // parameter. Apply the same rule to unsaved buffers before any file I/O.
    checks.functions.retain(|name, _| names.unique(name));
    if names.dynamic
        || names.targets.is_empty()
        || !BindingChanges::stable(body, names.targets.iter().copied())
    {
        return result;
    }
    let filters = checks.source.contains("filters");
    let rows = checks.source.contains("columns") && tables::uses_hug(body, &names);
    // A computed __all__ does not change a direct call in this file. Its
    // literal arguments can still be checked without advertising a signature.
    let public = exports::read(body);
    let hints = public
        .as_ref()
        .ok()
        .filter(|_| filters)
        .map(|exports| aliases::collect(body, exports, &mut None));
    let local;
    let hover = match (&checks.editor, &public) {
        (Some(editor), _) => editor.fields.as_slice(),
        (None, Ok(exports)) if body.iter().any(|s| matches!(s, Stmt::ClassDef(_))) => {
            local = super::hover::collect(body, exports, |_, _, _| {});
            &local
        }
        _ => &[],
    };
    for &name in &names.targets {
        let Some(f) = checks.functions.get(name) else {
            continue;
        };
        match &public {
            Ok(exports) if exports.includes(name) && exports.remains_function(name) => {
                result.insert(
                    name,
                    (
                        f.name.range(),
                        Rc::new(Form::new(
                            f,
                            None,
                            hover,
                            checks.compositions.get(name).map(Vec::as_slice),
                        )),
                    ),
                );
            }
            Err(issue) if issue.unresolved && !name.starts_with('_') => {
                let mut form = Form::new(f, None, &[], None);
                form.examples = None;
                result.insert(name, (f.name.range(), Rc::new(form)));
            }
            _ => continue,
        }
        if let Some(hints) = &hints {
            if f.decorator_list.is_empty()
                && f.parameters.vararg.is_none()
                && f.parameters.kwarg.is_none()
            {
                checks.readers.insert(name, Rc::new(reader(f, hints)));
            }
        }
    }
    let app = checks.path;
    let Some(root) = app.parent() else {
        return result;
    };
    // Absolute imports inside a package start above its parent directory.
    if match inputs {
        Inputs::Isolated => true,
        Inputs::Disk => app.is_symlink() || !missing(&root.join("__init__.py")),
        Inputs::Buffers(files) => files.contains_key("__init__.py"),
    } {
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
            if names.targets.contains(name)
                && names.unique(name)
                && !name.starts_with('_')
                && !alias.name.starts_with('_')
            {
                wanted
                    .entry(module.as_str())
                    .or_default()
                    .push((alias, name));
            }
        }
    }

    if let Some(editor) = &mut checks.editor {
        editor
            .dependencies
            .extend(wanted.keys().map(|name| format!("{name}.py")));
    }

    // Parse each relevant sibling at most once within a fixed aggregate budget.
    let mut remaining = 16 * 1024 * 1024;
    for (module, aliases) in wanted.into_iter().take(64) {
        let filename: Arc<str> = format!("{module}.py").into();
        let path = root.join(module).with_extension("py");
        let Some(text) = inputs.read(&path, &filename, &mut remaining) else {
            continue;
        };
        let Ok((parsed, _)) = super::super::parse_source(&path, &text) else {
            continue;
        };
        let sibling = &parsed.syntax().body;
        let Ok(exports) = exports::read(sibling) else {
            continue;
        };
        let bound = Names::collect(sibling);
        if bound.dynamic
            || !BindingChanges::stable(
                sibling,
                aliases.iter().map(|(alias, _)| alias.name.as_str()),
            )
        {
            continue;
        }
        let hover = if matches!(inputs, Inputs::Buffers(_))
            || sibling.iter().any(|s| matches!(s, Stmt::ClassDef(_)))
        {
            super::hover::collect(sibling, &exports, |_, _, _| {})
        } else {
            vec![]
        };
        let hints = (filters || rows).then(|| aliases::collect(sibling, &exports, &mut None));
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
        let mut resolved = BTreeMap::new();
        for (alias, name) in aliases {
            let original = alias.name.as_str();
            if !exports.includes(original)
                || !exports.remains_function(original)
                || !bound.unique(original)
            {
                continue;
            }
            let Some(&(f, line)) = functions.get(original) else {
                continue;
            };
            let (form, filter, row) = resolved.entry(original).or_insert_with(|| {
                (
                    Rc::new(Form::new(f, Some((&filename, line)), &hover, None)),
                    hints
                        .as_ref()
                        .filter(|_| filters)
                        .map(|hints| Rc::new(reader(f, hints))),
                    hints
                        .as_ref()
                        .filter(|_| rows)
                        .and_then(|hints| tables::row(hints, f.start())),
                )
            });
            if let Some(fields) = row {
                // The editor range is local to the page. The correction
                // points to the definition in the adjacent source.
                columns.insert(name, (alias.range(), fields.clone()));
            }
            if let Some(filter) = filter {
                checks.readers.insert(name, filter.clone());
            }
            result.insert(name, (alias.range(), form.clone()));
        }
    }
    result
}

fn missing(path: &Path) -> bool {
    path.symlink_metadata()
        .is_err_and(|e| e.kind() == std::io::ErrorKind::NotFound)
}

impl<'a> Inputs<'a> {
    pub(in crate::parse) fn read(
        self,
        path: &Path,
        filename: &str,
        remaining: &mut u64,
    ) -> Option<std::borrow::Cow<'a, str>> {
        let root = path.parent()?;
        let module = path.file_stem()?;
        Some(match self {
            Inputs::Isolated => return None,
            Inputs::Disk => {
                let Ok(info) = path.symlink_metadata() else {
                    return None;
                };
                if !info.is_file() || info.len() > *remaining || !missing(&root.join(module)) {
                    return None;
                }
                *remaining -= info.len();
                let Ok(text) = source::read(path) else {
                    return None;
                };
                std::borrow::Cow::Owned(text)
            }
            Inputs::Buffers(files) => {
                let text = files.get(filename)?;
                if text.len() as u64 > *remaining {
                    return None;
                }
                *remaining -= text.len() as u64;
                super::normalize(text)
            }
        })
    }
}
