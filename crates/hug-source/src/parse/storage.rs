//! Static storage declarations for studio. This is evidence of direct calls,
//! never a grant to connect, a guarantee of execution or a full effect list.
use super::{bindings::Names, exports, hide_default, layouts::BindingChanges, records};
use ruff_python_ast::{
    visitor::{self, Visitor},
    Expr, ExprCall, Stmt,
};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

// A long public function name can occur once per collection and method.
// Bound amplification before cloning the name and decline a partial result.
const EVIDENCE_BUDGET: usize = 4 * 1024 * 1024;
const TOO_LARGE: &str = "Storage evidence exceeds the inspection limit.";

#[derive(Debug, Serialize)]
pub struct Collection {
    pub provider: String,
    pub model: String,
    pub operations: Vec<Operation>,
}

#[derive(Debug, Serialize)]
pub struct Operation {
    pub function: String,
    pub method: String,
    pub effect: String,
}

#[derive(Default)]
struct Imports {
    hug: bool,
    store: bool,
    sync: bool,
    dataclass: bool,
}

impl Imports {
    fn factory(&self, call: &ExprCall) -> Option<&'static str> {
        let Expr::Attribute(attr) = &*call.func else {
            return None;
        };
        let module = match &*attr.value {
            Expr::Name(n) if n.id == "store" && self.store => "store",
            Expr::Name(n) if n.id == "sync" && self.sync => "sync",
            Expr::Attribute(a)
                if self.hug && matches!(&*a.value,Expr::Name(n) if n.id == "hug") =>
            {
                a.attr.as_str()
            }
            _ => return None,
        };
        match (module, attr.attr.as_str()) {
            ("store", "sqlite") => Some("sqlite"),
            ("sync", "sqlite") => Some("sync_sqlite"),
            ("sync", "dynamodb") => Some("dynamodb"),
            ("sync", "replica") => Some("replica"),
            _ => None,
        }
    }
}

/// Describe one immutable module revision, in declaration order. Ignore
/// unsupported bindings instead of evaluating Python. Never forward parser
/// diagnostics or user-supplied factory arguments to the client.
pub fn describe(text: &str) -> Result<Vec<Collection>, String> {
    let parsed = ruff_python_parser::parse_module(text)
        .map_err(|_| "Check the Python syntax before inspecting storage.")?;
    let body = &parsed.syntax().body;
    let names = Names::collect(body);
    let Ok(exports) = exports::read(body) else {
        return Ok(vec![]);
    };
    operations(
        body,
        &names,
        &exports,
        declarations(body, &names, &exports)?,
    )
}

pub(super) fn linked_operations<'a>(
    body: &'a [Stmt],
    names: &Names<'a>,
    exports: &exports::Exports<'a>,
    bindings: Vec<(&'a str, &'a str)>,
) -> Result<Vec<Collection>, String> {
    let mut facts = Declarations {
        budget: EVIDENCE_BUDGET,
        ..Declarations::default()
    };
    for (binding, model) in bindings {
        facts.budget = facts
            .budget
            .checked_sub(model.len() + 100)
            .ok_or(TOO_LARGE)?;
        facts.bindings.insert(binding, facts.collections.len());
        facts.collections.push(Collection {
            provider: "linked_replica".into(),
            model: model.into(),
            operations: vec![],
        });
    }
    operations(body, names, exports, facts)
}

fn operations<'a>(
    body: &'a [Stmt],
    names: &Names<'a>,
    exports: &exports::Exports<'a>,
    facts: Declarations<'a>,
) -> Result<Vec<Collection>, String> {
    let Declarations {
        mut collections,
        bindings,
        mut budget,
    } = facts;
    if bindings.is_empty() {
        return Ok(vec![]);
    }
    for stmt in body {
        let Stmt::FunctionDef(f) = stmt else { continue };
        let name = f.name.as_str();
        if !exports.includes(name)
            || !exports.remains_function(name)
            || hide_default(name)
            || !names.unique(name)
        {
            continue;
        }
        let mut calls = Calls {
            bindings: &bindings,
            seen: BTreeSet::new(),
            function: name,
            collections: &mut collections,
            budget: Some(budget),
        };
        calls.visit_body(&f.body);
        budget = calls.budget.ok_or(TOO_LARGE)?;
    }
    Ok(collections)
}

/// Only the static source inspector needs the local binding names.
#[derive(Default)]
pub(super) struct Declarations<'a> {
    pub(super) collections: Vec<Collection>,
    pub(super) bindings: BTreeMap<&'a str, usize>,
    budget: usize,
}

pub(super) fn declarations<'a>(
    body: &'a [Stmt],
    names: &Names<'a>,
    exports: &exports::Exports<'a>,
) -> Result<Declarations<'a>, String> {
    if names.dynamic {
        return Ok(Declarations::default());
    }
    let mut budget = EVIDENCE_BUDGET;
    let mut imports = Imports::default();
    let mut models = BTreeSet::new();
    let mut stores = BTreeMap::new();
    let mut collections = Vec::new();
    let mut bindings = BTreeMap::new();

    for stmt in body {
        let (target, value) = match stmt {
            Stmt::Import(i) => {
                imports.hug |= names.unique("hug")
                    && i.names
                        .iter()
                        .any(|a| a.asname.is_none() && a.name.as_str() == "hug");
                continue;
            }
            Stmt::ImportFrom(i) if i.level == 0 => {
                for a in &i.names {
                    if a.asname.is_some() || !names.unique(&a.name) {
                        continue;
                    }
                    match (i.module.as_deref(), a.name.as_str()) {
                        (Some("hug"), "store") => imports.store = true,
                        (Some("hug"), "sync") => imports.sync = true,
                        (Some("dataclasses"), "dataclass") => imports.dataclass = true,
                        _ => {}
                    }
                }
                continue;
            }
            Stmt::ClassDef(c)
                if imports.dataclass
                    && names.unique(&c.name)
                    && exports.public_class(c)
                    && !hide_default(&c.name)
                    && records::plain(c) =>
            {
                models.insert(c.name.as_str());
                continue;
            }
            Stmt::Assign(a) if a.targets.len() == 1 => (&a.targets[0], &*a.value),
            Stmt::AnnAssign(a) if a.value.is_some() => (&*a.target, a.value.as_deref().unwrap()),
            _ => continue,
        };
        let (Expr::Name(target), Expr::Call(call)) = (target, value) else {
            continue;
        };
        if !names.unique(&target.id) {
            continue;
        }
        let target = target.id.as_str();
        let (provider, index) = match imports.factory(call) {
            Some("replica") => ("replica", 2),
            Some(provider) => {
                stores.insert(target, provider);
                continue;
            }
            None => {
                let Expr::Attribute(a) = &*call.func else {
                    continue;
                };
                if a.attr.as_str() != "collection" {
                    continue;
                }
                let provider = match &*a.value {
                    Expr::Call(factory) => imports.factory(factory).filter(|p| *p != "replica"),
                    Expr::Name(store) => stores.get(store.id.as_str()).copied(),
                    _ => None,
                };
                let Some(provider) = provider else { continue };
                (provider, 1)
            }
        };
        let args = &call.arguments;
        if args.args.iter().any(|a| matches!(a, Expr::Starred(_)))
            || args.keywords.iter().any(|kw| kw.arg.is_none())
            || (args.args.len() > index && args.find_keyword("record").is_some())
        {
            continue;
        }
        let Some(Expr::Name(model)) = args.find_argument_value("record", index) else {
            continue;
        };
        if !models.contains(model.id.as_str()) {
            continue;
        }
        budget = budget.checked_sub(model.id.len() + 100).ok_or(TOO_LARGE)?;
        bindings.insert(target, collections.len());
        collections.push(Collection {
            provider: provider.into(),
            model: model.id.to_string(),
            operations: vec![],
        });
    }
    if bindings.is_empty()
        || !BindingChanges::stable(
            body,
            bindings
                .keys()
                .chain(stores.keys())
                .copied()
                .chain(["store", "sync"]),
        )
    {
        return Ok(Declarations::default());
    }

    Ok(Declarations {
        collections,
        bindings,
        budget,
    })
}

struct Calls<'a> {
    bindings: &'a BTreeMap<&'a str, usize>,
    seen: BTreeSet<(usize, &'static str)>,
    function: &'a str,
    collections: &'a mut [Collection],
    budget: Option<usize>,
}

impl<'a> Visitor<'a> for Calls<'_> {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        if !matches!(stmt, Stmt::ClassDef(_) | Stmt::FunctionDef(_)) {
            visitor::walk_stmt(self, stmt);
        }
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        if matches!(expr, Expr::Lambda(_)) {
            return;
        }
        if let Some((target, method)) = direct_call(expr) {
            if let Some(&index) = self.bindings.get(target) {
                self.record(index, method);
            }
        }
        visitor::walk_expr(self, expr);
    }
}

fn direct_call(expr: &Expr) -> Option<(&str, &str)> {
    let Expr::Call(call) = expr else { return None };
    let Expr::Attribute(a) = &*call.func else {
        return None;
    };
    let Expr::Name(name) = &*a.value else {
        return None;
    };
    Some((name.id.as_str(), a.attr.as_str()))
}

impl Calls<'_> {
    fn record(&mut self, index: usize, method: &str) {
        // Never serialize unrecognized names or values from user expressions.
        let collection = &mut self.collections[index];
        let (method, effect) = match (collection.provider.as_str(), method) {
            ("sqlite" | "replica" | "linked_replica", "add") => ("add", "write"),
            ("sqlite" | "replica" | "linked_replica", "update") => ("update", "write"),
            ("sqlite" | "replica" | "linked_replica", "snapshots") => ("snapshots", "read"),
            ("sqlite", "delete") => ("delete", "write"),
            ("sqlite", "get") => ("get", "read"),
            ("sqlite" | "linked_replica", "get_many") => ("get_many", "read"),
            ("sqlite", "recent") => ("recent", "read"),
            ("replica", "operations") => ("operations", "read"),
            ("replica", "sync") => ("sync", "sync"),
            ("sync_sqlite" | "dynamodb", "set_members") => ("set_members", "write"),
            ("sync_sqlite" | "dynamodb", "connect") => ("connect", "unknown"),
            _ => ("unknown", "unknown"),
        };
        if self.seen.insert((index, method)) {
            self.budget = self
                .budget
                .and_then(|left| left.checked_sub(self.function.len() + 100));
            if self.budget.is_none() {
                return;
            }
            collection.operations.push(Operation {
                function: self.function.to_owned(),
                method: method.into(),
                effect: effect.into(),
            });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const HEADER: &str =
        "from dataclasses import dataclass\n@dataclass\nclass Activity:\n    title: str\n";
    const SQLITE: &str =
        "import hug\n_items = hug.store.sqlite('do_not_copy').collection('hidden',Activity)\n";

    fn facts(text: &str) -> Vec<Collection> {
        describe(&format!("{HEADER}{text}")).unwrap()
    }

    fn calls(collection: &Collection) -> Vec<(&str, &str, &str)> {
        collection
            .operations
            .iter()
            .map(|o| (o.function.as_str(), o.method.as_str(), o.effect.as_str()))
            .collect()
    }

    #[test]
    fn generated_and_handwritten_sqlite_are_static_source_only() {
        for import in [
            SQLITE.to_string(),
            SQLITE
                .replace("import hug", "from hug import store")
                .replace("hug.store", "store"),
        ] {
            let items = facts(&format!(
                r#"{import}
raise RuntimeError("do not import")
def record(title: str): return _items.add(Activity(title))
def correct(entry, revision, title):
    try:
        _items.get(entry)
        _items.update(entry, revision, title=title)
    except Exception:
        _items.get(entry)
def recent() -> list[Activity]:
    return [row.record for row in _items.snapshots(limit=10).items]
def read(): return list(_items.recent().items)
"#
            ));
            assert_eq!(items.len(), 1);
            assert_eq!(items[0].provider, "sqlite");
            assert_eq!(items[0].model, "Activity");
            assert_eq!(
                calls(&items[0]),
                [
                    ("record", "add", "write"),
                    ("correct", "get", "read"),
                    ("correct", "update", "write"),
                    ("recent", "snapshots", "read"),
                    ("read", "recent", "read")
                ]
            );
            let json = serde_json::to_string(&items).unwrap();
            for value in ["_items", "do_not_copy", "hidden", "title", "do not import"] {
                assert!(!json.contains(value));
            }
        }
    }

    #[test]
    fn separate_collections_on_a_bound_store_remain_distinct() {
        let items = facts(
            r#"import hug
db = hug.store.sqlite(location())
projects = db.collection("projects", Activity)
sessions = db.collection(name="other", record=Activity)
def recent():
    page = sessions.snapshots()
    return projects.get_many(item.record.title for item in page.items)
"#,
        );
        assert_eq!(items.len(), 2);
        assert_eq!(calls(&items[0]), [("recent", "get_many", "read")]);
        assert_eq!(calls(&items[1]), [("recent", "snapshots", "read")]);
    }

    #[test]
    fn authority_and_replica_have_distinct_evidence_and_no_argument_values() {
        let items = facts(
            r#"from hug import sync
import hug
a = sync.dynamodb(client_hidden, "hidden_table").collection("hidden_name", Activity)
b = sync.sqlite("hidden_local").collection("hidden_name", Activity)
c = hug.sync.replica(hidden_path,"hidden_name", Activity, household=hidden_home, subject="hidden_user")
def send(verified): return a.connect(verified)
def membership(): b.set_members(hidden_home, hidden_list)
def capture(event): c.add(event)
def refresh():
    c.sync(send)
    return c.snapshots(), c.operations()
def unrecognized(): c.hidden_method()
"#,
        );
        assert_eq!(items.len(), 3);
        assert_eq!(items[0].provider, "dynamodb");
        assert_eq!(items[1].provider, "sync_sqlite");
        assert_eq!(items[2].provider, "replica");
        assert_eq!(calls(&items[0]), [("send", "connect", "unknown")]);
        assert_eq!(calls(&items[1]), [("membership", "set_members", "write")]);
        assert_eq!(
            calls(&items[2]),
            [
                ("capture", "add", "write"),
                ("refresh", "sync", "sync"),
                ("refresh", "snapshots", "read"),
                ("refresh", "operations", "read"),
                ("unrecognized", "unknown", "unknown")
            ]
        );
        assert!(!serde_json::to_string(&items).unwrap().contains("hidden"));
    }

    #[test]
    fn arbitrary_or_ambiguous_sources_give_no_evidence() {
        for change in [
            SQLITE.replace("import hug", "import other as hug"),
            SQLITE.replace("import hug", "from . import hug"),
            SQLITE.replace("hug.store", "hug.unknown"),
            SQLITE.replace("Activity", "*xs"),
            SQLITE.replace("Activity", "factory()"),
            format!("{SQLITE}from other import *"),
            format!("{SQLITE}__all__ = ['record']\ndef record(): _items.add()"),
            format!("{SQLITE}def record(_items): _items.get(0)"),
            format!("{SQLITE}_items = replacement"),
            format!("{SQLITE}alias = _items\nalias.add = replacement"),
            format!("{SQLITE}exec('')"),
        ] {
            assert!(facts(&change).is_empty(), "{change}");
        }
        assert!(!describe("def private_example(")
            .unwrap_err()
            .contains("private_example"));
    }

    #[test]
    fn declines_oversized_evidence_before_amplifying_names() {
        let mut code = format!("{HEADER}import hug\n");
        for i in 0..100 {
            code.push_str(&format!(
                "db{i} = hug.store.sqlite(path).collection(name,Activity)\n"
            ));
        }
        code.push_str(&format!("def {}():\n", "a".repeat(45000)));
        for i in 0..100 {
            code.push_str(&format!("    db{i}.get(3)\n"));
        }
        assert_eq!(describe(&code).unwrap_err(), TOO_LARGE);
    }

    #[test]
    fn no_private_hidden_or_nested_calls() {
        let items = facts(&format!(
            "{SQLITE}{}",
            r#"
__all__ = ['Activity', 'public', 'secret_token']
def secret_token(): _items.get(1)
def unlisted(): _items.get(2)
def _private(): _items.get(3)
def public():
    def other(): _items.get(4)
    return lambda: _items.get(5)
"#
        ));
        assert_eq!(items.len(), 1);
        assert!(items[0].operations.is_empty());
    }
}
