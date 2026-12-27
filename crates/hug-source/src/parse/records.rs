//! Only expand complete, earlier, plain dataclass declarations. No evaluation,
//! constructor calls or speculative expansion of a partially known record.
use super::{
    aliases::Aliases, bindings::Names, exports::Exports, parameter, redaction, simple_type,
};
use crate::StaticField;
use ruff_python_ast::{Expr, Number, Stmt, StmtClassDef};
use ruff_text_size::{Ranged, TextSize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Default)]
pub(super) struct Records<'a>(BTreeMap<&'a str, Record>);

struct Record {
    end: TextSize,
    leaves: Vec<StaticField>,
    records: usize,
    depth: usize,
}

impl Records<'_> {
    fn earlier(&self, ty: &Expr) -> Option<&Record> {
        let Expr::Name(id) = ty else { return None };
        self.0.get(id.id.as_str()).filter(|r| r.end < ty.start())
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
                    field
                })
                .collect(),
        )
    }
}

pub(super) fn plain(class: &StmtClassDef) -> bool {
    if class.type_params.is_some() || class.arguments.is_some() {
        return false;
    }
    let [decorator] = class.decorator_list.as_slice() else {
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

fn describe(
    class: &StmtClassDef,
    known: &Records,
    names: &Names,
    aliases: &Aliases,
    datetime: bool,
    budget: &mut usize,
) -> Option<Record> {
    let mut record = Record {
        end: class.end(),
        leaves: Vec::new(),
        records: 1,
        depth: 1,
    };
    let mut seen = BTreeSet::new();
    let mut optional = false;
    for (index, stmt) in class.body.iter().enumerate() {
        if index == 0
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
        if !a.simple || !seen.insert(name) || (optional && a.value.is_none()) {
            return None;
        }
        optional |= a.value.is_some();
        let ty = a.annotation.as_ref();
        if let Some(child) = known.earlier(ty) {
            if optional || name.starts_with('_') || redaction(name).1 {
                return None;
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
        let kind = match resolved {
            Expr::Name(n) if n.id == "datetime" && datetime => "datetime",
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
            _ if aliases.trusted_text(base) && super::text_metadata(base).is_some() => "str",
            _ => super::bounds::read(base, aliases)?.scalar,
        };
        if let Some(default) = a.value.as_deref() {
            let valid = match (kind, default) {
                (_, Expr::NoneLiteral(_)) => matches!(ty, Expr::BinOp(_)),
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
        if record.leaves.len() >= 512 {
            return None;
        }
        parameter(
            name,
            Some(ty),
            a.value.as_deref(),
            "keyword_only",
            aliases,
            &mut Vec::new(),
            &mut record.leaves,
        );
        record.leaves.last()?.control?;
    }
    (!record.leaves.is_empty()).then_some(record)
}

// Account for repeated type references and long prefixes before allocating.
// Charge the complete module so targeted inspection agrees with discovery.
fn cost(record: &Record, prefix: &str) -> usize {
    record
        .leaves
        .iter()
        .map(|f| {
            256 + prefix.len()
                + f.name.len()
                + f.default.as_ref().map_or(0, String::len)
                + f.reason.len()
                + f.annotation.as_ref().map_or(0, String::len)
                + f.choices.iter().map(|s| 24 + s.len()).sum::<usize>()
        })
        .sum()
}

pub(super) fn collect<'a>(
    body: &'a [Stmt],
    exports: &Exports<'_>,
    bindings: &mut Option<Names<'a>>,
    aliases: &Aliases,
) -> Records<'a> {
    let mut found = Records::default();
    let mut imported = false;
    let mut datetime = false;
    let mut budget = 4 * 1024 * 1024usize;
    for stmt in body {
        match stmt {
            Stmt::ImportFrom(i)
                if i.level == 0
                    && i.module.as_deref() == Some("dataclasses")
                    && i.names
                        .iter()
                        .any(|a| a.name.as_str() == "dataclass" && a.asname.is_none()) =>
            {
                imported = true
            }
            Stmt::ImportFrom(i)
                if i.level == 0
                    && i.module.as_deref() == Some("datetime")
                    && i.names
                        .iter()
                        .any(|a| a.name.as_str() == "datetime" && a.asname.is_none()) =>
            {
                datetime = true
            }
            Stmt::ClassDef(class) if imported && plain(class) => {
                let names = bindings.get_or_insert_with(|| Names::collect(body));
                let name = class.name.as_str();
                if !names.dynamic
                    && names.unique("dataclass")
                    && names.unique(name)
                    && exports.includes(name)
                    && simple_type(name).is_none()
                    && !redaction(name).1
                {
                    if let Some(record) = describe(
                        class,
                        &found,
                        names,
                        aliases,
                        datetime && names.unique("datetime"),
                        &mut budget,
                    ) {
                        found.0.insert(name, record);
                    }
                }
            }
            Stmt::FunctionDef(f) if !found.0.is_empty() => {
                let mut count = 0;
                let mut leaves = 0;
                for arg in f.parameters.iter() {
                    if let Some(record) = arg.annotation().and_then(|ty| found.earlier(ty)) {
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
    found
}
