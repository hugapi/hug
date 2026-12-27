//! Local storage declarations, independent of form eligibility. Never read
//! a database name, infer a store from a method name or run a factory.
use super::record_types::imported;
use crate::parse::{
    aliases, bindings::Names, exports::Exports, hide_default, nullable_member, records, reference,
    typing_name,
};
use ruff_python_ast::{Expr, ExprCall, Stmt};
use ruff_text_size::{Ranged, TextRange};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Serialize)]
pub struct StorageField {
    pub record: String,
    pub name: String,
    pub kind: String,
    pub nullable: bool,
    pub init_false: bool,
}

fn store(call: &ExprCall) -> bool {
    matches!(&*call.func, Expr::Attribute(a) if matches!(a.attr.as_str(),"sqlite"|"memory")
        && matches!(&*a.value, Expr::Attribute(s) if s.attr.as_str() == "store"
            && matches!(&*s.value, Expr::Name(n) if n.id=="hug")))
}

// Dataclass pseudo-fields do not become part of a stored record.
fn pseudo_field(ty: &Expr) -> bool {
    let base = match ty {
        Expr::Subscript(s) => s.value.as_ref(),
        other => other,
    };
    let name = match base {
        Expr::Name(n) => n.id.as_str(),
        Expr::Attribute(a) => a.attr.as_str(),
        _ => return false,
    };
    matches!(name, "ClassVar" | "InitVar" | "KW_ONLY")
}

fn init_false(default: Option<&Expr>) -> bool {
    let Some(Expr::Call(call)) = default else {
        return false;
    };
    matches!(&*call.func, Expr::Name(f) if f.id == "field")
        && matches!(call.arguments.find_keyword("init").map(|kw| &kw.value),
            Some(Expr::BooleanLiteral(b)) if !b.value)
}

pub(in crate::parse) fn collect<'a>(
    body: &'a [Stmt],
    exports: &Exports,
    hints: &aliases::Aliases<'a>,
    names: &Names,
    mut issue: impl FnMut(&'static str, TextRange, TextRange, &'static str),
) -> Vec<StorageField> {
    let Some(hug) = hints.hug else { return vec![] };
    if !names.unique("dataclass") || !imported(body, Some("dataclasses"), "dataclass") {
        return vec![];
    }
    let field = names.unique("field") && imported(body, Some("dataclasses"), "field");
    let temporal: BTreeSet<_> = ["time", "date", "datetime"]
        .into_iter()
        .filter(|t| names.unique(t) && imported(body, Some("datetime"), t))
        .collect();
    let optional: BTreeSet<_> = ["Union", "Optional"]
        .into_iter()
        .filter(|t| names.unique(t) && imported(body, Some("typing"), t))
        .collect();
    let typing = names.unique("typing") && imported(body, None, "typing");
    let mut classes = BTreeMap::new();
    let mut stores = BTreeSet::new();
    let mut pending = vec![];
    for stmt in body {
        let (target, value) = match stmt {
            Stmt::ClassDef(c)
                if exports.public_class(c)
                    && records::plain(c)
                    && names.unique(&c.name)
                    && !hide_default(&c.name) =>
            {
                classes.insert(c.name.as_str(), c);
                continue;
            }
            Stmt::Assign(a) if a.targets.len() == 1 => (Some(&a.targets[0]), &*a.value),
            Stmt::AnnAssign(a) if a.value.is_some() => {
                (Some(&*a.target), a.value.as_deref().unwrap())
            }
            Stmt::Expr(a) => (None, &*a.value),
            _ => continue,
        };
        let Expr::Call(call) = value else { continue };
        if call.start() < hug {
            continue;
        }
        if store(call) {
            if let Some(Expr::Name(n)) = target {
                if names.unique(&n.id) {
                    stores.insert(n.id.as_str());
                }
            }
            continue;
        }
        let Expr::Attribute(attr) = &*call.func else {
            continue;
        };
        if attr.attr.as_str() != "collection"
            || !match &*attr.value {
                Expr::Call(db) => store(db),
                Expr::Name(n) => stores.contains(n.id.as_str()),
                _ => false,
            }
        {
            continue;
        }
        if let Some(Expr::Name(root)) = call.arguments.find_argument_value("record", 1) {
            if let Some(c) = classes.get(root.id.as_str()) {
                pending.push((*c, 1, false, root.range()));
            }
        }
    }

    // Visit a class at most once per depth and role, even for a branching
    // recursive graph. Report each declaration once across collections.
    let mut seen = BTreeSet::new();
    let mut shown = BTreeSet::new();
    let mut findings = BTreeSet::new();
    let mut fields = vec![];
    // A large class name is repeated for every field in the report.
    let mut budget = 4 * 1024 * 1024usize;
    pending.reverse();
    while let Some((class, depth, row, root)) = pending.pop() {
        if !seen.insert((class.start(), depth, row)) {
            continue;
        }
        let show = shown.insert(class.start());
        for stmt in &class.body {
            let Stmt::AnnAssign(a) = stmt else { continue };
            let Expr::Name(n) = &*a.target else { continue };
            if n.id.starts_with('_') || hide_default(&n.id) || pseudo_field(&a.annotation) {
                continue;
            }
            let mut warn = |code, help| {
                if findings.insert(a.start()) {
                    issue(code, a.annotation.range(), root, help)
                }
            };
            let nullable = nullable_member(&a.annotation).filter(|_| match &*a.annotation {
                Expr::Subscript(s) => match &*s.value {
                    Expr::Name(n) => optional.contains(n.id.as_str()),
                    _ => typing,
                },
                _ => true,
            });
            let hint = nullable.unwrap_or(&a.annotation);
            let is_list = |e: &Expr| {
                names.unbound("list")
                    && matches!(e,
                Expr::Subscript(s) if matches!(&*s.value,Expr::Name(l) if l.id == "list"))
            };
            let list = is_list(hint);
            let item = match hint {
                Expr::Subscript(s) if list => &*s.slice,
                _ => hint,
            };
            let child = match item {
                Expr::Name(c) => classes.get(c.id.as_str()),
                _ => None,
            };
            let link = reference(hint, hints);
            if row && (list || child.is_some()) {
                warn("HUG-STORE-001","Keep only scalar fields in each repeated record. Move nested records and lists to the containing record.");
            } else if let Some(child) = child {
                if depth == 4 {
                    warn("HUG-STORE-002","Use at most four dataclass levels including the collection record. Break recursive links with a scalar identifier.");
                } else {
                    pending.push((*child, depth + 1, list, root));
                }
            } else if list
                && (is_list(item)
                    || matches!(item,Expr::Name(t) if matches!(t.id.as_str(),"int"|"float"|"bool"|"bytes"|"dict"|"list") && names.unbound(&t.id)))
            {
                warn("HUG-STORE-003","Store list[str] or list[Record]. For numbers, put each value in a dataclass field with its own type.");
            } else if link && depth > 1 {
                warn("HUG-STORE-004","Move hug.Reference to the collection record. Embedded values cannot own references.");
            }
            if !show {
                continue;
            }
            let kind = if let Some(c) = child {
                c.name.as_str()
            } else if link {
                "reference"
            } else {
                match item {
                    Expr::Name(t)
                        if matches!(t.id.as_str(), "int" | "float" | "str" | "bool")
                            && names.unbound(&t.id) =>
                    {
                        t.id.as_str()
                    }
                    Expr::Name(t) if temporal.contains(t.id.as_str()) => t.id.as_str(),
                    Expr::Subscript(s) if typing_name(&s.value) == Some("Annotated") => "annotated",
                    Expr::Subscript(s) if typing_name(&s.value) == Some("Literal") => "choice",
                    _ => "unresolved",
                }
            };
            let cost = class.name.len() + n.id.len() + kind.len() + 64;
            if let Some(left) = budget.checked_sub(cost) {
                budget = left;
            } else {
                // Continue checking the graph without returning a truncated field set.
                budget = 0;
                fields.clear();
                continue;
            }
            fields.push(StorageField {
                record: class.name.to_string(),
                name: n.id.to_string(),
                kind: if list {
                    format!("list[{kind}]")
                } else {
                    kind.to_owned()
                },
                nullable: nullable.is_some(),
                init_false: field && init_false(a.value.as_deref()),
            });
        }
    }
    fields
}
