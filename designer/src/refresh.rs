//! A reviewed module-level read edge, separate from visual presentation.
//! Only parse text supplied by the caller. Never import, sample or run a reader.
use hug_source::{adaptive, Symbol};
use ruff_python_ast::{
    visitor::{self, Visitor},
    Expr, Stmt,
};
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    ops::Range,
    path::Path,
};

const DECLARATION:&str = "Review hug.refresh in Python. Use one direct module-level declaration per reader with distinct earlier public writers.";
const BINDINGS:&str = "Use a single, unaliased import hug and stable local names. Review ambiguous or dynamic registrations in Python.";
const ELIGIBLE:&str = "Choose a visible public record list with only optional keyword-only Literal filters, or an already linked paged reader.";
const WRITERS: &str =
    "Choose distinct visible local forms as writers. Readers cannot trigger other readers.";

pub(crate) struct Plan {
    pub text: String,
    pub review: Vec<String>,
}

#[derive(Serialize)]
pub(crate) struct Choices {
    pub readers: Vec<String>,
    pub writers: Vec<String>,
    pub current: BTreeMap<String, Vec<String>>,
}

struct Declaration {
    statement: Range<usize>,
    value: Range<usize>,
    writers: Vec<String>,
}

struct Module {
    insert_import: Option<usize>,
    declarations: BTreeMap<String, Declaration>,
    symbols: Vec<Symbol>,
    visible: BTreeSet<String>,
    choices: Choices,
}

// A call through a renamed import, a nested registration, or a reference to
// hug.refresh as a value cannot be edited as a single top-level statement.
#[derive(Default)]
struct References {
    imported: bool,
    refreshes: usize,
    ambiguous: bool,
}
impl<'a> Visitor<'a> for References {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        match stmt {
            Stmt::Import(i) => {
                for alias in &i.names {
                    if alias.name.as_str() == "hug" {
                        self.ambiguous |= i.is_lazy || alias.asname.is_some() || self.imported;
                        self.imported = true;
                    }
                }
            }
            Stmt::ImportFrom(i) => {
                self.ambiguous |= i.names.iter().any(|a| {
                    a.name.as_str() == "*"
                        || (i.module.as_deref() == Some("hug")
                            && (a.name.as_str() == "refresh"
                                || hug_source::AUTHORED_SURFACES.contains(&a.name.as_str())))
                });
            }
            _ => (),
        }
        visitor::walk_stmt(self, stmt);
    }
    fn visit_expr(&mut self, expr: &'a Expr) {
        match expr {
            Expr::Attribute(a) if matches!(a.value.as_ref(),Expr::Name(n) if n.id=="hug") => {
                if a.attr.as_str() == "refresh" {
                    self.refreshes += 1;
                }
                self.ambiguous |=
                    !self.imported || hug_source::AUTHORED_SURFACES.contains(&a.attr.as_str());
                return;
            }
            Expr::Name(n) if matches!(n.id.as_str(), "hug" | "__import__") => self.ambiguous = true,
            Expr::Attribute(a)
                if matches!(a.attr.as_str(), "__hug_refresh__" | "import_module") =>
            {
                self.ambiguous = true
            }
            _ => (),
        }
        visitor::walk_expr(self, expr);
    }
}

fn declaration(stmt: &Stmt) -> Result<Option<(String, Declaration)>, String> {
    let Stmt::Expr(statement) = stmt else {
        return Ok(None);
    };
    let Expr::Call(call) = statement.value.as_ref() else {
        return Ok(None);
    };
    let Expr::Attribute(method) = call.func.as_ref() else {
        return Ok(None);
    };
    if method.attr.as_str() != "refresh"
        || !matches!(method.value.as_ref(),Expr::Name(n) if n.id=="hug")
    {
        return Ok(None);
    }
    let ([Expr::Name(reader)], [after]) = (
        call.arguments.args.as_ref(),
        call.arguments.keywords.as_ref(),
    ) else {
        return Err(DECLARATION.into());
    };
    if after.arg.as_deref() != Some("after") {
        return Err(DECLARATION.into());
    }
    let (range, names) = match &after.value {
        Expr::Name(n) => (n.range, vec![n.id.to_string()]),
        Expr::Tuple(items) if !items.elts.is_empty() => (
            items.range,
            items
                .elts
                .iter()
                .map(|e| match e {
                    Expr::Name(n) => Ok(n.id.to_string()),
                    _ => Err(DECLARATION),
                })
                .collect::<Result<Vec<_>, _>>()?,
        ),
        _ => return Err(DECLARATION.into()),
    };
    Ok(Some((
        reader.id.to_string(),
        Declaration {
            statement: statement.range.to_std_range(),
            value: range.to_std_range(),
            writers: names,
        },
    )))
}

fn inspect(path: &Path, source: &str, settings: &str) -> Result<Module, String> {
    let scope = path
        .to_str()
        .filter(|s| {
            s.ends_with(".py")
                && !matches!(*s, "hug.py" | "__init__.py")
                && !s.contains(['\\', '/'])
        })
        .ok_or("Choose a Python module in the project root.")?;
    let (symbols, page) = adaptive::module_from_text(path, source)?;
    if page || symbols.iter().any(|s| !s.authored_surfaces.is_empty()) {
        return Err("Use the authored application to edit its connections.".into());
    }
    let syntax = ruff_python_parser::parse_module(source).map_err(|_| DECLARATION)?;
    let body = &syntax.syntax().body;
    let mut refs = References::default();
    refs.visit_body(body);
    let mut imported = false;
    let mut declarations = BTreeMap::new();
    for stmt in body {
        if let Stmt::Import(i) = stmt {
            imported |= i
                .names
                .iter()
                .any(|a| a.name.as_str() == "hug" && a.asname.is_none());
        }
        if let Some((name, call)) = declaration(stmt)? {
            if declarations.insert(name, call).is_some() {
                return Err(DECLARATION.into());
            }
        }
    }
    if refs.ambiguous
        || imported != refs.imported
        || refs.refreshes != declarations.len()
        || (imported && !hug_source::stable_binding(source, "hug"))
    {
        return Err(BINDINGS.into());
    }
    // Insert after the module docstring and leading imports, on a complete
    // physical line. Preserve shebang, encoding cookie, future imports and comments.
    let insert_import = if imported {
        None
    } else {
        let mut insert = 0;
        for (i, stmt) in body.iter().enumerate() {
            let end = match stmt {
                Stmt::Expr(e) if i == 0 && matches!(*e.value, Expr::StringLiteral(_)) => {
                    e.range.end()
                }
                Stmt::Import(s) => s.range.end(),
                Stmt::ImportFrom(s) => s.range.end(),
                _ => break,
            }
            .to_usize();
            let suffix = source[end..].split('\n').next().unwrap().trim();
            if !suffix.is_empty() && !suffix.starts_with('#') {
                return Err(BINDINGS.into());
            }
            insert = end
                + source[end..]
                    .find('\n')
                    .map_or(source.len() - end, |n| n + 1);
        }
        if insert == 0 {
            insert = source.len() - source.trim_start_matches('\u{feff}').len();
            while let Some(line) = source[insert..].split_inclusive('\n').next() {
                if !line.trim().is_empty() && !line.trim_start().starts_with('#') {
                    break;
                }
                insert += line.len();
            }
        }
        Some(insert)
    };
    let visual = adaptive::visual::describe(&symbols, settings, scope)?;
    let (model, origins) =
        adaptive::settings::resolve_model(adaptive::project(&symbols), settings, scope, true)?;
    let sections = adaptive::sections(&model, &origins.organization);
    let visible: BTreeSet<_> = adaptive::visual::visible(&visual, scope, &sections)
        .into_iter()
        .flat_map(|s| s.names)
        .collect();
    let mut readers = vec![];
    let mut writers = vec![];
    let mut current = BTreeMap::new();
    for (name, call) in &declarations {
        let rows = symbols
            .iter()
            .find(|s| &s.name == name)
            .and_then(Symbol::display_rows)
            .ok_or(DECLARATION)?;
        if rows.after != call.writers || call.writers.iter().any(|w| declarations.contains_key(w)) {
            return Err(DECLARATION.into());
        }
    }
    for symbol in &symbols {
        let name = &symbol.name;
        if !visible.contains(name) || !symbol.library_bindable || symbol.has_private_input {
            continue;
        }
        if let Some(rows) = symbol.display_rows() {
            if symbol.adaptive_fields().all(|f| f.table_filter()) {
                if !rows.after.is_empty() {
                    if !declarations.contains_key(name) {
                        return Err(DECLARATION.into());
                    }
                    current.insert(name.clone(), rows.after.clone());
                }
                readers.push(name.clone());
            }
        } else if !visual.results.contains_key(&format!("{scope}:{name}")) {
            writers.push(name.clone());
        }
    }
    current.retain(|_, linked| linked.iter().all(|name| writers.contains(name)));
    readers.retain(|name| !declarations.contains_key(name) || current.contains_key(name));
    Ok(Module {
        insert_import,
        declarations,
        symbols,
        visible,
        choices: Choices {
            readers,
            writers,
            current,
        },
    })
}

pub(crate) fn choices(path: &Path, source: &str, settings: &str) -> Result<Choices, String> {
    Ok(inspect(path, source, settings)?.choices)
}

fn edit(source: &str, module: &Module, reader: &str, writers: &[String]) -> Result<String, String> {
    let mut text = source.to_owned();
    let after = if writers.len() == 1 {
        writers[0].clone()
    } else {
        format!("({})", writers.join(", "))
    };
    if let Some(decl) = module.declarations.get(reader) {
        if decl.writers == writers {
            return Err("Change the linked writers before reviewing.".into());
        }
        // Review and history show complete changed lines. Even a byte-exact
        // edit within a line would repeat unrelated code or private comments.
        let line = decl.statement.clone();
        let end = source[line.end..]
            .find('\n')
            .map_or(source.len(), |off| line.end + off + 1);
        if source[line.clone()].contains('#')
            || !source[line.end..end].trim().is_empty()
            || !source[..line.start].ends_with('\n')
        {
            return Err("Move comments and other statements onto separate lines outside hug.refresh before editing its links.".into());
        }
        if writers.is_empty() {
            text.replace_range(line.start..end, "");
        } else {
            text.replace_range(decl.value.clone(), &after);
        }
    } else {
        if writers.is_empty() {
            return Err("Choose at least one writer to enable automatic reads.".into());
        }
        let newline = if source.contains("\r\n") {
            "\r\n"
        } else {
            "\n"
        };
        if let Some(offset) = module.insert_import {
            text.insert_str(offset, &format!("import hug{newline}"));
        }
        // Appending to a nonterminated file would replace its last
        // physical line in the diff, potentially exposing unrelated values.
        if !source.ends_with('\n') {
            return Err("Add a final newline in Python before adding a refresh link.".into());
        }
        text.push_str(&format!("hug.refresh({reader}, after={after}){newline}"));
    }
    Ok(text)
}

pub(crate) fn plan(
    path: &Path,
    source: &str,
    settings: &str,
    reader: &str,
    writers: &[String],
) -> Result<Plan, String> {
    let module = inspect(path, source, settings)?;
    if !module.choices.readers.iter().any(|name| name == reader) {
        return Err(ELIGIBLE.into());
    }
    let previous = module.choices.current.get(reader);
    let mut distinct = BTreeSet::new();
    if writers
        .iter()
        .any(|w| !module.choices.writers.contains(w) || !distinct.insert(w))
    {
        return Err(WRITERS.into());
    }
    if !hug_source::stable_binding(source, reader)
        || previous
            .into_iter()
            .flatten()
            .chain(writers)
            .any(|name| !hug_source::stable_binding(source, name))
    {
        return Err(BINDINGS.into());
    }
    let before = module
        .symbols
        .iter()
        .find(|s| s.name == reader)
        .and_then(Symbol::display_rows)
        .ok_or(ELIGIBLE)?;
    if writers.is_empty() && before.page_size.is_some() {
        return Err("A paged history needs a writer. Keep at least one link or change the Python reader first.".into());
    }
    let text = edit(source, &module, reader, writers)?;
    let updated = inspect(path, &text, settings)?;
    let symbol = updated
        .symbols
        .iter()
        .find(|s| s.name == reader)
        .ok_or(ELIGIBLE)?;
    let rows = symbol.display_rows().ok_or(ELIGIBLE)?;
    if rows.after != writers
        || module.choices.readers != updated.choices.readers
        || module.choices.writers != updated.choices.writers
        || before.page_size != rows.page_size
        || !before
            .columns
            .iter()
            .map(|c| (&c.name, &c.kind))
            .eq(rows.columns.iter().map(|c| (&c.name, &c.kind)))
    {
        return Err(DECLARATION.into());
    }
    let review = effects(&module, &updated, reader)?;
    Ok(Plan { text, review })
}

// Recompute effects in the actual direction of the exact pending inverse.
// A replay can restore a comment-free declaration without restoring the
// canonical formatting produced by a new plan.
pub(crate) fn history(
    path: &Path,
    source: &str,
    destination: &str,
    settings: &str,
) -> Result<Vec<String>, String> {
    let module = inspect(path, source, settings)?;
    let updated = inspect(path, destination, settings)?;
    let mut changed = module
        .choices
        .readers
        .iter()
        .filter(|name| module.choices.current.get(*name) != updated.choices.current.get(*name));
    let reader = changed.next().ok_or(DECLARATION)?;
    if changed.next().is_some() {
        return Err(DECLARATION.into());
    }
    effects(&module, &updated, reader)
}

fn effects(module: &Module, updated: &Module, reader: &str) -> Result<Vec<String>, String> {
    let before = module
        .symbols
        .iter()
        .find(|s| s.name == reader)
        .and_then(Symbol::display_rows)
        .ok_or(ELIGIBLE)?;
    let symbol = updated
        .symbols
        .iter()
        .find(|s| s.name == reader)
        .ok_or(ELIGIBLE)?;
    let rows = symbol.display_rows().ok_or(ELIGIBLE)?;
    let writers = &rows.after;
    let visible = |names: &[String]| {
        names
            .iter()
            .filter(|n| updated.visible.contains(*n))
            .cloned()
            .collect::<Vec<_>>()
            .join(", ")
    };
    let mut review = Vec::new();
    if module.insert_import.is_some() && updated.insert_import.is_none() {
        review.push("Add import hug. Running the module will import the installed framework. No project code ran during review.".into());
    } else if updated.insert_import.is_some() && module.insert_import.is_none() {
        review.push("Remove the import hug added with the declaration.".into());
    }
    if writers.is_empty() {
        review.push(format!(
            "Remove the explicit read of {reader} after {}.",
            before.after.join(", ")
        ));
        let passive = visible(&rows.passive_after);
        if passive.is_empty() {
            review.push(format!(
                "No automatic link detected. Only manual submission calls {reader}."
            ));
            if symbol.fields.is_empty() {
                review.push("A direct list may still supply a passive snapshot at runtime.".into());
            }
        } else {
            review.push(format!("Automatic snapshots can still appear when shown and after {passive} while visible. Flutter checks the direct list at runtime without invoking {reader}."));
        }
    } else {
        review.push(format!(
            "Call {reader} when shown, after successful submission of {} while visible and on explicit refresh. \
             Review authorization and effects first. Use only a bounded read. \
             Retrying a failed refresh calls the reader without repeating the write.",
            writers.join(", ")
        ));
        let passive = visible(&before.passive_after);
        if !passive.is_empty() {
            review.push(format!(
                "Replace inferred list snapshots after {passive} with a call to the Python reader."
            ));
        }
        if let Some(size) = rows.page_size {
            review.push(format!("Read up to {size} records per page. Older requests another page. A linked success returns to the newest page."));
        } else {
            review.push("Display the list in the order returned, without paging. The refresh fails if the reader returns more than 100 records.".into());
        }
        for filter in symbol.adaptive_fields() {
            let value = filter
                .default_choice
                .and_then(|index| filter.choices.get(index))
                .ok_or(ELIGIBLE)?;
            review.push(format!(
                "Filter {} starts at {value:?}. Refresh uses the applied choice.",
                filter.name
            ));
        }
    }
    let fields = rows
        .columns
        .iter()
        .map(|f| f.name.as_str())
        .collect::<Vec<_>>()
        .join(", ");
    review.push(format!("Public result fields of {reader}: {fields}. A hidden column is still returned. This change grants no access."));
    Ok(review)
}

#[cfg(test)]
mod tests {
    use super::*;
    const BASE: &str = r#"#!/usr/bin/python3
# coding: utf-8
"""Demo."""
from dataclasses import dataclass
from typing import Literal  # keep me

@dataclass
class Task:
    title: str
    _note: str = 'private-canary'

_items: list[Task] = []

def save(task: Task):
    _items.append(task)
def correct(title: str):
    raise RuntimeError("do not submit")
def recent() -> list[Task]:
    return _items
def filtered(*, station: Literal['Bench', 'Desk'] = 'Desk') -> list[Task]:
    raise RuntimeError("do not read")
"#;
    fn path() -> &'static Path {
        Path::new("file.py")
    }
    fn link(source: &str, reader: &str, writers: &[&str]) -> Result<Plan, String> {
        plan(
            path(),
            source,
            "",
            reader,
            &writers.iter().map(|w| w.to_string()).collect::<Vec<_>>(),
        )
    }
    #[test]
    fn passive_becomes_explicit_then_reverts_to_snapshot() {
        let original = BASE.replace('\n', "\r\n");
        let candidates = choices(path(), &original, "").unwrap();
        assert_eq!(candidates.readers, ["recent", "filtered"]);
        assert_eq!(candidates.writers, ["save", "correct"]);
        assert!(candidates.current.is_empty());
        let add = link(&original, "recent", &["correct", "save"]).unwrap();
        let imported = original.replace("# keep me\r\n", "# keep me\r\nimport hug\r\n");
        assert_eq!(
            add.text,
            format!("{imported}hug.refresh(recent, after=(correct, save))\r\n")
        );
        let review = add.review.join(" ");
        for label in [
            "import hug",
            "when shown",
            "correct, save",
            "title",
            "Retry",
            "inferred",
        ] {
            assert!(review.contains(label), "{label}")
        }
        assert!(!review.contains("private-canary") && !review.contains("_note"));
        let edited = link(&add.text, "recent", &["save"]).unwrap();
        assert_eq!(edited.text, add.text.replace("(correct, save)", "save"));
        let remove = link(&edited.text, "recent", &[]).unwrap();
        assert_eq!(remove.text, imported);
        assert!(remove.review.join(" ").contains("snapshots"));
    }

    #[test]
    fn keep_future_imports_and_prove_no_review_executes_python() {
        let source = BASE
            .replace(
                "from dataclasses",
                "from __future__ import annotations\nfrom dataclasses",
            )
            .replace(
                "@dataclass",
                "raise RuntimeError('never import the project')\n@dataclass",
            );
        let added = link(&source, "recent", &["save"]).unwrap();
        assert_eq!(
            added.text,
            format!(
                "{}hug.refresh(recent, after=save)\n",
                source.replace("# keep me\n", "# keep me\nimport hug\n")
            )
        );
        assert!(added.review.join(" ").contains("100 records"));
    }

    #[test]
    fn filters_use_the_public_default_and_disconnect_to_manual() {
        let source =
            format!("import hug\n{BASE}hug.refresh(recent, after=save) # other reader\n# end\n");
        let added = link(&source, "filtered", &["correct"]).unwrap();
        assert_eq!(
            added.text,
            format!("{source}hug.refresh(filtered, after=correct)\n")
        );
        assert!(added
            .review
            .join(" ")
            .contains("station starts at \"Desk\""));
        let before = format!("{}# retained\n", added.text);
        let updated = link(&before, "filtered", &["save", "correct"]).unwrap();
        assert_eq!(
            updated.text,
            before.replace("after=correct", "after=(save, correct)")
        );
        let removed = link(&updated.text, "filtered", &[]).unwrap();
        assert_eq!(removed.text, format!("{source}# retained\n"));
        assert!(removed.review.join(" ").contains("manual"));
        assert_eq!(
            choices(path(), &removed.text, "").unwrap().current["recent"],
            ["save"]
        );
    }

    #[test]
    fn keep_unrelated_source_off_review_and_history_lines() {
        let source = format!("import hug\n{BASE}_note = 'private-canary'");
        let failure = link(&source, "recent", &["save"]).err().unwrap();
        assert!(failure.contains("final newline") && !failure.contains("private-canary"));
        for statement in [
            "hug.refresh(recent, after=save); _note = 'private-canary'",
            "_note = 'private-canary'; hug.refresh(recent, after=save)",
            "hug.refresh(recent, after=save) # private-canary",
            "hug.refresh(recent, # private-canary\n after=save)",
        ] {
            let source = format!("import hug\n{BASE}{statement}\n");
            for writers in [&["correct"][..], &[]] {
                let failure = link(&source, "recent", writers).err().unwrap();
                assert!(!failure.contains("private-canary"));
            }
        }
    }

    #[test]
    fn history_and_review_only_describe_active_snapshot_writers() {
        let settings = "[modules.'file.py']\nhidden=['file.py:save']\n";
        let added = plan(path(), BASE, settings, "recent", &["correct".into()]).unwrap();
        assert!(!added.review.join(" ").contains("inferred"));
        assert_eq!(
            history(path(), BASE, &added.text, settings).unwrap(),
            added.review
        );
        let undo = history(path(), &added.text, BASE, settings)
            .unwrap()
            .join(" ");
        assert!(undo.contains("manual") && undo.contains("Remove the import"));
        assert!(!undo.contains("snapshots"));
    }

    #[test]
    fn paging_stays_bound_and_cursor_is_not_a_filter() {
        let py = format!(
            "import hug\n{}hug.refresh(recent, after=save)\n",
            BASE.replace(
                "recent() -> list[Task]",
                "recent(cursor=None, limit=13) -> hug.Page[Task]"
            )
        );
        let result = link(&py, "recent", &["correct"]).unwrap();
        let review = result.review.join(" ");
        assert!(review.contains("13 records") && !review.contains("cursor"));
        assert!(link(&py, "recent", &[]).is_err());
        for invalid in ["limit=0", "limit=101", "limit: int=13", "limit=value"] {
            assert!(link(&py.replace("limit=13", invalid), "recent", &["correct"]).is_err());
        }
    }

    #[test]
    fn refuses_hidden_private_or_stale_links_and_unsupported_filters() {
        for id in ["recent", "correct"] {
            let settings = format!("[modules.\"file.py\"]\nhidden = ['file.py:{id}']\n");
            assert!(plan(path(), BASE, &settings, "recent", &["correct".into()]).is_err());
        }
        for bad in [
            vec![],
            vec!["missing"],
            vec!["correct", "correct"],
            vec!["filtered"],
            vec!["recent"],
            vec!["correct()"],
        ] {
            assert!(link(BASE, "recent", &bad).is_err());
        }
        for replace in [
            "def correct(*, _actor: str):",
            "@decorator\ndef correct(title: str):",
            "def correct(*, _unused=None):",
        ] {
            assert!(link(
                &BASE.replace("def correct(title: str):", replace),
                "recent",
                &["correct"]
            )
            .is_err());
        }
        for params in [
            "station: Literal['Bench']='Bench'",
            "*, _actor: str",
            "*, station: Literal['Desk']='Other'",
            "*, station: str='Desk'",
            "*, password: Literal['Desk']='Desk'",
            "**kwargs",
        ] {
            assert!(
                link(
                    &BASE.replace("recent()", &format!("recent({params})")),
                    "recent",
                    &["correct"]
                )
                .is_err(),
                "{params}"
            );
        }
    }

    #[test]
    fn never_rewrite_ambiguous_declarations_or_other_bindings() {
        for tail in [
            "correct=save",
            "from another import correct",
            "from other import *",
            "hug = None",
            "from hug import refresh as register",
            "import hug as renamed",
            "globals()['correct'] = save",
            "correct.__name__='oops'",
            "hook = hug.refresh",
            "__import__('hug').refresh(recent, after=save)",
            "@hug.ui('/private')\ndef _admin(): pass",
            "from hug import post as publish",
            "hug.refresh(recent, after=save)\nhug.refresh(filtered, after=recent)",
            "if True:\n    hug.refresh(recent,after=correct)",
            "hug.refresh(recent,after=save)\nhug.refresh(recent,after=save)",
            "hug.refresh(recent,after=foreign)",
            "hug.refresh(filtered, after=recent)",
            "hug.refresh(recent, after=(save,  # keep this\n correct))",
        ] {
            let py = format!("import hug\n{BASE}{tail}\n");
            assert!(link(&py, "recent", &["correct"]).is_err(), "{tail}");
        }
    }
}
