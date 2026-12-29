//! Plan an exact edit of a reference label using only supplied Python source.
pub(crate) mod link;
use hug_source::modeling::{self, Description, Field};
use ruff_python_ast::{
    visitor::{self, Visitor},
    Expr, Stmt,
};
use std::{collections::BTreeSet, path::Path};

const REFERENCE: &str = "Choose an existing public reference with a verified local target.";
const LABEL: &str = "Choose another public, non-null text field on the referenced record.";
const LITERAL: &str = "Use a single plain quoted label. Review combined literals in Python.";
const SHARED: &str =
    "This alias has uses beyond verified public fields and parameters. Review them in Python.";

pub(crate) struct Plan {
    pub(crate) text: String,
    pub(crate) uses: Vec<String>,
}

fn reference<'a>(model: &'a Description, record: &str, field: &str) -> Option<&'a Field> {
    model
        .records
        .iter()
        .find(|r| r.name == record)?
        .fields
        .iter()
        .find(|f| f.name == field && f.relation == Some("reference"))
}

fn annotation<'a>(body: &'a [Stmt], record: &str, field: &str) -> Option<&'a Expr> {
    body.iter().find_map(|stmt| match stmt {
        Stmt::ClassDef(c) if c.name.as_str() == record => {
            c.body.iter().find_map(|stmt| match stmt {
                Stmt::AnnAssign(a) if matches!(&*a.target, Expr::Name(n) if n.id == field) => {
                    Some(a.annotation.as_ref())
                }
                _ => None,
            })
        }
        _ => None,
    })
}

// Every alias expression must be the definition or a reviewed annotation.
// Refuse indirect uses, including strings that could be forward references.
struct Audit<'a> {
    name: &'a str,
    known: BTreeSet<usize>,
    unknown: bool,
}
impl<'a> Visitor<'a> for Audit<'_> {
    fn visit_expr(&mut self, expr: &'a Expr) {
        match expr {
            Expr::Name(n) if n.id == self.name => {
                self.unknown |= !self.known.remove(&n.range.start().to_usize())
            }
            Expr::StringLiteral(s)
                if s.value
                    .to_str()
                    .split(|c: char| c != '_' && !c.is_alphanumeric())
                    .any(|word| word == self.name) =>
            {
                self.unknown = true
            }
            _ => (),
        }
        visitor::walk_expr(self, expr);
    }
}

fn expand<'a>(
    path: &Path,
    text: &str,
    body: &'a [Stmt],
    model: &Description,
    alias: &str,
    affected: &mut BTreeSet<(String, String)>,
) -> Result<(&'a Expr, Vec<String>), String> {
    let symbols = hug_source::symbols_from_text(path, text).map_err(|_| SHARED)?;
    let mut audit = Audit {
        name: alias,
        known: BTreeSet::new(),
        unknown: false,
    };
    let mut definition = None;
    let mut uses = vec![];
    for stmt in body {
        match stmt {
            Stmt::Assign(a) => {
                if let [Expr::Name(n)] = a.targets.as_slice() {
                    if n.id == alias {
                        audit.known.insert(n.range.start().to_usize());
                        definition = Some(a.value.as_ref());
                    }
                }
            }
            Stmt::ClassDef(c) => {
                for member in &c.body {
                    let Stmt::AnnAssign(a) = member else { continue };
                    let (Expr::Name(field), Expr::Name(n)) =
                        (a.target.as_ref(), a.annotation.as_ref())
                    else {
                        continue;
                    };
                    if n.id != alias {
                        continue;
                    }
                    reference(model, &c.name, &field.id).ok_or(SHARED)?;
                    audit.known.insert(n.range.start().to_usize());
                    affected.insert((c.name.to_string(), field.id.to_string()));
                    uses.push(format!("{}.{}", c.name, field.id));
                }
            }
            Stmt::FunctionDef(f) => {
                for arg in f.parameters.iter_non_variadic_params() {
                    let Some(Expr::Name(n)) = arg.parameter.annotation() else {
                        continue;
                    };
                    if n.id != alias {
                        continue;
                    }
                    let name = arg.name().as_str();
                    if hug_source::hide_default(name)
                        || hug_source::hide_default(&f.name)
                        || !symbols.iter().any(|s| {
                            s.public
                                && s.name == f.name.as_str()
                                && s.fields.iter().any(|a| a.reference && a.name == name)
                        })
                    {
                        return Err(SHARED.into());
                    }
                    audit.known.insert(n.range.start().to_usize());
                    uses.push(format!("{}({name})", f.name));
                }
            }
            _ => (),
        }
    }
    audit.visit_body(body);
    if audit.unknown || !audit.known.is_empty() {
        return Err(SHARED.into());
    }
    Ok((definition.ok_or(REFERENCE)?, uses))
}

fn literal(expr: &Expr) -> Option<std::ops::Range<usize>> {
    let Expr::Subscript(s) = expr else {
        return None;
    };
    let Expr::Tuple(items) = &*s.slice else {
        return None;
    };
    let [_, Expr::Call(call)] = items.elts.as_slice() else {
        return None;
    };
    let Expr::StringLiteral(s) = &call.arguments.find_keyword("label")?.value else {
        return None;
    };
    Some(s.range.to_std_range())
}

pub(crate) fn plan(
    path: &Path,
    text: &str,
    record: &str,
    field: &str,
    label: &str,
) -> Result<Plan, String> {
    let mut expected = modeling::describe(path, text)?;
    let selected = reference(&expected, record, field).ok_or(REFERENCE)?;
    let old = selected.label.as_deref().ok_or(REFERENCE)?;
    if old == label
        || !expected.records.iter().any(|r| {
            Some(&r.name) == selected.target.as_ref()
                && r.fields
                    .iter()
                    .any(|f| f.name == label && f.kind == "str" && !f.optional)
        })
    {
        return Err(LABEL.into());
    }
    let parsed = ruff_python_parser::parse_module(text).map_err(|_| REFERENCE)?;
    let body = &parsed.syntax().body;
    let mut affected = BTreeSet::new();
    let (expr, uses) = match annotation(body, record, field).ok_or(REFERENCE)? {
        Expr::Name(n) => expand(path, text, body, &expected, &n.id, &mut affected)?,
        direct => {
            affected.insert((record.to_owned(), field.to_owned()));
            (direct, vec![format!("{record}.{field}")])
        }
    };
    let range = literal(expr).ok_or(LITERAL)?;
    let raw = text.get(range.clone()).ok_or(LITERAL)?;
    if raw != format!("'{old}'") && raw != format!("\"{old}\"") {
        return Err(LITERAL.into());
    }
    let mut updated = text.to_owned();
    updated.replace_range(range.start + 1..range.end - 1, label);
    for r in &mut expected.records {
        for f in &mut r.fields {
            if affected.contains(&(r.name.clone(), f.name.clone())) {
                f.label = Some(label.to_owned());
            }
        }
    }
    let actual = modeling::describe(path, &updated)?;
    let description = |d| serde_json::to_value(d).map_err(|_| REFERENCE);
    if description(actual)? != description(expected)? {
        return Err(REFERENCE.into());
    }
    Ok(Plan {
        text: updated,
        uses,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const JOURNAL: &str = r#"from dataclasses import dataclass
from typing import Annotated
import hug
from hug import sync

@dataclass
class Activity:
    title: str
    nickname: str
    archived: bool = False
    optional: str | None = None

db = hug.store.sqlite("workshop.sqlite3")
activities = db.collection("activities", Activity)
# Café
ActivityID = Annotated[
    int, hug.Reference(activities, label="title", archived="archived")
]

@dataclass
class Event:
    activity: ActivityID

events = db.collection("events", Event)
model = sync.model(activities, events)

def record(activity: ActivityID):
    return events.add(Event(activity))
"#;

    fn change(text: &str, label: &str) -> Result<Plan, String> {
        plan(Path::new("file.py"), text, "Event", "activity", label)
    }

    #[test]
    fn one_shared_alias_reaches_public_fields_and_forms_only() {
        let text = JOURNAL
            .replace(
                "    activity: ActivityID",
                "    activity: ActivityID\n    partner: ActivityID",
            )
            .replace('\n', "\r\n");
        let output = change(&text, "nickname").unwrap();
        assert_eq!(
            output.uses,
            ["Event.activity", "Event.partner", "record(activity)"]
        );
        assert_eq!(
            output.text,
            text.replace("label=\"title\"", "label=\"nickname\"")
        );
        assert_eq!(change(&output.text, "title").unwrap().text, text);
    }

    #[test]
    fn inline_reference_edit_preserves_quotes_comments_and_independent_alias() {
        let text = JOURNAL.replace(
            "    activity: ActivityID",
            "    activity: Annotated[int, hug.Reference(activities, label='title')]  # keep",
        );
        let output = change(&text, "nickname").unwrap();
        assert_eq!(output.uses, ["Event.activity"]);
        assert_eq!(output.text, text.replace("'title'", "'nickname'"));
    }

    #[test]
    fn refuse_opaque_shared_uses_and_unverified_targets() {
        let hidden = JOURNAL.replace(
            "    nickname: str",
            "    nickname: str\n    _private: str\n    password: str",
        );
        for label in [
            "", "title", "optional", "archived", "_private", "password", "person", "x')",
        ] {
            assert!(change(&hidden, label).is_err(), "{label}");
        }
        for extra in [
            "copy = ActivityID",
            "def _private(a: ActivityID): pass",
            "def attempt(a: 'ActivityID'): pass",
            "def callback() -> ActivityID: ...",
            "ActivityID = int",
        ] {
            assert!(
                change(&format!("{JOURNAL}{extra}\n"), "nickname").is_err(),
                "{extra}"
            );
        }
        for old in [
            "'ti' 'tle'",
            "'ti' # hidden\n    'tle'",
            "derived",
            "r'title'",
            "'ti\\x74le'",
        ] {
            assert!(
                change(&JOURNAL.replace("\"title\"", old), "nickname").is_err(),
                "{old}"
            );
        }
        assert!(change(
            &JOURNAL.replace("activities, label", "unknown, label"),
            "nickname"
        )
        .is_err());
    }
}
