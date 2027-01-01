//! Describe declared rows independently of input construction. A private
//! required field is valid storage, even when a form cannot build the record.
use super::{bindings::Names, exports::Exports, records::plain, redaction};
use crate::OutputField;
use ruff_python_ast::{Expr, Stmt, StmtClassDef};
use ruff_text_size::{Ranged, TextSize};
use std::collections::{BTreeMap, BTreeSet};

pub(super) type Outputs = BTreeMap<TextSize, (String, Vec<OutputField>)>;

// Keep each definition once. Only materialize nested fields when a function
// actually returns the row and its entire expansion fits the module budget.
type Rows<'a> = BTreeMap<&'a str, Row<'a>>;

#[derive(Default)]
struct Row<'a> {
    members: Vec<(&'a str, &'a str, Option<String>)>,
    depth: usize,
    nodes: usize,
    cost: usize,
}

impl Row<'_> {
    fn expand(&self, rows: &Rows) -> Vec<OutputField> {
        self.members
            .iter()
            .map(|&(name, ty, ref description)| {
                let child = rows.get(ty);
                OutputField {
                    description: description.clone(),
                    name: name.into(),
                    kind: if child.is_some() { "record" } else { ty }.into(),
                    fields: child.map(|row| row.expand(rows)),
                }
            })
            .collect()
    }
}

fn fields<'a>(
    class: &'a StmtClassDef,
    names: &Names,
    temporal: &BTreeSet<&str>,
    rows: &Rows,
    aliases: &super::aliases::Aliases<'a>,
) -> Option<Row<'a>> {
    let mut row = Row {
        depth: 1,
        ..Row::default()
    };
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
        let Expr::Name(ty) = super::prose::bare(&a.annotation, aliases) else {
            return None;
        };
        let kind = ty.id.as_str();
        let child = match kind {
            "int" | "float" | "str" | "bool" if names.unbound(kind) => None,
            _ if temporal.contains(kind) && names.unique(kind) => None,
            // The map contains only earlier, unique public declarations.
            _ => Some(rows.get(kind)?),
        };
        if name.starts_with('_') {
            continue;
        }
        // Count even empty record placements. Counting only primitive
        // leaves would let repeated all-private rows expand without bound.
        row.nodes += 1;
        let description = if redaction(name).1 {
            None
        } else {
            super::prose::description(&a.annotation, aliases)
        };
        row.cost = row
            .cost
            .checked_add(128 + name.len() + description.as_ref().map_or(0, String::len))?;
        if let Some(child) = child {
            row.nodes += child.nodes;
            row.depth = row.depth.max(1 + child.depth);
            // Diff paths repeat this prefix once per descendant.
            let prefixes = child.nodes.checked_mul(name.len() + 1)?;
            row.cost = row.cost.checked_add(child.cost)?.checked_add(prefixes)?;
        }
        if row.nodes > 512 || row.depth > 8 {
            return None;
        }
        row.members.push((name, kind, description));
    }
    Some(row)
}

pub(super) fn collect<'a>(
    body: &'a [Stmt],
    exports: &Exports<'_>,
    bindings: &mut Option<Names<'a>>,
    aliases: &super::aliases::Aliases<'a>,
) -> Outputs {
    let mut rows = Rows::new();
    let mut outputs = Outputs::new();
    let (mut dataclass, mut hug) = (false, false);
    let mut temporal = BTreeSet::new();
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
                if i.module.as_deref() == Some("datetime") {
                    temporal.extend(
                        ["date", "time", "datetime"]
                            .into_iter()
                            .filter(|name| imported(name)),
                    );
                }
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
                    if let Some(row) = fields(c, names, &temporal, &rows, aliases) {
                        rows.insert(name, row);
                    }
                }
            }
            Stmt::FunctionDef(f) if !rows.is_empty() => {
                let Some(ret) = f.returns.as_deref() else {
                    continue;
                };
                let names = bindings.as_ref().unwrap();
                let (item, wrapper) = match super::prose::bare(ret, aliases) {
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
                    other => (other, ""),
                };
                let Expr::Name(n) = super::prose::bare(item, aliases) else {
                    continue;
                };
                let name = n.id.as_str();
                let Some(row) = rows.get(name) else {
                    continue;
                };
                let Some(left) = budget
                    .checked_sub(row.cost)
                    .and_then(|rest| rest.checked_sub(128 + name.len()))
                else {
                    return Outputs::new();
                };
                budget = left;
                let ty = if wrapper.is_empty() {
                    name.to_owned()
                } else {
                    format!("{wrapper}[{name}]")
                };
                outputs.insert(f.start(), (ty, row.expand(&rows)));
            }
            _ => (),
        }
    }
    outputs
}

#[cfg(test)]
mod tests {
    use crate::symbols_from_text;
    use serde_json::{json, Value};
    use std::fmt::Write;
    use std::path::Path;

    fn fields(source: &str) -> Value {
        let symbols = symbols_from_text(Path::new("rows.py"), source).unwrap();
        assert_eq!(symbols.len(), 1);
        serde_json::to_value(&symbols[0].output_fields).unwrap()
    }

    #[test]
    fn nested_records_preserve_column_boundaries_and_private_fields_stay_private() {
        let source = r#"
import hug
from datetime import datetime
from dataclasses import dataclass

@dataclass(frozen=True, slots=True)
class Contact:
    name: str
    _internal: str

@dataclass
class Metadata:
    _local: bool

@dataclass
class Receipt:
    owner: Contact
    _backup: Contact
    created: datetime
    metadata: Metadata

def recent() -> Receipt: raise RuntimeError()
"#;
        let expected = json!([
            {"name":"owner", "type":"record", "fields":[{"name":"name","type":"str"}]},
            {"name":"created","type":"datetime"},
            {"name":"metadata","type":"record","fields":[]}
        ]);
        for annotation in ["Receipt", "list[Receipt]", "hug.Page[Receipt]"] {
            assert_eq!(
                fields(&source.replace("-> Receipt", &format!("-> {annotation}"))),
                expected
            );
        }
    }

    #[test]
    fn no_partial_tree_for_unstable_or_incomplete_children() {
        let source = r#"
from dataclasses import dataclass
@dataclass
class Owner:
    name: str
@dataclass
class Row:
    title: str
    owner: Owner
def read() -> Row: pass
"#;
        assert!(fields(source).is_array());
        for bad in [
            source.replace("owner: Owner", "owner: Row"),
            source.replace("owner: Owner", "owner: 'Owner'"),
            source.replace("owner: Owner", "owner: list[Owner]"),
            source.replace("owner: Owner", "owner: Later")
                + "@dataclass\nclass Later:\n    name: str\n",
            source.replace("name: str", "name: str = compute()"),
            source.replace("name: str", "name: str\n    _opaque: Unknown"),
            source.replace("Owner", "_Owner"),
            source.to_string() + "Owner = replacement\n",
            source.to_string() + "__all__ = ['Row', 'read']\n",
            source.to_string() + "exec('pass')\n",
        ] {
            assert!(fields(&bad).is_null(), "{bad}");
        }
    }

    #[test]
    fn nested_depth_is_bounded_even_in_a_single_chain() {
        let mut source =
            "from dataclasses import dataclass\n@dataclass\nclass Level1:\n    content: str\n"
                .to_owned();
        for level in 2..=9 {
            writeln!(
                source,
                "@dataclass\nclass Level{level}:\n    inner: Level{}",
                level - 1
            )
            .unwrap();
        }
        assert!(fields(&format!("{source}def read() -> Level8: pass")).is_array());
        assert!(fields(&format!("{source}def read() -> Level9: pass")).is_null());
    }

    #[test]
    fn repeated_empty_records_consume_nodes_and_deep_field_names_consume_bytes() {
        fn repeated(field: &str, count: usize) -> Value {
            let mut source = format!("from dataclasses import dataclass\n@dataclass\nclass Leaf:\n    {field}: int\n@dataclass\nclass Row:\n");
            for i in 0..count {
                writeln!(source, "    placement{i}: Leaf").unwrap();
            }
            fields(&(source + "def read() -> Row: pass"))
        }
        assert_eq!(repeated("_internal", 512).as_array().unwrap().len(), 512);
        assert_eq!(repeated("visible", 256).as_array().unwrap().len(), 256);
        assert!(repeated("visible", 257).is_null());
        assert!(repeated(&"a".repeat(16384), 256).is_null());

        // Each grouping has only 32 fields, but expands to 32 × (1 + 32)
        // nodes even though the leaf has no public fields at all.
        let mut source =
            "from dataclasses import dataclass\n@dataclass\nclass Leaf:\n    _private: int\n"
                .to_owned();
        source.push_str("@dataclass\nclass Group:\n");
        for i in 0..32 {
            writeln!(source, "    field{i}: Leaf").unwrap();
        }
        source.push_str("@dataclass\nclass Row:\n");
        let long = "a".repeat(131072);
        assert!(fields(&format!(
            "{source}    {long}: Group\ndef read() -> Row: pass"
        ))
        .is_null());
        for i in 0..32 {
            writeln!(source, "    field{i}: Group").unwrap();
        }
        assert!(fields(&(source + "def read() -> Row: pass")).is_null());
    }
}
