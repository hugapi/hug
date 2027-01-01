//! Only expand complete, earlier, plain dataclass declarations. No evaluation,
//! constructor calls or speculative expansion of a partially known record.
mod computed;
use super::{
    aliases::Aliases, bindings::Names, exports::Exports, parameter, prose::bare, redaction,
    simple_type,
};
use crate::{DisplayRows, OutputField, StaticField};
use ruff_python_ast::{Expr, Number, Stmt, StmtClassDef};
use ruff_text_size::{Ranged, TextSize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Default)]
pub(super) struct Records<'a> {
    types: BTreeMap<&'a str, Record>,
    unbound_list: bool,
    pub(super) unresolved_refresh: Vec<ruff_text_size::TextRange>,
    pub(super) unresolved: Vec<ruff_text_size::TextRange>,
    pub(super) lists: BTreeMap<TextSize, DisplayRows>,
}

struct Record {
    end: TextSize,
    leaves: Vec<StaticField>,
    columns: Vec<OutputField>,
    list_cost: usize,
    records: usize,
    depth: usize,
}

impl Records<'_> {
    fn earlier(&self, ty: &Expr) -> Option<&Record> {
        let Expr::Name(id) = ty else { return None };
        self.types
            .get(id.id.as_str())
            .filter(|r| r.end < ty.start())
    }

    fn row(&self, ty: &Expr, aliases: &Aliases) -> Option<&Record> {
        let Expr::Subscript(sub) = ty else {
            return None;
        };
        if !self.unbound_list || !matches!(sub.value.as_ref(),Expr::Name(n) if n.id=="list") {
            return None;
        }
        let row = self.earlier(bare(&sub.slice, aliases))?;
        (row.records == 1
            && row.leaves.len() <= hug_core::MAX_COLUMNS
            && row.leaves.iter().all(|f| {
                !f.reference
                    && !redaction(&f.name).1
                    && !matches!(
                        f.control,
                        Some("repeatable_text" | "nullable_repeatable_text")
                    )
            }))
        .then_some(row)
    }

    pub(super) fn row_annotation(&self, ty: &Expr, aliases: &Aliases) -> Option<String> {
        self.row(ty, aliases)?;
        let Expr::Subscript(sub) = ty else {
            return None;
        };
        let Expr::Name(item) = bare(&sub.slice, aliases) else {
            return None;
        };
        Some(format!("list[{}]", item.id))
    }

    pub(super) fn apply_rows(&self, ty: &Expr, field: &mut StaticField, aliases: &Aliases) {
        if let Some(row) = self.row(ty, aliases) {
            field.item_fields = row.leaves.clone();
            field.annotation = self.row_annotation(ty, aliases);
            field.control = Some("repeatable_record");
            field.reason = format!("List of records with up to {} rows", hug_core::MAX_ROWS);
        }
    }

    fn list(&self, expr: &Expr, aliases: &Aliases, budget: &mut usize) -> Option<DisplayRows> {
        let Expr::Subscript(sub) = expr else {
            return None;
        };
        if !matches!(sub.value.as_ref(), Expr::Name(n) if n.id == "list") {
            return None;
        }
        self.display(bare(&sub.slice, aliases), budget)
    }

    fn display(&self, item: &Expr, budget: &mut usize) -> Option<DisplayRows> {
        let record = self.earlier(item)?;
        if record.records != 1 || record.columns.len() > 512 {
            return None;
        }
        let Expr::Name(class) = item else {
            return None;
        };
        *budget = budget.checked_sub(record.list_cost + class.id.len())?;
        let inputs: BTreeSet<_> = record.leaves.iter().map(|f| &f.name).collect();
        Some(DisplayRows {
            record: class.id.to_string(),
            columns: record.columns.clone(),
            output_only: record
                .columns
                .iter()
                .filter(|f| !inputs.contains(&f.name))
                .map(|f| f.name.clone())
                .collect(),
            page_size: None,
            after: vec![],
            passive_after: vec![],
        })
    }

    pub(super) fn expand(&self, ty: &Expr, root: &str) -> Option<Vec<StaticField>> {
        if redaction(root).1 {
            return None;
        }
        let record = self.earlier(ty)?;
        Some(
            record
                .leaves
                .iter()
                .map(|leaf| {
                    let mut field = leaf.clone();
                    field.name = format!("{root}.{}", field.name);
                    if let Some(rule) = &mut field.requirement {
                        rule.field = format!("{root}.{}", rule.field);
                    }
                    if let Some(source) = &mut field.requires_positive {
                        *source = format!("{root}.{source}");
                    }
                    field
                })
                .collect(),
        )
    }
}

pub(super) fn plain(class: &StmtClassDef) -> bool {
    class.decorator_list.len() == 1 && dataclass(class)
}

fn dataclass(class: &StmtClassDef) -> bool {
    if class.type_params.is_some() || class.arguments.is_some() {
        return false;
    }
    let Some(decorator) = class.decorator_list.last() else {
        return false;
    };
    let target = match &decorator.expression {
        Expr::Call(call)
            if call.arguments.args.is_empty()
                && call.arguments.keywords.iter().all(|kw| {
                    matches!(kw.arg.as_deref(), Some("frozen" | "slots"))
                        && matches!(kw.value, Expr::BooleanLiteral(_))
                }) =>
        {
            call.func.as_ref()
        }
        other => other,
    };
    matches!(target, Expr::Name(n) if n.id == "dataclass")
}

// Fixed dependencies and hug.require preserve the constructor shape.
// Treat the named predicate as opaque. Trusted Python checks its parameters
// and its implementation. Never copy predicate or message text to a view.
fn supported_rules(class: &StmtClassDef, record: &mut Record, names: &Names, hug: bool) -> bool {
    let (_, rules) = class.decorator_list.split_last().unwrap();
    if rules.is_empty() {
        return true;
    }
    if !hug || !names.unique("hug") {
        return false;
    }
    rules.iter().all(|rule| {
        let Expr::Call(call) = &rule.expression else {
            return false;
        };
        if super::dependencies::recognized(call) {
            return super::dependencies::apply(call, &mut record.leaves).is_some();
        }
        if call.arguments.keywords.len() != 2 {
            return false;
        }
        let literal = |key| match &call.arguments.find_keyword(key)?.value {
            Expr::StringLiteral(s) => Some(s.value.to_str()),
            _ => None,
        };
        let Some(name) = literal("field") else {
            return false;
        };
        if name.contains('.')
            || redaction(name).1
            || !literal("message").is_some_and(|m| {
                !m.trim().is_empty() && m.chars().count() <= 512 && crate::printable(m)
            })
        {
            return false;
        }
        if !record.leaves.iter().any(|f| f.name == name) {
            return false;
        };
        match (super::checks::member(call), call.arguments.args.as_slice()) {
            (Some("require"), [Expr::Name(predicate)]) => names.unique(predicate.id.as_str()),
            _ => false,
        }
    })
}

fn now(expr: &Expr) -> bool {
    let Expr::Attribute(a) = expr else {
        return false;
    };
    a.attr.as_str() == "now" && matches!(a.value.as_ref(), Expr::Name(n) if n.id == "datetime")
}

fn clock(expr: &Expr, utc: bool) -> bool {
    matches!(expr, Expr::Call(c) if now(&c.func) && c.arguments.keywords.is_empty()
        && (c.arguments.args.is_empty() || (utc && matches!(c.arguments.args.as_ref(), [Expr::Name(n)] if n.id=="UTC"))))
}

fn factory(expr: &Expr, utc: bool) -> bool {
    now(expr) || matches!(expr, Expr::Lambda(l) if l.parameters.is_none() && clock(&l.body,utc))
}

fn frozen(class: &StmtClassDef) -> bool {
    let Expr::Call(c) = &class.decorator_list.last().unwrap().expression else {
        return false;
    };
    c.arguments
        .find_keyword("frozen")
        .is_some_and(|kw| matches!(&kw.value, Expr::BooleanLiteral(b) if b.value))
}

struct ConstructorField<'a> {
    input: bool,
    default: Option<&'a Expr>,
    factory: Option<&'a Expr>,
}

fn declaration(value: Option<&Expr>, field: bool) -> Option<ConstructorField<'_>> {
    let Some(Expr::Call(call)) = value else {
        return Some(ConstructorField {
            input: true,
            default: value,
            factory: None,
        });
    };
    if !field
        || !matches!(call.func.as_ref(), Expr::Name(n) if n.id == "field")
        || !call.arguments.args.is_empty()
    {
        return None;
    }
    let args = &call.arguments;
    let input = match args.find_keyword("init") {
        None => true,
        Some(kw) if matches!(&kw.value,Expr::BooleanLiteral(b) if !b.value) => false,
        _ => return None,
    };
    let default = args.find_keyword("default").map(|kw| &kw.value);
    let factory = args.find_keyword("default_factory").map(|kw| &kw.value);
    let options =
        usize::from(!input) + usize::from(default.is_some()) + usize::from(factory.is_some());
    if args.keywords.len() != options
        || (default.is_some() && factory.is_some())
        || (input && factory.is_none())
    {
        return None;
    }
    Some(ConstructorField {
        input,
        default,
        factory,
    })
}

fn describe(
    class: &StmtClassDef,
    known: &Records,
    names: &Names,
    aliases: &Aliases,
    temporal: &BTreeSet<&str>,
    field: bool,
    budget: &mut usize,
) -> Option<Record> {
    let mut record = Record {
        end: class.end(),
        leaves: Vec::new(),
        columns: Vec::new(),
        list_cost: 0,
        records: 1,
        depth: 1,
    };
    let mut seen = BTreeSet::new();
    let mut optional = false;
    let mut pending = BTreeMap::new();
    let mut methods = false;
    let utc = temporal.contains("UTC") && names.unique("UTC");
    for (index, stmt) in class.body.iter().enumerate() {
        if index == 0
            && matches!(stmt, Stmt::Expr(e) if matches!(e.value.as_ref(), Expr::StringLiteral(_)))
        {
            continue;
        }
        if let Stmt::FunctionDef(f) = stmt {
            methods = true;
            if !seen.insert(f.name.as_str()) {
                return None;
            }
            if names.unbound("property") && !seen.contains("property") && computed::property(f) {
                continue;
            }
            computed::assignments(f, &record, &mut pending, utc)?;
            continue;
        }
        if methods {
            return None;
        }
        let Stmt::AnnAssign(a) = stmt else {
            return None;
        };
        let Expr::Name(id) = a.target.as_ref() else {
            return None;
        };
        let name = id.id.as_str();
        if !a.simple || !seen.insert(name) || (optional && a.value.is_none()) {
            return None;
        }
        let ty = super::prose::bare(&a.annotation, aliases);
        let description = || {
            (!redaction(name).1)
                .then(|| super::prose::description(&a.annotation, aliases))
                .flatten()
        };
        let decl = declaration(a.value.as_deref(), field)?;
        if !decl.input && decl.default.is_none() {
            // A default factory or explicit assignment produces an output.
            // Neither expression is evaluated to infer its value.
            let Expr::Name(kind) = ty else { return None };
            let kind = kind.id.as_str();
            if seen.contains(kind) || redaction(name).1 {
                return None;
            }
            let temporal_type = temporal.contains(kind) && names.unique(kind);
            match (kind, decl.factory) {
                ("datetime", None) if temporal_type && !frozen(class) => {
                    pending.insert(name, kind);
                }
                ("str" | "int" | "float" | "bool", None)
                    if !name.starts_with('_') && names.unbound(kind) && !frozen(class) =>
                {
                    pending.insert(name, kind);
                }
                _ if !temporal_type => return None,
                ("datetime", Some(expr)) if factory(expr, utc) => {}
                ("date", Some(Expr::Attribute(a)))
                    if a.attr.as_str() == "today"
                        && matches!(a.value.as_ref(),Expr::Name(n) if n.id=="date") => {}
                _ => return None,
            }
            if !name.starts_with('_') {
                record.columns.push(OutputField {
                    description: description(),
                    name: name.into(),
                    kind: kind.into(),
                    fields: None,
                });
            }
            continue;
        }
        optional |= decl.input && a.value.is_some();
        if let Some(item) = known.row(ty, aliases) {
            if !decl.input
                || name.starts_with('_')
                || redaction(name).1
                || decl.default.is_some()
                || decl
                    .factory
                    .is_some_and(|expr| !matches!(expr,Expr::Name(n) if n.id=="list"))
                || record.leaves.len() >= 512
            {
                return None;
            }
            *budget = budget.checked_sub(cost(item, name))?;
            parameter(
                name,
                Some(&a.annotation),
                None,
                "keyword_only",
                aliases,
                &mut Vec::new(),
                &mut record.leaves,
            );
            let leaf = record.leaves.last_mut()?;
            known.apply_rows(ty, leaf, aliases);
            if decl.factory.is_some() {
                leaf.required = false;
                leaf.literal_default = Some("list");
                leaf.default = Some("[]".into());
            }
            // A collection inside a record is not a flat table column.
            record.records += 1;
            record.depth = record.depth.max(2);
            continue;
        }
        if let Some(child) = known.earlier(ty) {
            if !decl.input || name.starts_with('_') || redaction(name).1 {
                return None;
            }
            if optional {
                let (Expr::Name(hint), Expr::Name(factory)) = (ty, decl.factory?) else {
                    return None;
                };
                if hint.id != factory.id || child.leaves.iter().any(|leaf| leaf.required) {
                    return None;
                }
            }
            record.records += child.records;
            record.depth = record.depth.max(1 + child.depth);
            if record.records > 512
                || record.depth > 16
                || record.leaves.len() + child.leaves.len() > 512
            {
                return None;
            }
            *budget = budget.checked_sub(cost(child, name))?;
            record.leaves.extend(known.expand(ty, name)?);
            continue;
        }
        // Keep this subset small. Unknown types, field() options and
        // computed defaults can change the constructor's actual shape.
        let base = match ty {
            Expr::BinOp(_) => super::nullable_member(ty)?,
            _ => ty,
        };
        // Resolve only the same earlier, unique aliases as ordinary inputs.
        // Charge each expansion before copying potentially large choice lists.
        let resolved = match base {
            Expr::Name(n) => {
                if seen.contains(n.id.as_str()) {
                    return None;
                }
                let value = aliases
                    .values
                    .get(n.id.as_str())
                    .copied()
                    .filter(|value| value.end() < n.start());
                if let Some(value) = value {
                    *budget = budget.checked_sub(value.range().len().to_usize())?;
                }
                value.unwrap_or(base)
            }
            _ => base,
        };
        let resolved = super::prose::bare(resolved, aliases);
        let kind = match resolved {
            Expr::Subscript(sub)
                if matches!(sub.value.as_ref(), Expr::Name(n) if n.id=="list" && names.unbound("list"))
                    && matches!(sub.slice.as_ref(),Expr::Name(n) if n.id=="str" && names.unbound("str"))
                    && matches!(ty, Expr::Subscript(_)) =>
            {
                "list[str]"
            }
            _ if aliases.enums.get(base).is_some() => {
                *budget = budget.checked_sub(aliases.enums.get(base)?.cost)?;
                "enum"
            }
            Expr::Name(n)
                if n.id != "UTC"
                    && temporal.contains(n.id.as_str())
                    && names.unique(n.id.as_str()) =>
            {
                n.id.as_str()
            }
            Expr::Name(n)
                if matches!(n.id.as_str(), "str" | "int" | "float" | "bool")
                    && names.unbound(n.id.as_str()) =>
            {
                n.id.as_str()
            }
            _ if aliases.trusted_literal(resolved)
                && super::literal_choices(resolved).is_some() =>
            {
                "choice"
            }
            _ if super::modeling::unique_text(resolved, aliases).is_some() => "str",
            _ if aliases.trusted_text(base) && super::text_metadata(base).is_some() => "str",
            _ if super::reference(base, aliases) => "int",
            _ => super::bounds::read(base, aliases)?.scalar,
        };
        if let Some(expr) = decl.factory {
            if kind != "list[str]" || !matches!(expr,Expr::Name(n) if n.id=="list") {
                return None;
            }
        }
        if let Some(default) = decl.default {
            let valid = match (kind, default) {
                (_, Expr::NoneLiteral(_)) => matches!(ty, Expr::BinOp(_)),
                ("enum", Expr::Attribute(_)) => aliases.enums.member(base, default).is_some(),
                ("choice", Expr::StringLiteral(lit)) => super::literal_choices(resolved)?
                    .iter()
                    .any(|s| s == lit.value.to_str()),
                ("str", Expr::StringLiteral(_)) | ("bool", Expr::BooleanLiteral(_)) => true,
                ("int", Expr::NumberLiteral(n)) => n.value.is_int(),
                ("float", Expr::NumberLiteral(n)) => {
                    matches!(n.value, Number::Float(v) if v.is_finite())
                }
                _ => false,
            };
            if !valid {
                return None;
            }
        }
        if name.starts_with('_') {
            a.value.as_ref()?;
            continue;
        }
        if !decl.input && redaction(name).1 {
            return None;
        }
        if decl.input {
            if record.leaves.len() >= 512 {
                return None;
            }
            parameter(
                name,
                Some(&a.annotation),
                decl.default,
                "keyword_only",
                aliases,
                &mut Vec::new(),
                &mut record.leaves,
            );
            let leaf = record.leaves.last_mut()?;
            leaf.control?;
            if decl.factory.is_some() {
                leaf.required = false;
                leaf.literal_default = Some("list[str]");
                leaf.default = Some("[]".into());
                leaf.reason = "Empty list by default".into();
            }
        }
        record.columns.push(OutputField {
            description: description(),
            name: name.into(),
            kind: if matches!(kind, "choice" | "enum") {
                "str"
            } else {
                kind
            }
            .into(),
            fields: None,
        });
    }
    record.list_cost = record
        .columns
        .iter()
        .map(|f| 128 + f.name.len() + f.description.as_ref().map_or(0, String::len))
        .sum();
    (pending.is_empty() && !record.leaves.is_empty()).then_some(record)
}

// Account for repeated type references and long prefixes before allocating.
// Charge the complete module so targeted inspection agrees with discovery.
fn cost(record: &Record, prefix: &str) -> usize {
    fn leaf(f: &StaticField) -> usize {
        256 + f.item_fields.iter().map(leaf).sum::<usize>()
            + f.name.len()
            + f.default.as_ref().map_or(0, String::len)
            + f.reason.len()
            + f.description.as_ref().map_or(0, String::len)
            + f.annotation.as_ref().map_or(0, String::len)
            + f.choices.iter().map(|s| 24 + s.len()).sum::<usize>()
    }
    record.leaves.iter().map(|f| prefix.len() + leaf(f)).sum()
}

pub(super) fn collect<'a>(
    body: &'a [Stmt],
    exports: &Exports<'_>,
    bindings: &mut Option<Names<'a>>,
    aliases: &Aliases,
) -> Records<'a> {
    let mut found = Records::default();
    let mut imported = false;
    let mut temporal = BTreeSet::new();
    let mut field = false;
    let mut hug = false;
    let mut budget = 4 * 1024 * 1024usize;
    let mut list_budget = 4 * 1024 * 1024usize;
    for stmt in body {
        match stmt {
            Stmt::ImportFrom(i) if i.level == 0 => {
                let direct = |name: &str| {
                    i.names
                        .iter()
                        .any(|a| a.name.as_str() == name && a.asname.is_none())
                };
                match i.module.as_deref() {
                    Some("dataclasses") => {
                        imported |= direct("dataclass");
                        field |= direct("field");
                    }
                    Some("datetime") => temporal.extend(
                        ["datetime", "date", "time", "UTC"]
                            .into_iter()
                            .filter(|name| direct(name)),
                    ),
                    _ => {}
                }
            }
            Stmt::Import(i) => {
                hug |= i
                    .names
                    .iter()
                    .any(|a| a.name.as_str() == "hug" && a.asname.is_none());
            }
            Stmt::ClassDef(class) if imported && dataclass(class) => {
                let names = bindings.get_or_insert_with(|| Names::collect(body));
                found.unbound_list = names.unbound("list");
                let name = class.name.as_str();
                if !names.dynamic
                    && names.unique("dataclass")
                    && names.unique(name)
                    && exports.includes(name)
                    && simple_type(name).is_none()
                    && !redaction(name).1
                {
                    if let Some(mut record) = describe(
                        class,
                        &found,
                        names,
                        aliases,
                        &temporal,
                        field && names.unique("field"),
                        &mut budget,
                    ) {
                        if supported_rules(class, &mut record, names, hug) {
                            found.types.insert(name, record);
                        } else if hug && names.unique("hug") {
                            for decorator in &class.decorator_list {
                                if matches!(&decorator.expression,Expr::Call(c) if super::dependencies::recognized(c))
                                {
                                    found.unresolved.push(decorator.range());
                                }
                            }
                        }
                    }
                }
            }
            Stmt::FunctionDef(f) if !found.types.is_empty() => {
                // Separate from complete API evidence. Keep display facts
                // even when literals or generated fields preclude a schema.
                if bindings.as_ref().is_some_and(|n| n.unbound("list")) {
                    if let Some(columns) = f
                        .returns
                        .as_deref()
                        .and_then(|ty| found.list(bare(ty, aliases), aliases, &mut list_budget))
                    {
                        found.lists.insert(f.start(), columns);
                    }
                }
                let mut count = 0;
                let mut leaves = 0;
                for arg in f.parameters.iter() {
                    if let Some(record) = arg
                        .annotation()
                        .map(|ty| bare(ty, aliases))
                        .and_then(|ty| found.earlier(ty).or_else(|| found.row(ty, aliases)))
                    {
                        count += record.records;
                        leaves += record.leaves.len();
                        let Some(rest) = budget.checked_sub(cost(record, arg.name().as_str()))
                        else {
                            return Records::default();
                        };
                        budget = rest;
                    } else if !arg.name().starts_with('_') {
                        leaves += 1;
                    }
                }
                if count > 512 || (count > 0 && leaves > 512) {
                    return Records::default();
                }
            }
            _ => {}
        }
    }
    if hug && !found.types.is_empty() && aliases.hug.is_some() {
        refreshes(body, exports, &mut found, aliases, &mut list_budget);
        found
            .lists
            .retain(|_, rows| rows.page_size.is_none() || !rows.after.is_empty());
    }
    if !found.lists.is_empty() && found.unresolved_refresh.is_empty() {
        if let Some(names) = bindings {
            snapshots(body, exports, names, &mut found, aliases, list_budget);
        }
    }
    found
}

// The cursor belongs to the table, never to a user-editable input.
// Do not discard annotations or effects from non-standard paging options.
fn page_size(f: &ruff_python_ast::StmtFunctionDef) -> Option<u8> {
    let p = &f.parameters;
    if !f.decorator_list.is_empty()
        || !p.posonlyargs.is_empty()
        || p.kwarg.is_some()
        || p.vararg.is_some()
    {
        return None;
    }
    let mut cursor = false;
    let mut size = None;
    for arg in p.args.iter().chain(&p.kwonlyargs) {
        match arg.name().as_str() {
            "cursor"
                if arg.parameter.annotation().is_none()
                    && matches!(arg.default(), Some(Expr::NoneLiteral(_))) =>
            {
                cursor = true
            }
            "limit" if arg.parameter.annotation().is_none() => {
                let Expr::NumberLiteral(n) = arg.default()? else {
                    return None;
                };
                let Number::Int(value) = &n.value else {
                    return None;
                };
                size = Some(value.as_u16().filter(|n| (1..=100).contains(n))? as u8);
            }
            "cursor" | "limit" => return None,
            _ => {}
        }
    }
    cursor.then_some(size).flatten()
}

/// Read direct declarations without importing the module or following aliases.
fn refreshes(
    body: &[Stmt],
    exports: &Exports<'_>,
    records: &mut Records<'_>,
    aliases: &Aliases<'_>,
    budget: &mut usize,
) {
    let mut public = BTreeMap::new();
    let mut paged = BTreeSet::new();
    let mut imported = false;
    for stmt in body {
        match stmt {
            Stmt::Import(i)
                if i.names
                    .iter()
                    .any(|a| a.name.as_str() == "hug" && a.asname.is_none()) =>
            {
                imported = true
            }
            Stmt::FunctionDef(f)
                if exports.includes(&f.name) && exports.remains_function(&f.name) =>
            {
                public.insert(f.name.as_str(), f);
            }
            Stmt::Expr(expr) if imported => {
                let Expr::Call(call) = expr.value.as_ref() else {
                    continue;
                };
                if super::checks::member(call) != Some("refresh")
                    || call.arguments.keywords.len() != 1
                {
                    continue;
                }
                let [Expr::Name(reader)] = call.arguments.args.as_ref() else {
                    continue;
                };
                let Some(f) = public.get(reader.id.as_str()) else {
                    continue;
                };
                if let Some(Expr::Subscript(sub)) = f.returns.as_deref().map(|ty| bare(ty, aliases))
                {
                    if matches!(&*sub.value, Expr::Attribute(a) if a.attr.as_str()=="Page"
                        && matches!(&*a.value, Expr::Name(n) if n.id=="hug"))
                        && aliases.hug.is_some_and(|at| at < f.start())
                    {
                        if !paged.insert(f.start()) {
                            records.lists.remove(&f.start());
                            records.unresolved_refresh.push(call.range());
                            continue;
                        }
                        let (Some(mut rows), Some(limit)) = (
                            records.display(bare(&sub.slice, aliases), budget),
                            page_size(f),
                        ) else {
                            records.unresolved_refresh.push(call.range());
                            continue;
                        };
                        rows.page_size = Some(limit);
                        records.lists.insert(f.start(), rows);
                    }
                }
                let Some(row) = records.lists.get_mut(&f.start()) else {
                    continue;
                };
                let Some(after) = call.arguments.find_keyword("after") else {
                    records.unresolved_refresh.push(call.range());
                    continue;
                };
                let writers = match &after.value {
                    Expr::Tuple(values) => values.elts.as_slice(),
                    value => std::slice::from_ref(value),
                };
                let mut seen = BTreeSet::from([reader.id.as_str()]);
                let count = f.parameters.iter().count();
                let filters = count == 0 || {
                    let (_, fields) = super::signature_with_aliases(f, aliases);
                    fields.len() == count
                        && fields.iter().all(|field| {
                            (row.page_size.is_some()
                                && matches!(field.name.as_str(), "cursor" | "limit"))
                                || field.table_filter()
                        })
                };
                if row.after.is_empty() && filters && !writers.is_empty() && writers.iter().all(
                    |writer| matches!(writer, Expr::Name(w) if public.contains_key(w.id.as_str()) && seen.insert(w.id.as_str())),
                ) {
                    for writer in writers {
                        if let Expr::Name(w) = writer {
                            row.after.push(w.id.to_string());
                        }
                    }
                } else {
                    records.unresolved_refresh.push(call.range());
                }
            }
            _ => {}
        }
    }
}

/// Static candidates only. The live worker verifies the callable and list
/// separately. Never evaluate an expression or assume a read permission.
fn snapshots(
    body: &[Stmt],
    exports: &Exports,
    names: &Names,
    records: &mut Records,
    aliases: &Aliases,
    mut budget: usize,
) {
    let mut lists = BTreeSet::new();
    let mut writers = BTreeMap::<&str, Vec<&str>>::new();
    let mut reads = Vec::new();
    for stmt in body {
        let target = match stmt {
            Stmt::Assign(a) if matches!(&*a.value, Expr::List(_)) && a.targets.len() == 1 => {
                a.targets.first()
            }
            Stmt::AnnAssign(a) if matches!(a.value.as_deref(), Some(Expr::List(_))) => {
                Some(&*a.target)
            }
            _ => None,
        };
        if let Some(Expr::Name(n)) = target {
            if names.unique(n.id.as_str()) {
                lists.insert(n.id.as_str());
            }
        }
        let Stmt::FunctionDef(f) = stmt else { continue };
        let name = f.name.as_str();
        if !exports.includes(name)
            || !exports.remains_function(name)
            || !names.unique(name)
            || !f.decorator_list.is_empty()
            || f.parameters.iter().any(|p| p.name().starts_with('_'))
        {
            continue;
        }
        if f.parameters.iter().next().is_none() && !f.is_async {
            let ret = match f.body.as_slice() {
                [Stmt::Return(r)] => r,
                [Stmt::Expr(d), Stmt::Return(r)] if matches!(&*d.value, Expr::StringLiteral(_)) => {
                    r
                }
                _ => continue,
            };
            if let Some(Expr::Name(global)) = ret.value.as_deref() {
                reads.push((f.start(), global.id.as_str()));
            }
        } else {
            for arg in f.parameters.iter() {
                if let Some(Expr::Name(n)) = arg.annotation().map(|ty| bare(ty, aliases)) {
                    let group = writers.entry(n.id.as_str()).or_default();
                    if group.last().copied() != Some(name) {
                        group.push(name);
                    }
                }
            }
        }
    }
    for (id, global) in reads {
        let Some(row) = records.lists.get_mut(&id) else {
            continue;
        };
        if !row.after.is_empty() || !lists.contains(global) {
            continue;
        }
        let Some(group) = writers.get(row.record.as_str()) else {
            continue;
        };
        for name in group {
            let Some(left) = budget.checked_sub(32 + name.len()) else {
                row.passive_after.clear();
                return;
            };
            budget = left;
            row.passive_after.push((*name).to_owned());
        }
    }
}
