//! Public record shapes, in source order. These are declarations, not a
//! schema migration, a permission check, or evidence that a store is live.
use super::{
    aliases, bindings::Names, exports, hide_default, layouts::BindingChanges, newlines,
    nullable_member, parse_source, records, reference, storage,
};
use ruff_python_ast::{Expr, ExprCall, Stmt, StmtClassDef};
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
    pub groups: Vec<Group>,
}

/// A direct declaration, not a claim about deployment or enforcement.
#[derive(Debug, Serialize)]
pub struct Group {
    pub models: Vec<String>,
    pub unique: Vec<Unique>,
}

#[derive(Debug, Serialize)]
pub struct Unique {
    pub model: String,
    pub fields: Vec<String>,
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
    #[serde(skip_serializing_if = "Option::is_none")]
    pub unique: Option<UniqueText>,
}

/// Declared equality policy only. No store was opened or migrated.
#[derive(Debug, Serialize)]
pub struct UniqueText {
    pub case_sensitive: bool,
    pub line: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub alias: Option<String>,
}

pub(super) fn unique_text(expr: &Expr, aliases: &aliases::Aliases<'_>) -> Option<(bool, usize)> {
    let Expr::Subscript(sub) = expr else {
        return None;
    };
    if super::typing_name(&sub.value) != Some("Annotated") || !aliases.trusted_text(expr) {
        return None;
    }
    let Expr::Tuple(items) = sub.slice.as_ref() else {
        return None;
    };
    let [Expr::Name(ty), Expr::Call(call)] = items.elts.as_slice() else {
        return None;
    };
    if ty.id != "str"
        || super::checks::member(call) != Some("Unique")
        || !call.arguments.args.is_empty()
    {
        return None;
    }
    let sensitive = match call.arguments.keywords.as_slice() {
        [] => true,
        [kw] if kw.arg.as_ref().is_some_and(|name| name == "case_sensitive") => {
            let Expr::BooleanLiteral(value) = &kw.value else {
                return None;
            };
            value.value
        }
        _ => return None,
    };
    Some((sensitive, call.start().to_usize()))
}

struct Scope<'a> {
    line_breaks: Vec<usize>,
    names: Names<'a>,
    aliases: aliases::Aliases<'a>,
    modules: BTreeSet<&'a str>,
    imports: BTreeSet<&'a str>,
    models: BTreeMap<&'a str, usize>,
    stores: storage::Declarations<'a>,
    defined: BTreeMap<&'a str, &'a Expr>,
    references: BTreeMap<usize, BTreeSet<usize>>,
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
        links: &mut Vec<usize>,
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
            unique: None,
        };
        let base = nullable.unwrap_or(annotation);
        let use_site = base;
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
        if let Some((case_sensitive, pos)) = unique_text(base, &self.aliases) {
            let alias = match use_site {
                Expr::Name(n) if !n.id.starts_with('_') && !hide_default(&n.id) => {
                    Some(n.id.to_string())
                }
                Expr::Name(_) => return Ok(field),
                _ => None,
            };
            field.kind = "str";
            field.unique = Some(UniqueText {
                case_sensitive,
                line: self.line_breaks.partition_point(|offset| *offset < pos) + 1,
                alias,
            });
        } else if reference(base, &self.aliases) {
            links.extend(self.resolve_reference(base, records, &mut field));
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

    fn resolve_reference(
        &self,
        base: &Expr,
        records: &[Record],
        field: &mut Field,
    ) -> Option<usize> {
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
        let index = *self.stores.bindings.get(binding)?;
        let store = &self.stores.collections[index];
        if store.provider != "sqlite" || self.defined.get(binding)?.end() >= base.start() {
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
        call.arguments
            .find_keyword("owner")
            .is_none()
            .then_some(index)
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
    inspect(path, text, None)
}

fn inspect(path: &Path, text: &str, linked: Option<&str>) -> Result<Description, String> {
    let (parsed, _) = parse_source(path, text)
        .map_err(|_| "Check the Python source before inspecting records.")?;
    let body = &parsed.syntax().body;
    let mut out = Description::default();
    let Ok(exports) = exports::read(body) else {
        return Ok(out);
    };
    let names = Names::collect(body);
    if linked.is_some_and(|id| {
        !exports.includes(id) || !BindingChanges::stable(body, [id, "sync"].into_iter())
    }) {
        return Ok(out);
    }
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
        line_breaks: if text.contains("Unique") {
            text.match_indices('\n').map(|(at, _)| at).collect()
        } else {
            vec![]
        },
        names: names.unwrap(),
        aliases,
        stores,
        imports: BTreeSet::new(),
        modules: BTreeSet::new(),
        models: BTreeMap::new(),
        defined: BTreeMap::new(),
        references: BTreeMap::new(),
    };
    let mut remaining = 4 * 1024 * 1024usize;
    let (mut offset, mut line) = (0, 1);
    for stmt in body {
        let value = match stmt {
            Stmt::Assign(a) if a.targets.len() == 1 => Some((&a.targets[0], a.value.as_ref())),
            Stmt::AnnAssign(a) => a.value.as_deref().map(|v| (a.target.as_ref(), v)),
            _ => None,
        };
        if let Some((Expr::Name(n), expr)) = value {
            // A second declaration, even an unsupported one, makes the
            // single-group sibling convention ambiguous.
            if linked.is_some_and(|id| n.id != id)
                && matches!(expr, Expr::Call(c) if matches!(c.func.as_ref(), Expr::Attribute(a) if a.attr.as_str() == "model"))
            {
                return Ok(Description::default());
            }
            if scope.names.unique(&n.id) {
                if let Expr::Call(call) = expr {
                    if let Some(group) = scope.group(call, &out.records, &mut remaining) {
                        out.groups.push(group);
                    }
                    if remaining == 0 {
                        return Err(TOO_LARGE.into());
                    }
                }
                scope.defined.insert(n.id.as_str(), expr);
            }
            continue;
        }
        match stmt {
            Stmt::Import(i) => {
                for a in &i.names {
                    if a.asname.is_none()
                        && scope.names.unique(&a.name)
                        && matches!(a.name.as_str(), "datetime" | "typing" | "hug")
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
                                | (Some("hug"), "sync")
                        )
                    {
                        scope.imports.insert(a.name.as_str());
                    }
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
                let mut links = vec![];
                let fields: Vec<Field> = fields
                    .into_iter()
                    .map(|(name, ann)| {
                        scope.field(name, ann, &out.records, &mut links, &mut remaining)
                    })
                    .collect::<Result<_, _>>()?;
                // Groups cannot silently skip private, owner-scoped, embedded
                // or unknown fields. The record itself remains inspectable.
                if fields.len()
                    == class
                        .body
                        .iter()
                        .filter(|s| matches!(s, Stmt::AnnAssign(_)))
                        .count()
                    && fields
                        .iter()
                        .all(|f| !matches!(f.kind, "opaque" | "record"))
                    && fields
                        .iter()
                        .filter(|f| f.relation == Some("reference"))
                        .count()
                        == links.len()
                {
                    scope
                        .references
                        .insert(out.records.len(), links.into_iter().collect());
                }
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

// Keep raw bindings inside the parser. A relationship must point to the
// exact collection in the group, not merely one with the same record type.
impl Scope<'_> {
    fn group(&self, call: &ExprCall, records: &[Record], remaining: &mut usize) -> Option<Group> {
        let Expr::Attribute(a) = call.func.as_ref() else {
            return None;
        };
        let bound = match a.value.as_ref() {
            Expr::Name(n) if n.id == "sync" => self.imports.contains("sync"),
            Expr::Attribute(m)
                if m.attr.as_str() == "sync"
                    && matches!(m.value.as_ref(), Expr::Name(n) if n.id == "hug") =>
            {
                self.modules.contains("hug")
            }
            _ => false,
        };
        if !bound || a.attr.as_str() != "model" || call.arguments.args.is_empty() {
            return None;
        }
        let mut store = None;
        let mut tables = BTreeSet::new();
        let mut ids = BTreeSet::new();
        let mut selected = BTreeMap::new();
        let mut models = Vec::new();
        for arg in &call.arguments.args {
            let Expr::Name(n) = arg else { return None };
            let id = *self.stores.bindings.get(n.id.as_str())?;
            let collection = &self.stores.collections[id];
            let Expr::Call(binding) = *self.defined.get(n.id.as_str())? else {
                return None;
            };
            let Expr::Attribute(attr) = binding.func.as_ref() else {
                return None;
            };
            let Expr::Name(db) = attr.value.as_ref() else {
                return None;
            };
            let [Expr::StringLiteral(table), Expr::Name(record)] =
                binding.arguments.args.as_slice()
            else {
                return None;
            };
            let name = collection.model.as_str();
            let index = *self.models.get(name)?;
            if collection.provider != "sqlite"
                || record.id != name
                || !binding.arguments.keywords.is_empty()
                || store
                    .replace(db.id.as_str())
                    .is_some_and(|prior| prior != db.id.as_str())
                || !tables.insert(table.value.to_str())
                || !ids.insert(id)
                || selected.insert(name, index).is_some()
            {
                return None;
            }
            spend(remaining, name.len() + 32)?;
            models.push(name.to_owned());
        }
        for index in selected.values() {
            if !self.references.get(index)?.is_subset(&ids) {
                return None;
            }
        }
        let unique = match call.arguments.keywords.as_slice() {
            [] => vec![],
            [kw] if kw.arg.as_deref() == Some("unique") => {
                unique_keys(&kw.value, &selected, records, remaining)?
            }
            _ => return None,
        };
        Some(Group { models, unique })
    }
}

// Charge rejected candidates too. Long class names might be referenced
// repeatedly by short local variables even in an invalid declaration.
fn spend(remaining: &mut usize, cost: usize) -> Option<()> {
    *remaining = remaining.saturating_sub(cost);
    (*remaining != 0).then_some(())
}

fn unique_keys(
    expr: &Expr,
    selected: &BTreeMap<&str, usize>,
    records: &[Record],
    remaining: &mut usize,
) -> Option<Vec<Unique>> {
    let Expr::Dict(dict) = expr else { return None };
    let mut keys = vec![];
    let mut seen = BTreeSet::new();
    for item in &dict.items {
        let Expr::Name(n) = item.key.as_ref()? else {
            return None;
        };
        let name = n.id.as_str();
        let model = &records[*selected.get(name)?];
        let sets = match &item.value {
            Expr::List(list) => &list.elts,
            Expr::Tuple(tuple) => &tuple.elts,
            _ => return None,
        };
        if !seen.insert(name) || sets.is_empty() {
            return None;
        }
        for tuple in sets {
            let Expr::Tuple(key) = tuple else { return None };
            if key.elts.is_empty() {
                return None;
            }
            spend(remaining, 64 + name.len() + key.range().len().to_usize())?;
            let mut fields = vec![];
            let mut used = BTreeSet::new();
            for field in &key.elts {
                let Expr::StringLiteral(s) = field else {
                    return None;
                };
                let value = s.value.to_str();
                if !used.insert(value)
                    || !model
                        .fields
                        .iter()
                        .any(|f| f.name == value && f.relation == Some("reference"))
                {
                    return None;
                }
                fields.push(value.to_owned());
            }
            keys.push(Unique {
                model: name.to_owned(),
                fields,
            });
        }
    }

    Some(keys)
}

/// Source-only relations for a directly imported sibling group. Never echo
/// a collection binding, location, identity, or argument from the replica.
#[derive(Debug, Serialize)]
pub struct Replica {
    pub module: String,
    pub modeling: Description,
    pub collections: Vec<storage::Collection>,
}

pub fn replica_from_workspace(
    path: &Path,
    text: &str,
    files: &BTreeMap<String, String>,
) -> Result<Option<Replica>, String> {
    let Some(name) = path.to_str() else {
        return Ok(None);
    };
    let name = name.replace('\\', "/");
    if name.contains(':') || name.split('/').any(|p| matches!(p, "" | "." | "..")) {
        return Ok(None);
    }
    let (dir, leaf) = name.split_at(name.rfind('/').map_or(0, |i| i + 1));
    let (parsed, _) = parse_source(path, text)
        .map_err(|_| "Check the Python source before inspecting records.")?;
    let body = &parsed.syntax().body;
    let Some((module, group_name)) = replica_import(body) else {
        return Ok(None);
    };
    let filename = format!("{module}.py");
    // Mirrors the single-level sibling convention used by page inspection.
    // A package or colliding module makes this origin ambiguous.
    let shadowed = |stem: &str| {
        let file = format!("{stem}.py");
        let package = format!("{stem}/__init__.py");
        files.contains_key(&format!("{dir}{package}"))
            || (stem != module && files.contains_key(&format!("{dir}{file}")))
            || (!dir.is_empty() && (files.contains_key(&file) || files.contains_key(&package)))
    };
    let reserved = ["hug", "typing", "datetime", "dataclasses"];
    if !leaf.ends_with(".py")
        || leaf == filename
        || reserved.contains(&module)
        || files.contains_key(&format!("{dir}__init__.py"))
        || shadowed(module)
        || reserved.into_iter().any(shadowed)
    {
        return Ok(None);
    }
    let sibling = format!("{dir}{filename}");
    let Some(source) = files.get(&sibling) else {
        return Ok(None);
    };
    let Ok(mut modeling) = inspect(Path::new(&sibling), source, Some(group_name)) else {
        return Ok(None);
    };
    let [group] = modeling.groups.as_slice() else {
        return Ok(None);
    };
    let models: BTreeSet<_> = group.models.iter().map(String::as_str).collect();
    let names = Names::collect(body);
    let Ok(exports) = exports::read(body) else {
        return Ok(None);
    };
    let Some(bindings) = replica_bindings(body, &names, &models, module, group_name) else {
        return Ok(None);
    };
    modeling
        .records
        .retain(|r| models.contains(r.name.as_str()));
    let collections = storage::linked_operations(body, &names, &exports, bindings)?;
    Ok(Some(Replica {
        module: filename,
        modeling,
        collections,
    }))
}

fn replica_import(body: &[Stmt]) -> Option<(&str, &str)> {
    let binding = body.iter().find_map(|s| {
        let Stmt::Assign(a) = s else { return None };
        let Expr::Call(c) = a.value.as_ref() else {
            return None;
        };
        let Expr::Attribute(attr) = c.func.as_ref() else {
            return None;
        };
        let Expr::Name(n) = attr.value.as_ref() else {
            return None;
        };
        let Expr::Name(group) = c.arguments.args.get(2)? else {
            return None;
        };
        (n.id == "sync" && attr.attr.as_str() == "replica").then_some(group.id.as_str())
    })?;
    if binding.starts_with('_') || hide_default(binding) {
        return None;
    }
    body.iter().find_map(|s| {
        let Stmt::ImportFrom(i) = s else { return None };
        let module = i.module.as_deref()?;
        (i.level == 0
            && !module.contains('.')
            && !module.starts_with('_')
            && i.names
                .iter()
                .any(|a| a.asname.is_none() && a.name.as_str() == binding))
        .then_some((module, binding))
    })
}

fn replica_bindings<'a>(
    body: &'a [Stmt],
    names: &Names<'a>,
    models: &BTreeSet<&str>,
    module: &str,
    group_name: &'a str,
) -> Option<Vec<(&'a str, &'a str)>> {
    if names.dynamic || !names.unique("sync") || !names.unique(group_name) {
        return None;
    }
    let mut sync = false;
    let mut imported = false;
    let mut cache = None;
    let mut seen = BTreeSet::new();
    let mut bindings = Vec::new();
    for stmt in body {
        let assign = match stmt {
            Stmt::ImportFrom(i) if i.level == 0 && i.module.as_deref() == Some("hug") => {
                sync |= i
                    .names
                    .iter()
                    .any(|a| a.name.as_str() == "sync" && a.asname.is_none());
                continue;
            }
            Stmt::ImportFrom(i) if i.level == 0 && i.module.as_deref() == Some(module) => {
                if imported
                    || i.names.len() != models.len() + 1
                    || !i.names.iter().all(|a| {
                        a.asname.is_none()
                            && names.unique(&a.name)
                            && (a.name.as_str() == group_name || models.contains(a.name.as_str()))
                    })
                {
                    return None;
                }
                imported = true;
                continue;
            }
            Stmt::Assign(a) => a,
            _ => continue,
        };
        let Expr::Call(call) = assign.value.as_ref() else {
            continue;
        };
        let Expr::Attribute(attr) = call.func.as_ref() else {
            continue;
        };
        let Expr::Name(n) = attr.value.as_ref() else {
            continue;
        };
        let target = || match assign.targets.as_slice() {
            [Expr::Name(v)] if names.unique(&v.id) => Some(v.id.as_str()),
            _ => None,
        };
        match (n.id.as_str(), attr.attr.as_str()) {
            ("sync", "replica") => {
                let [path, journal, Expr::Name(group)] = call.arguments.args.as_slice() else {
                    return None;
                };
                let keywords = &call.arguments.keywords;
                if !sync
                    || !imported
                    || cache.is_some()
                    || group.id != group_name
                    || matches!(path, Expr::Starred(_))
                    || matches!(journal, Expr::Starred(_))
                    || keywords.len() != 2
                    || !["household", "subject"]
                        .iter()
                        .all(|name| keywords.iter().any(|k| k.arg.as_deref() == Some(*name)))
                {
                    return None;
                }
                cache = Some(target()?);
            }
            (binding, "collection") if Some(binding) == cache => {
                let [Expr::Name(record)] = call.arguments.args.as_slice() else {
                    return None;
                };
                let id = record.id.as_str();
                if !call.arguments.keywords.is_empty() || !models.contains(id) || !seen.insert(id) {
                    return None;
                }
                bindings.push((target()?, id));
            }
            _ => {}
        }
    }
    let tracked = bindings
        .iter()
        .flat_map(|&(name, id)| [name, id])
        .chain(["sync", group_name, cache?]);
    (seen == *models && BindingChanges::stable(body, tracked)).then_some(bindings)
}
