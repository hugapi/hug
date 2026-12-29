//! Offer only a closed, single-module form whose code projects a plain
//! integer directly. Changing a persisted type needs a migration, not this edit.
use super::Plan;
use hug_source::{hide_default, modeling};
use ruff_python_ast::{Expr, Stmt};
use serde::Serialize;
use std::{collections::BTreeSet, ops::Range, path::Path};

const UNSUPPORTED: &str = "Reopen the module. Use an unstored public draft with a required integer and a direct form returning that field. Review storage and other uses in Python.";
const MAX_CHOICES: usize = 8;
const MODULE_LIMIT: usize = 32 * 1024;

#[derive(Serialize, Debug)]
pub(crate) struct Choice {
    pub(crate) record: String,
    pub(crate) field: String,
    pub(crate) alias: String,
    pub(crate) target: String,
    pub(crate) label: String,
    pub(crate) archived: Option<String>,
    pub(crate) uses: Vec<String>,
}

fn public(name: &str) -> bool {
    name.is_ascii() && name.len() <= 80 && !name.starts_with('_') && !hide_default(name)
}

fn name(expr: &Expr) -> Option<&str> {
    let Expr::Name(n) = expr else { return None };
    Some(n.id.as_str())
}

fn plain(expr: &Expr) -> Option<&str> {
    let Expr::StringLiteral(s) = expr else {
        return None;
    };
    (!s.value.is_implicit_concatenated()).then(|| s.value.to_str())
}

struct Draft<'a> {
    record: &'a str,
    field: &'a str,
    span: Range<usize>,
    aliases: Vec<&'a str>,
    forms: Vec<(&'a str, &'a str)>,
}

// Accept only declarations we understand in their original order. This is a
// complete grammar for the drawing operation, not an absence-of-writes guess.
fn inspect<'a>(path: &Path, body: &'a [Stmt], text: &str) -> Option<(Draft<'a>, BTreeSet<String>)> {
    let file = path.file_name()?.to_str()?;
    if path != Path::new(file)
        || matches!(
            file.to_ascii_lowercase().as_str(),
            "dataclasses.py" | "typing.py" | "hug.py" | "sqlite3.py" | "__init__.py"
        )
    {
        return None;
    }
    let mut databases = BTreeSet::new();
    let mut names = BTreeSet::from(["str", "int", "float", "bool"]);
    let mut classes = BTreeSet::new();
    let mut stored = BTreeSet::new();
    let mut stores = BTreeSet::new();
    let mut collections = BTreeSet::new();
    let mut aliases = vec![];
    let mut draft: Option<Draft> = None;
    for stmt in body {
        match stmt {
            Stmt::Import(i) if !i.is_lazy => {
                for m in &i.names {
                    if m.asname.is_some()
                        || !matches!(m.name.as_str(), "hug" | "typing")
                        || !names.insert(m.name.as_str())
                    {
                        return None;
                    }
                }
            }
            Stmt::ImportFrom(i) if !i.is_lazy && i.level == 0 => {
                for m in &i.names {
                    if m.asname.is_some()
                        || !matches!(
                            (i.module.as_deref(), m.name.as_str()),
                            (Some("typing"), "Annotated") | (Some("dataclasses"), "dataclass")
                        )
                        || !names.insert(m.name.as_str())
                    {
                        return None;
                    }
                }
            }
            Stmt::Expr(e) if plain(&e.value).is_some() => (),
            Stmt::ClassDef(c) => {
                let record = c.name.as_str();
                let [decorator] = c.decorator_list.as_slice() else {
                    return None;
                };
                if !public(record)
                    || !names.insert(record)
                    || !names.contains("dataclass")
                    || name(&decorator.expression) != Some("dataclass")
                    || c.arguments.is_some()
                    || c.type_params.is_some()
                {
                    return None;
                }
                classes.insert(record);
                for field in &c.body {
                    let Stmt::AnnAssign(a) = field else {
                        return None;
                    };
                    let member = name(&a.target)?;
                    if !a.simple || !public(member) || names.contains(member) {
                        return None;
                    }
                    match (name(&a.annotation)?, a.value.as_deref()) {
                        ("int", None) if !aliases.is_empty() => {
                            // One integer field, one or more explicit projections.
                            if draft.is_some() {
                                return None;
                            }
                            let Expr::Name(ty) = a.annotation.as_ref() else {
                                return None;
                            };
                            let span = ty.range.to_std_range();
                            if text.get(span.clone())? != "int" {
                                return None;
                            }
                            draft = Some(Draft {
                                record,
                                field: member,
                                span,
                                aliases: aliases.clone(),
                                forms: vec![],
                            });
                        }
                        ("int" | "str" | "float" | "bool", None) => (),
                        ("bool", Some(Expr::BooleanLiteral(_))) if aliases.is_empty() => (),
                        _ => return None,
                    }
                }
            }
            Stmt::Assign(a) => {
                let [target] = a.targets.as_slice() else {
                    return None;
                };
                let binding = name(target)?;
                if !public(binding) || !names.insert(binding) || !names.contains("hug") {
                    return None;
                }
                match a.value.as_ref() {
                    Expr::Call(call) if call.arguments.keywords.is_empty() => {
                        let Expr::Attribute(method) = &*call.func else {
                            return None;
                        };
                        match (method.attr.as_str(), call.arguments.args.as_slice()) {
                            ("sqlite", [file]) if plain(file).is_some() => {
                                let Expr::Attribute(store) = &*method.value else {
                                    return None;
                                };
                                if store.attr.as_str() != "store" || name(&store.value)? != "hug" {
                                    return None;
                                }
                                // Only sibling SQLite files. Never resolve a path or open data.
                                let db = plain(file)?;
                                let (stem, ext) = db.rsplit_once('.')?;
                                if stem.is_empty()
                                    || !stem.bytes().all(|b| {
                                        b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-')
                                    })
                                    || !matches!(ext, "db" | "sqlite" | "sqlite3")
                                {
                                    return None;
                                }
                                databases.insert(db.to_owned());
                                stores.insert(binding);
                            }
                            ("collection", [key, model])
                                if public(plain(key)?) && stores.contains(name(&method.value)?) =>
                            {
                                let class = name(model)?;
                                if !classes.contains(class) {
                                    return None;
                                }
                                stored.insert(class);
                                collections.insert(binding);
                            }
                            _ => return None,
                        }
                    }
                    Expr::Subscript(s) if aliases.len() < MAX_CHOICES => {
                        let Expr::Tuple(t) = s.slice.as_ref() else {
                            return None;
                        };
                        let [base, Expr::Call(reference)] = t.elts.as_slice() else {
                            return None;
                        };
                        let [target] = reference.arguments.args.as_slice() else {
                            return None;
                        };
                        let Expr::Attribute(method) = reference.func.as_ref() else {
                            return None;
                        };
                        if name(base)? != "int"
                            || !collections.contains(name(target)?)
                            || name(&method.value)? != "hug"
                            || method.attr.as_str() != "Reference"
                        {
                            return None;
                        }
                        match s.value.as_ref() {
                            Expr::Name(n) if n.id == "Annotated" && names.contains("Annotated") => {
                            }
                            Expr::Attribute(m)
                                if m.attr.as_str() == "Annotated"
                                    && name(&m.value)? == "typing"
                                    && names.contains("typing") => {}
                            _ => return None,
                        }
                        for kw in &reference.arguments.keywords {
                            if !matches!(kw.arg.as_deref(), Some("label" | "archived"))
                                || !public(plain(&kw.value)?)
                            {
                                return None;
                            }
                        }
                        aliases.push(binding);
                    }
                    _ => return None,
                }
            }
            Stmt::FunctionDef(f) => {
                let draft = draft.as_mut()?;
                let [arg] = f.parameters.args.as_slice() else {
                    return None;
                };
                let parameter = arg.name().as_str();
                let function = f.name.as_str();
                if !public(function)
                    || !names.insert(function)
                    || !public(parameter)
                    || f.is_async
                    || !f.decorator_list.is_empty()
                    || f.type_params.is_some()
                    || f.parameters.len() != 1
                    || arg.default.is_some()
                    || name(arg.parameter.annotation()?)? != draft.record
                    || f.returns
                        .as_deref()
                        .is_some_and(|ty| name(ty) != Some("int"))
                {
                    return None;
                }
                let [Stmt::Return(ret)] = f.body.as_slice() else {
                    return None;
                };
                let Expr::Attribute(read) = ret.value.as_deref()? else {
                    return None;
                };
                if name(&read.value)? != parameter
                    || read.attr.as_str() != draft.field
                    || draft.forms.len() >= 16
                {
                    return None;
                }
                draft.forms.push((function, parameter));
            }
            _ => return None,
        }
    }
    let draft = draft?;
    (!stored.contains(draft.record) && !draft.forms.is_empty()).then_some((draft, databases))
}

// Carry the same declared filenames through the transaction and its inverses.
pub(crate) fn databases(path: &Path, text: &str) -> Option<BTreeSet<String>> {
    if text.len() > MODULE_LIMIT {
        return None;
    }
    let parsed = ruff_python_parser::parse_module(text).ok()?;
    inspect(path, &parsed.syntax().body, text).map(|(_, db)| db)
}

fn controls(path: &Path, text: &str, draft: &Draft, linked: bool) -> bool {
    let Ok(symbols) = hug_source::symbols_from_text(path, text) else {
        return false;
    };
    symbols.len() == draft.forms.len()
        && draft.forms.iter().all(|(function, param)| {
            symbols.iter().any(|s| {
                s.public
                    && !s.has_private_input
                    && s.authored_surfaces.is_empty()
                    && s.name == *function
                    && s.fields.iter().any(|f| {
                        f.name == format!("{param}.{}", draft.field)
                            && f.required
                            && f.reference == linked
                            && f.control.is_some()
                    })
            })
        })
}

fn candidates(path: &Path, text: &str) -> Option<(Range<usize>, Vec<Choice>)> {
    if text.len() > MODULE_LIMIT {
        return None;
    }
    let parsed = ruff_python_parser::parse_module(text).ok()?;
    let (draft, _) = inspect(path, &parsed.syntax().body, text)?;
    let before = modeling::describe(path, text).ok()?;
    let record = before.records.iter().find(|r| r.name == draft.record)?;
    let field = record.fields.iter().find(|f| f.name == draft.field)?;
    if field.kind != "int"
        || field.optional
        || field.relation.is_some()
        || !controls(path, text, &draft, false)
    {
        return None;
    }
    let mut uses = vec![format!("{}.{}", draft.record, draft.field)];
    uses.extend(
        draft
            .forms
            .iter()
            .map(|(f, p)| format!("{f}({p}.{})", draft.field)),
    );
    // Constant parse bound, regardless of the number of classes in a file.
    let mut options = vec![];
    for alias in &draft.aliases {
        let mut candidate = text.to_owned();
        candidate.replace_range(draft.span.clone(), alias);
        let after = modeling::describe(path, &candidate).ok()?;
        let relation = super::reference(&after, draft.record, draft.field)?;
        if !controls(path, &candidate, &draft, true) {
            return None;
        }
        options.push(Choice {
            record: draft.record.into(),
            field: draft.field.into(),
            alias: (*alias).into(),
            target: relation.target.clone()?,
            label: relation.label.clone()?,
            archived: relation.archived.clone(),
            uses: uses.clone(),
        });
    }
    Some((draft.span, options))
}

pub(crate) fn choices(path: &Path, text: &str) -> Vec<Choice> {
    candidates(path, text)
        .map(|(_, choices)| choices)
        .unwrap_or_default()
}

pub(crate) fn plan(
    path: &Path,
    text: &str,
    record: &str,
    field: &str,
    alias: &str,
) -> Result<Plan, String> {
    let (span, options) = candidates(path, text).ok_or(UNSUPPORTED)?;
    let selected = options
        .into_iter()
        .find(|c| c.record == record && c.field == field && c.alias == alias)
        .ok_or(UNSUPPORTED)?;
    let mut text = text.to_owned();
    text.replace_range(span, &selected.alias);
    Ok(Plan {
        text,
        uses: selected.uses,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    const SOURCE: &str = r#"from dataclasses import dataclass
from typing import Annotated
import hug

@dataclass
class Activity:
    title: str
    archived: bool = False

db = hug.store.sqlite("draft.sqlite3")
activities = db.collection("activities", Activity)
ActivityID = Annotated[int, hug.Reference(activities, label='title', archived="archived")]

@dataclass
class Draft:
    activity: int  # Keep this comment.

def choose(draft: Draft) -> int:
    return draft.activity
"#;
    fn path() -> &'static Path {
        Path::new("draft.py")
    }

    #[test]
    fn change_only_annotation_and_show_every_known_effect() {
        let text = format!("{SOURCE}\ndef select(item: Draft): return item.activity\n")
            .replace('\n', "\r\n");
        let options = choices(path(), &text);
        let [choice] = options.as_slice() else {
            panic!("{options:?}")
        };
        assert_eq!(choice.target, "Activity");
        assert_eq!(choice.label, "title");
        assert_eq!(choice.archived.as_deref(), Some("archived"));
        let edit = plan(path(), &text, "Draft", "activity", "ActivityID").unwrap();
        assert_eq!(
            edit.text,
            text.replace("activity: int", "activity: ActivityID")
        );
        assert_eq!(
            edit.uses,
            [
                "Draft.activity",
                "choose(draft.activity)",
                "select(item.activity)"
            ]
        );
        assert!(choices(path(), &edit.text).is_empty());
        assert!(plan(path(), &text, "Draft", "activity", "Unreviewed").is_err());
    }

    #[test]
    fn selected_file_cannot_shadow_its_imports_or_open_an_external_database() {
        for file in [
            "dataclasses.py",
            "Typing.py",
            "hug.py",
            "SQLITE3.py",
            "__init__.py",
            "pkg/draft.py",
        ] {
            let path = Path::new(file);
            assert!(choices(path, SOURCE).is_empty(), "{file}");
            assert!(plan(path, SOURCE, "Draft", "activity", "ActivityID").is_err());
        }
        for db in [
            "../journal.db",
            "/shared/journal.sqlite3",
            "tools.py",
            "seed",
            r"nested\\draft.sqlite",
            "other.ipynb",
        ] {
            let text = SOURCE.replace("draft.sqlite3", db);
            assert!(choices(path(), &text).is_empty(), "{db}");
        }
    }

    #[test]
    fn refuse_storage_indirection_or_effects_even_after_the_projection() {
        for extra in [
            "drafts = db.collection('drafts', Draft)",
            "other = Draft",
            "import os",
            "from hug import store",
            "from typing import Any",
            "def writer(draft: Draft): return other(draft)",
            "def hidden(x: 'Draft'): return x.activity",
            "def hidden(draft: Draft, *, _actor): return draft.activity",
            "def other(draft: Draft): return draft",
            "saved = choose",
            "choose = None",
            "del ActivityID",
            "raise RuntimeError",
        ] {
            let text = format!("{SOURCE}\n{extra}\n");
            assert!(choices(path(), &text).is_empty(), "{extra}");
            assert!(plan(path(), &text, "Draft", "activity", "ActivityID").is_err());
        }
    }

    #[test]
    fn refuse_defaults_actors_or_untrusted_targets() {
        for (old, new) in [
            ("activity: int", "activity: int = 7"),
            ("activity: int", "activity: int | None"),
            ("activity: int", "activity: bool"),
            ("title: str", "title: int"),
            ("draft: Draft", "draft: Draft = None"),
            ("def choose", "@hug.ui('/choose')\ndef choose"),
            ("label='title'", "label='archived'"),
            ("label='title'", "label='title', owner='title'"),
            ("ActivityID", "_ActivityID"),
            ("draft: Draft", "_actor: Draft"),
            ("title", "secret"),
            ("return draft.activity", "return store(draft.activity)"),
        ] {
            let text = SOURCE.replace(old, new);
            assert!(choices(path(), &text).is_empty(), "{new}");
        }
        assert!(choices(path(), &format!("{SOURCE}#{}", "x".repeat(32768))).is_empty());
    }
}
