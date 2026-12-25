//! Review-only evidence for a possible form success event. No Python execution.
use crate::{change_route::select, connect, entry::Imports, identifier, origin, Workspace};
use hug_source::{stable_binding, LayoutNode};
use ruff_python_ast::{Arguments, Expr, Stmt, StmtFunctionDef};
use serde::Serialize;
use std::collections::BTreeSet;

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct ConnectionHint {
    /// Page-local form binding, suitable for connect.
    pub form: String,
    /// Zero-based child indices from the page root.
    pub table: Vec<usize>,
    pub explanation: String,
    pub review_required: bool,
}

fn method<'a>(expr: &'a Expr, name: &str) -> Option<(&'a Expr, &'a Arguments)> {
    let Expr::Call(call) = expr else { return None };
    let Expr::Attribute(attr) = call.func.as_ref() else {
        return None;
    };
    (attr.attr.as_str() == name).then_some((&attr.value, &call.arguments))
}

fn named(expr: &Expr, name: &str) -> bool {
    matches!(expr, Expr::Name(n) if n.id.as_str()==name)
}

// Only one directly bound SQLite collection. Never group by the filename,
// table string or similar nouns in function names.
fn collection<'a>(body: &'a [Stmt], text: &str) -> Option<&'a str> {
    let mut imported = false;
    let mut found = None;
    for stmt in body {
        if let Stmt::ImportFrom(i) = stmt {
            imported |= i.level == 0
                && i.module.as_deref() == Some("hug")
                && i.names
                    .iter()
                    .any(|a| a.name.as_str() == "store" && a.asname.is_none());
        }
        let Stmt::Assign(a) = stmt else { continue };
        let [Expr::Name(binding)] = a.targets.as_slice() else {
            continue;
        };
        let Some((database, args)) = method(&a.value, "collection") else {
            continue;
        };
        let (store, db) = method(database, "sqlite")?;
        if !imported
            || !named(store, "store")
            || found.is_some()
            || !matches!(db.args.as_slice(), [Expr::StringLiteral(_)])
            || !db.keywords.is_empty()
            || !matches!(
                args.args.as_slice(),
                [Expr::StringLiteral(_), Expr::Name(_)]
            )
            || !args.keywords.is_empty()
        {
            return None;
        }
        found = Some(binding.id.as_str());
    }
    let id = found?;
    (identifier(id) && ["store", id].iter().all(|name| stable_binding(text, name))).then_some(id)
}

fn body(function: &StmtFunctionDef) -> &[Stmt] {
    match function.body.as_slice() {
        [Stmt::Expr(s), rest @ ..] if matches!(&*s.value, Expr::StringLiteral(_)) => rest,
        other => other,
    }
}

fn writes(function: &StmtFunctionDef, collection: &str) -> bool {
    let write = match body(function) {
        [Stmt::Expr(s)] => Some(&*s.value),
        [Stmt::Return(ret)] => ret.value.as_deref(),
        _ => None,
    };
    write
        .and_then(|e| method(e, "add"))
        .is_some_and(|(receiver, args)| {
            named(receiver, collection)
                && args.keywords.is_empty()
                && matches!(args.args.as_slice(), [value] if !matches!(value, Expr::Starred(_)))
        })
}

fn field(expr: &Expr, var: &str, name: &str) -> bool {
    matches!(expr, Expr::Attribute(a) if named(&a.value, var) && a.attr.as_str() == name)
}

// Accept a returned Page or the board's explicit Page wrapper. A read in a
// conditional branch or followed by unrelated logic isn't enough evidence.
fn reads(function: &StmtFunctionDef, collection: &str, hug_import: bool) -> bool {
    let params = &function.parameters;
    if params.len() != 2
        || !params.posonlyargs.is_empty()
        || !params.includes("cursor")
        || !params.includes("limit")
    {
        return false;
    }
    let read = match body(function) {
        [Stmt::Return(ret)] => ret.value.as_deref(),
        [Stmt::Assign(a), Stmt::Return(ret)] if hug_import => {
            let [Expr::Name(var)] = a.targets.as_slice() else {
                return false;
            };
            let Some((module, args)) = ret.value.as_deref().and_then(|e| method(e, "Page")) else {
                return false;
            };
            if !named(module, "hug")
                || !matches!(args.args.as_slice(), [items] if field(items, &var.id, "items"))
                || !matches!(args.keywords.as_slice(), [key] if key.arg.as_deref() == Some("next_cursor") && field(&key.value, &var.id, "next_cursor"))
            {
                return false;
            }
            Some(&*a.value)
        }
        _ => None,
    };
    read.and_then(|e| method(e, "recent"))
        .is_some_and(|(receiver, args)| {
            named(receiver, collection)
                && args.args.is_empty()
                && args.keywords.len() == 2
                && ["cursor", "limit"].iter().all(|name| {
                    args.find_keyword(name)
                        .is_some_and(|kw| named(&kw.value, name))
                })
        })
}

// The layout pass already required a unique local declaration or a direct,
// unaliased sibling import for each target. Keep the entire comparison in
// one source. Even identical collection spellings in two files prove nothing.
fn handlers<'a>(
    files: &'a Workspace,
    path: &str,
    body: &[Stmt],
    root: &LayoutNode,
) -> Option<(&'a str, &'a str)> {
    let mut names = BTreeSet::new();
    let mut stack = vec![root];
    while let Some(node) = stack.pop() {
        if node.kind == "opaque" {
            return None;
        }
        if let Some(name) = &node.target {
            names.insert(name.as_str());
        }
        stack.extend(&node.children);
    }
    let mut imports = Imports::new();
    for stmt in body {
        let Stmt::ImportFrom(i) = stmt else { continue };
        for alias in &i.names {
            if alias.asname.is_none() && names.contains(alias.name.as_str()) {
                let module = i.module.as_deref()?;
                if i.level != 0 || !identifier(module) {
                    return None;
                }
                imports
                    .entry(module.into())
                    .or_default()
                    .insert(alias.name.to_string());
            }
        }
    }
    let key = if let Some((module, imported)) = imports.first_key_value() {
        if imports.len() != 1 || imported.len() != names.len() {
            return None;
        }
        origin::check(files, path.strip_suffix(".py")?, &imports).ok()?;
        format!("{module}.py")
    } else {
        path.into()
    };
    files
        .get_key_value(&key)
        .map(|(file, source)| (file.as_str(), source.as_str()))
}

/// Suggest a link only for an unambiguous local write and read on a literal
/// page. Discard the in-memory trial edit. The developer must choose a link.
pub fn connection_hints(
    files: &Workspace,
    path: &str,
    page: &str,
) -> Result<Vec<ConnectionHint>, Vec<String>> {
    let selected = select(files, path, page).map_err(|e| vec![e])?;
    if selected.route.provider_declared != Some(false) || selected.root.kind == "opaque" {
        return Ok(vec![]);
    }
    let parsed = ruff_python_parser::parse_module(selected.source)
        .map_err(|_| vec!["Review page syntax.".into()])?;
    let Some((module, source)) = handlers(files, path, &parsed.syntax().body, &selected.root)
    else {
        return Ok(vec![]);
    };
    let imported;
    let body = if module == path {
        &parsed.syntax().body
    } else {
        imported = ruff_python_parser::parse_module(source)
            .map_err(|_| vec!["Review sibling syntax.".into()])?;
        &imported.syntax().body
    };
    let Some(id) = collection(body, source) else {
        return Ok(vec![]);
    };
    let hug_import = body.iter().any(|stmt| {
        matches!(stmt, Stmt::Import(group)
        if group.names.iter().any(|a| a.name.as_str() == "hug" && a.asname.is_none()))
    }) && stable_binding(source, "hug");
    let mut writers = BTreeSet::new();
    let mut readers = BTreeSet::new();
    for stmt in body {
        let Stmt::FunctionDef(f) = stmt else { continue };
        if !f.decorator_list.is_empty()
            || f.parameters.vararg.is_some()
            || f.parameters.kwarg.is_some()
            || f.parameters.iter().any(|p| p.name().starts_with('_'))
        {
            continue;
        }
        if writes(f, id) {
            writers.insert(f.name.as_str());
        }
        if reads(f, id, hug_import) {
            readers.insert(f.name.as_str());
        }
    }
    let mut writer = None;
    let mut tables = Vec::new();
    let mut stack: Vec<(&LayoutNode, Vec<usize>)> = vec![(&selected.root, vec![])];
    while let Some((node, indices)) = stack.pop() {
        if let Some(target) = node.target.as_deref() {
            if node.kind == "form" && writers.contains(target) {
                let Some(binding) = node.binding.as_deref() else {
                    return Ok(vec![]);
                };
                if writer.replace((binding, target)).is_some() {
                    return Ok(vec![]);
                }
            }
            if node.kind == "table"
                && readers.contains(target)
                && !node.properties.contains_key("refresh_on")
                && !node.properties.contains_key("invalidate_on")
            {
                tables.push((indices, target));
            }
        } else {
            for (i, child) in node.children.iter().enumerate().rev() {
                let mut child_indices = indices.clone();
                child_indices.push(i);
                stack.push((child, child_indices));
            }
        }
    }
    let Some((form, action)) = writer else {
        return Ok(vec![]);
    };
    // Bound the number of full-source round trips in large layouts.
    let mut hints = Vec::new();
    for (table, reader) in tables.into_iter().take(8) {
        if connect(files, path, page, &table, Some(form)).is_ok() {
            hints.push(ConnectionHint {
                form: form.into(),
                table,
                review_required: true,
                explanation: format!(
                    "In {module}, {action} calls {id}.add and {reader} returns rows from {id}.recent. \
                     Review permissions and reader effects before refreshing on {form}.success."
                ),
            });
        }
    }
    Ok(hints)
}
