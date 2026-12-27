//! Public record shapes, in source order. These are declarations, not a
//! schema migration, a permission check, or evidence that a store is live.
use super::{
    aliases, bindings::Names, exports, hide_default, layouts::BindingChanges, newlines,
    nullable_member, parse_source, records, reference, storage,
};
use ruff_python_ast::{Expr, Stmt, StmtClassDef};
use ruff_text_size::Ranged;
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

const TOO_LARGE: &str = "Record descriptions exceed the inspection limit.";

#[derive(Debug, Default, Serialize)]
pub struct Description {
    pub records: Vec<Record>,
}

#[derive(Debug, Serialize)]
pub struct Record {
    pub name: String,
    pub line: usize,
    pub fields: Vec<Field>,
}

#[derive(Debug, Serialize)]
pub struct Field {
    pub name: String,
    pub kind: &'static str,
    /// Only an explicit nullable annotation, independent of defaults.
    pub optional: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub relation: Option<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub target: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub archived: Option<String>,
}

struct Scope<'a> {
    names: Names<'a>,
    aliases: aliases::Aliases<'a>,
    modules: BTreeSet<&'a str>,
    imports: BTreeSet<&'a str>,
    models: BTreeMap<&'a str, usize>,
    stores: storage::Declarations<'a>,
    defined: BTreeMap<&'a str, usize>,
}

impl Scope<'_> {
    fn imported<'e>(&self, expr: &'e Expr, module: &str) -> Option<&'e str> {
        match expr {
            Expr::Name(n) if self.imports.contains(n.id.as_str()) => Some(n.id.as_str()),
            Expr::Attribute(a) if matches!(&*a.value, Expr::Name(n) if n.id == module && self.modules.contains(module)) => {
                Some(a.attr.as_str())
            }
            _ => None,
        }
    }

    fn field(
        &self,
        name: &str,
        annotation: &Expr,
        records: &[Record],
        remaining: &mut usize,
    ) -> Result<Field, String> {
        let nullable = nullable_member(annotation).filter(|_| match annotation {
            Expr::Subscript(sub) => self.imported(&sub.value, "typing").is_some(),
            _ => true,
        });
        let mut field = Field {
            name: name.into(),
            kind: "opaque",
            optional: nullable.is_some(),
            relation: None,
            target: None,
            label: None,
            archived: None,
        };
        let base = nullable.unwrap_or(annotation);
        let base = match base {
            Expr::Name(n) => self
                .aliases
                .values
                .get(n.id.as_str())
                .copied()
                .filter(|def| def.end() < n.start())
                .unwrap_or(base),
            _ => base,
        };
        // A long alias can be referenced many times by a short identifier.
        *remaining = remaining
            .checked_sub(96 + name.len() + base.range().len().to_usize())
            .ok_or(TOO_LARGE)?;
        if reference(base, &self.aliases) {
            self.resolve_reference(base, records, &mut field);
        } else if let Some(target) = self.embedded(base) {
            field.kind = "record";
            field.relation = Some(if matches!(base, Expr::Subscript(_)) {
                "many"
            } else {
                "embedded"
            });
            field.target = Some(records[target].name.clone());
        } else {
            field.kind = match base {
                Expr::Name(n) if self.names.unbound(&n.id) => match n.id.as_str() {
                    "int" => "int",
                    "float" => "float",
                    "str" => "str",
                    "bool" => "bool",
                    _ => "opaque",
                },
                _ => match self.imported(base, "datetime") {
                    Some("date") => "date",
                    Some("time") => "time",
                    Some("datetime") => "datetime",
                    _ => "opaque",
                },
            };
        }
        // A short collection alias may point at a much longer record name.
        if let Some(target) = &field.target {
            *remaining = remaining.checked_sub(target.len()).ok_or(TOO_LARGE)?;
        }
        Ok(field)
    }

    fn embedded(&self, expr: &Expr) -> Option<usize> {
        let ty = match expr {
            Expr::Subscript(s) if matches!(&*s.value, Expr::Name(n) if n.id == "list" && self.names.unbound("list")) => {
                s.slice.as_ref()
            }
            other => other,
        };
        let Expr::Name(n) = ty else { return None };
        self.models.get(n.id.as_str()).copied()
    }

    fn resolve_reference(&self, base: &Expr, records: &[Record], field: &mut Field) -> Option<()> {
        let Expr::Subscript(sub) = base else {
            return None;
        };
        let Expr::Tuple(items) = &*sub.slice else {
            return None;
        };
        let [_, Expr::Call(call)] = items.elts.as_slice() else {
            return None;
        };
        let [Expr::Name(target)] = call.arguments.args.as_slice() else {
            return None;
        };
        let binding = target.id.as_str();
        let store = &self.stores.collections[*self.stores.bindings.get(binding)?];
        if store.provider != "sqlite" || *self.defined.get(binding)? >= base.start().to_usize() {
            return None;
        }
        let model = &records[*self.models.get(store.model.as_str())?];
        let member = |key: &str, kind: &str| {
            let Expr::StringLiteral(s) = &call.arguments.find_keyword(key)?.value else {
                return None;
            };
            model
                .fields
                .iter()
                .find(|f| f.name == s.value.to_str() && f.kind == kind && !f.optional)
                .map(|f| f.name.clone())
        };
        let label = member("label", "str")?;
        let archived = if call.arguments.find_keyword("archived").is_some() {
            Some(member("archived", "bool")?)
        } else {
            None
        };
        field.kind = "int";
        field.relation = Some("reference");
        field.target = Some(model.name.clone());
        field.label = Some(label);
        field.archived = archived;
        Some(())
    }
}

fn members(class: &StmtClassDef) -> Option<Vec<(&str, &Expr)>> {
    let mut fields = vec![];
    let mut seen = BTreeSet::new();
    for stmt in &class.body {
        match stmt {
            Stmt::Pass(_) => continue,
            Stmt::Expr(e) if matches!(&*e.value, Expr::StringLiteral(_)) => continue,
            Stmt::AnnAssign(a) if a.simple => {
                let Expr::Name(n) = &*a.target else {
                    return None;
                };
                let key = n.id.as_str();
                if !seen.insert(key) || seen.len() > 512 {
                    return None;
                }
                if !key.starts_with('_') && !hide_default(key) {
                    fields.push((key, a.annotation.as_ref()));
                }
            }
            _ => return None,
        }
    }
    Some(fields)
}

/// Inspect the supplied revision only. Never copy arbitrary annotations,
/// field defaults, storage variables, private names or parser diagnostics.
pub fn describe(path: &Path, text: &str) -> Result<Description, String> {
    let (parsed, _) = parse_source(path, text)
        .map_err(|_| "Check the Python source before inspecting records.")?;
    let body = &parsed.syntax().body;
    let mut out = Description::default();
    let Ok(exports) = exports::read(body) else {
        return Ok(out);
    };
    let names = Names::collect(body);
    if names.dynamic
        || !names.unique("dataclass")
        || !BindingChanges::stable(body, ["dataclass", "datetime", "typing"].into_iter())
    {
        return Ok(out);
    }
    let stores = storage::declarations(body, &names, &exports)?;
    let mut names = Some(names);
    let aliases = aliases::collect(body, &exports, &mut names);
    let mut scope = Scope {
        names: names.unwrap(),
        aliases,
        stores,
        imports: BTreeSet::new(),
        modules: BTreeSet::new(),
        models: BTreeMap::new(),
        defined: BTreeMap::new(),
    };
    let mut remaining = 4 * 1024 * 1024usize;
    let (mut offset, mut line) = (0, 1);
    for stmt in body {
        match stmt {
            Stmt::Import(i) => {
                for a in &i.names {
                    if a.asname.is_none()
                        && scope.names.unique(&a.name)
                        && matches!(a.name.as_str(), "datetime" | "typing")
                    {
                        scope.modules.insert(a.name.as_str());
                    }
                }
            }
            Stmt::ImportFrom(i) if i.level == 0 => {
                for a in &i.names {
                    if a.asname.is_none()
                        && scope.names.unique(&a.name)
                        && matches!(
                            (i.module.as_deref(), a.name.as_str()),
                            (Some("typing"), "Optional" | "Union")
                                | (Some("datetime"), "date" | "time" | "datetime")
                                | (Some("dataclasses"), "dataclass")
                        )
                    {
                        scope.imports.insert(a.name.as_str());
                    }
                }
            }
            Stmt::Assign(a) if a.targets.len() == 1 => {
                if let Expr::Name(n) = &a.targets[0] {
                    scope.defined.insert(n.id.as_str(), a.end().to_usize());
                }
            }
            Stmt::AnnAssign(a) => {
                if let Expr::Name(n) = &*a.target {
                    scope.defined.insert(n.id.as_str(), a.end().to_usize());
                }
            }
            Stmt::ClassDef(class)
                if scope.imports.contains("dataclass")
                    && records::plain(class)
                    && exports.public_class(class)
                    && scope.names.unique(&class.name)
                    && !hide_default(&class.name) =>
            {
                let Some(fields) = members(class) else {
                    continue;
                };
                remaining = remaining
                    .checked_sub(64 + class.name.len())
                    .ok_or(TOO_LARGE)?;
                let end = class.name.start().to_usize();
                line += newlines(&text[offset..end]);
                offset = end;
                let fields = fields
                    .into_iter()
                    .map(|(name, ann)| scope.field(name, ann, &out.records, &mut remaining))
                    .collect::<Result<_, _>>()?;
                scope.models.insert(class.name.as_str(), out.records.len());
                out.records.push(Record {
                    name: class.name.to_string(),
                    line,
                    fields,
                });
            }
            _ => {}
        }
    }
    Ok(out)
}
