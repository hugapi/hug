//! Describe declared rows independently of input construction. A private
//! required field is valid storage, even when a form cannot build the record.
use super::{bindings::Names, exports::Exports, records::plain, redaction};
use crate::OutputField;
use ruff_python_ast::{Expr, Stmt, StmtClassDef};
use ruff_text_size::{Ranged, TextSize};
use std::collections::{BTreeMap, BTreeSet};

pub(super) type Outputs = BTreeMap<TextSize, (String, Vec<OutputField>)>;

fn fields(class: &StmtClassDef, names: &Names, timestamp: bool) -> Option<Vec<OutputField>> {
    let mut result = Vec::new();
    let mut seen = BTreeSet::new();
    for (i, stmt) in class.body.iter().enumerate() {
        if i == 0
            && matches!(stmt, Stmt::Expr(e) if matches!(e.value.as_ref(), Expr::StringLiteral(_)))
        {
            continue;
        }
        let Stmt::AnnAssign(a) = stmt else {
            return None;
        };
        let Expr::Name(id) = a.target.as_ref() else {
            return None;
        };
        let name = id.id.as_str();
        if !a.simple || a.value.is_some() || !seen.insert(name) || seen.len() > 512 {
            return None;
        }
        let Expr::Name(ty) = a.annotation.as_ref() else {
            return None;
        };
        let kind = ty.id.as_str();
        match kind {
            "int" | "float" | "str" | "bool" if names.unbound(kind) => (),
            "datetime" if timestamp && names.unique(kind) => (),
            _ => return None,
        }
        if !name.starts_with('_') {
            result.push(OutputField {
                name: name.into(),
                kind: kind.into(),
            });
        }
    }
    Some(result)
}

pub(super) fn collect<'a>(
    body: &'a [Stmt],
    exports: &Exports<'_>,
    bindings: &mut Option<Names<'a>>,
) -> Outputs {
    let mut rows = BTreeMap::new();
    let mut outputs = Outputs::new();
    let (mut dataclass, mut timestamp, mut hug) = (false, false, false);
    let mut budget = 4 * 1024 * 1024usize;
    for stmt in body {
        match stmt {
            Stmt::ImportFrom(i) if i.level == 0 => {
                let imported = |name: &str| {
                    i.names
                        .iter()
                        .any(|a| a.name.as_str() == name && a.asname.is_none())
                };
                dataclass |= i.module.as_deref() == Some("dataclasses") && imported("dataclass");
                timestamp |= i.module.as_deref() == Some("datetime") && imported("datetime");
            }
            Stmt::Import(i) => {
                hug |= i
                    .names
                    .iter()
                    .any(|a| a.name.as_str() == "hug" && a.asname.is_none())
            }
            Stmt::ClassDef(c) if dataclass && plain(c) => {
                let names = bindings.get_or_insert_with(|| Names::collect(body));
                let name = c.name.as_str();
                if !names.dynamic
                    && names.unique("dataclass")
                    && names.unique(name)
                    && exports.includes(name)
                    && !redaction(name).1
                    && super::simple_type(name).is_none()
                {
                    if let Some(row) = fields(c, names, timestamp) {
                        let cost = row.iter().map(|f| 128 + f.name.len()).sum::<usize>()
                            + name.len()
                            + 128;
                        rows.insert(name, (row, cost));
                    }
                }
            }
            Stmt::FunctionDef(f) if !rows.is_empty() => {
                let Some(ret) = f.returns.as_deref() else {
                    continue;
                };
                let names = bindings.as_ref().unwrap();
                let (item, wrapper) = match ret {
                    Expr::Subscript(s) => match s.value.as_ref() {
                        Expr::Name(n) if n.id == "list" && names.unbound("list") => {
                            (s.slice.as_ref(), "list")
                        }
                        Expr::Attribute(a)
                            if hug
                                && names.unique("hug")
                                && a.attr.as_str() == "Page"
                                && matches!(a.value.as_ref(),Expr::Name(n) if n.id=="hug") =>
                        {
                            (s.slice.as_ref(), "hug.Page")
                        }
                        _ => continue,
                    },
                    _ => (ret, ""),
                };
                let Expr::Name(n) = item else { continue };
                let name = n.id.as_str();
                let Some((row, cost)) = rows.get(name) else {
                    continue;
                };
                let Some(left) = budget.checked_sub(*cost) else {
                    return Outputs::new();
                };
                budget = left;
                let ty = if wrapper.is_empty() {
                    name.to_owned()
                } else {
                    format!("{wrapper}[{name}]")
                };
                outputs.insert(f.start(), (ty, row.clone()));
            }
            _ => (),
        }
    }
    outputs
}
