//! Compare public signature evidence under an unchanged, previously known page.
//! Never reinterpret a stale layout as editable or propose a field rename.
use crate::{identifier, Workspace};
use hug_source::{section_catalog, symbols_from_text, LayoutNode, StaticField, Symbol};
use ruff_python_ast::Stmt;
use ruff_text_size::Ranged;
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

#[derive(Debug, Default, Serialize)]
pub struct Report {
    pub impacts: Vec<Impact>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Impact {
    pub path: String,
    pub page: Option<String>,
    pub function: Option<String>,
    pub input: Option<String>,
    #[serde(flatten)]
    pub kind: ImpactKind,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum ImpactKind {
    Added {
        required: bool,
    },
    Removed,
    BecameRequired,
    BecameOptional,
    ControlChanged {
        before: &'static str,
        after: &'static str,
    },
    TypeChanged,
    ChoicesChanged,
    StaleClear,
    StaleFocus,
    Review,
}

struct Module<'a> {
    // Only retain syntax for comparing page identity. No source fragments
    // or private values are serialized into the report.
    bodies: BTreeMap<String, &'a str>,
    origins: BTreeMap<String, String>,
    declarations: Vec<&'a str>,
    symbols: BTreeMap<String, Symbol>,
}

fn module<'a>(path: &str, text: &'a str) -> Option<Module<'a>> {
    let symbols = symbols_from_text(Path::new(path), text)
        .ok()?
        .into_iter()
        .map(|s| (s.name.clone(), s))
        .collect();
    let parsed = ruff_python_parser::parse_module(text).ok()?;
    let mut result = Module {
        bodies: BTreeMap::new(),
        origins: BTreeMap::new(),
        declarations: vec![],
        symbols,
    };
    for stmt in &parsed.syntax().body {
        if let Stmt::FunctionDef(f) = stmt {
            let name = f.name.to_string();
            result.declarations.push(&text[f.name.range()]);
            result.bodies.insert(name.clone(), &text[stmt.range()]);
            if result.origins.insert(name, path.into()).is_some() {
                return None;
            }
        } else {
            result.declarations.push(&text[stmt.range()]);
            if let Stmt::ImportFrom(i) = stmt {
                let Some(m) = i.module.as_ref() else { continue };
                if i.level != 0 || !identifier(m) {
                    continue;
                }
                for alias in &i.names {
                    if alias.asname.is_none()
                        && result
                            .origins
                            .insert(alias.name.to_string(), format!("{m}.py"))
                            .is_some()
                    {
                        return None;
                    }
                }
            }
        }
    }
    Some(result)
}

type Index<'a> = BTreeMap<&'a str, Module<'a>>;

fn index(files: &Workspace) -> Index<'_> {
    let mut paths = BTreeMap::new();
    for path in files.keys() {
        *paths.entry(path.to_ascii_lowercase()).or_insert(0) += 1;
    }
    if paths.contains_key("__init__.py")
        || paths.contains_key("hug.py")
        || paths.contains_key("hug/__init__.py")
    {
        return Index::new();
    }
    files
        .iter()
        .filter_map(|(path, text)| {
            let stem = path.strip_suffix(".py")?;
            if !identifier(stem)
                || text.len() > 16 * 1024 * 1024
                || paths[&path.to_ascii_lowercase()] != 1
                || paths.contains_key(&format!("{}/__init__.py", stem.to_ascii_lowercase()))
            {
                return None;
            }
            Some((path.as_str(), module(path, text)?))
        })
        .collect()
}

/// Inspect existing page uses. A simultaneous change to the page or its
/// imports needs a fresh review instead of carrying over old reset links.
pub fn reconcile(before: &Workspace, after: &Workspace) -> Report {
    analyze(before, after, None)
}

// The report deliberately groups identical impacts. Repair also needs the
// exact action origin and local form binding for each original placement.
pub(super) struct StaleUse {
    pub path: String,
    pub page: String,
    pub form: Option<String>,
    pub old: String,
    pub action: (String, String),
}

pub(super) fn analyze(
    before: &Workspace,
    after: &Workspace,
    mut stale: Option<&mut Vec<StaleUse>>,
) -> Report {
    let mut report = Report::default();
    let old = index(before);
    let new = index(after);
    for (path, text) in before.iter().filter(|(p, _)| p.ends_with(".py")) {
        let label = if path.strip_suffix(".py").is_some_and(identifier) {
            path.as_str()
        } else {
            ""
        };
        let mut context = Impact {
            path: label.into(),
            page: None,
            function: None,
            input: None,
            kind: ImpactKind::Review,
        };
        let Some(previous) = old.get(path.as_str()) else {
            report.impacts.push(context);
            continue;
        };
        let Ok(catalog) = section_catalog(Path::new(path), text, before) else {
            report.impacts.push(context);
            continue;
        };
        for page in catalog.pages {
            context.page = Some(page.name.clone());
            let Some(current) = new.get(path.as_str()).filter(|m| {
                previous.bodies.get(&page.name) == m.bodies.get(&page.name)
                    && previous.declarations == m.declarations
            }) else {
                report.impacts.push(context.clone());
                continue;
            };
            let mut nodes = vec![&page.root];
            while let Some(node) = nodes.pop() {
                nodes.extend(node.children.iter().rev());
                if node.kind == "opaque" || page.route_span.is_none() {
                    report.impacts.push(context.clone());
                    continue;
                }
                let Some(function) = &node.target else {
                    continue;
                };
                let item = Impact {
                    function: Some(function.clone()),
                    ..context.clone()
                };
                let pair = previous.origins.get(function).and_then(|origin| {
                    if origin != path {
                        let stem = origin.strip_suffix(".py")?;
                        if crate::origin::ambiguous(before, stem)
                            || crate::origin::ambiguous(after, stem)
                        {
                            return None;
                        }
                    }
                    let a = old.get(origin.as_str())?;
                    let b = new.get(origin.as_str())?;
                    if a.declarations != b.declarations
                        || current.origins.get(function) != Some(origin)
                    {
                        return None;
                    }
                    Some((origin, a.symbols.get(function)?, b.symbols.get(function)?))
                });
                if let Some((origin, a, b)) = pair {
                    compare(&mut report, &item, node, a, b, |old| {
                        if let Some(uses) = &mut stale {
                            uses.push(StaleUse {
                                path: path.clone(),
                                page: page.name.clone(),
                                form: node.binding.clone(),
                                old: old.into(),
                                action: (origin.clone(), function.clone()),
                            });
                        }
                    });
                } else {
                    report.impacts.push(item);
                }
            }
        }
    }
    report.impacts.dedup();
    report
}

fn compare(
    report: &mut Report,
    context: &Impact,
    node: &LayoutNode,
    a: &Symbol,
    b: &Symbol,
    mut stale: impl FnMut(&str),
) {
    use ImpactKind::*;
    fn inputs(s: &Symbol) -> BTreeMap<&str, &StaticField> {
        s.fields.iter().map(|f| (f.name.as_str(), f)).collect()
    }
    let before = inputs(a);
    let after = inputs(b);
    if !a.warnings.is_empty()
        || !b.warnings.is_empty()
        || a.authored_surfaces != b.authored_surfaces
    {
        report.impacts.push(context.clone());
        return;
    }
    for &name in before.keys().chain(after.keys()).collect::<BTreeSet<_>>() {
        let left = before.get(name);
        let right = after.get(name);
        let mut note = |kind| {
            report.impacts.push(Impact {
                input: Some(name.to_owned()),
                kind,
                ..context.clone()
            })
        };
        match (left, right) {
            (None, Some(f)) => {
                note(Added {
                    required: f.required,
                });
                if f.control.is_none() {
                    note(Review);
                }
            }
            (Some(_), None) => {
                note(Removed);
                let mut referenced = false;
                for (property, kind) in [
                    ("clear_on_success", StaleClear),
                    ("focus_on_success", StaleFocus),
                ] {
                    if node
                        .properties
                        .get(property)
                        .is_some_and(|p| p.value.split(", ").any(|s| s == name))
                    {
                        note(kind);
                        referenced = true;
                    }
                }
                if referenced {
                    stale(name);
                }
            }
            (Some(old), Some(new)) => {
                if old.binding != new.binding {
                    note(Review);
                }
                if old.required != new.required {
                    note(if new.required {
                        BecameRequired
                    } else {
                        BecameOptional
                    });
                }
                match (old.control, new.control) {
                    (Some(before), Some(after)) if before != after => {
                        note(ControlChanged { before, after })
                    }
                    (None, _) | (_, None) => note(Review),
                    _ if old.choices != new.choices => note(ChoicesChanged),
                    _ if old.annotation != new.annotation => note(TypeChanged),
                    _ => {}
                }
            }
            _ => {}
        }
    }
}
