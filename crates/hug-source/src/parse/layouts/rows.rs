//! Verified references between a row and a named, scalar correction form.
use super::{literal, LayoutNode, Scope, StaticField};
use ruff_python_ast::{Expr, StmtFunctionDef};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RowEdit {
    pub form: String,
    pub identity: String,
    pub revision: String,
    /// Form input to displayed table column.
    pub fields: BTreeMap<String, String>,
}

impl LayoutNode {
    /// Public inputs on a named correction candidate. Never grants write access.
    pub fn row_inputs(&self) -> Option<&[StaticField]> {
        self.binding.as_ref()?;
        let inputs = self.form_fields();
        (inputs.len() >= 3
            && inputs.iter().all(|f| {
                !f.name.contains('.')
                    && !f.name.starts_with('_')
                    && !f.reference
                    && matches!(f.control, Some("text" | "number" | "select"))
                    && f.duration_unit.is_none()
            }))
        .then_some(inputs)
    }
}

impl RowEdit {
    /// Mirror the public projection required by Form.from_row and page binding.
    pub fn matches(&self, form: &LayoutNode, table: &LayoutNode) -> bool {
        let Some(inputs) = form.row_inputs() else {
            return false;
        };
        if table.kind != "table"
            || form.binding.as_ref() != Some(&self.form)
            || self.fields.len() + 2 != inputs.len()
            || self.identity == self.revision
        {
            return false;
        }
        let mut columns = BTreeSet::new();
        inputs.iter().all(|f| {
            let column = if f.name == self.identity || f.name == self.revision {
                if !f.choices.is_empty() {
                    return false;
                }
                &f.name
            } else if let Some(col) = self.fields.get(&f.name) {
                col
            } else {
                return false;
            };
            table.fields.contains(column) && columns.insert(column)
        })
    }
}
impl Scope<'_> {
    pub(super) fn row_edit(&self, expr: &Expr, table: &LayoutNode) -> Option<RowEdit> {
        let Expr::Call(call) = expr else { return None };
        let Expr::Attribute(method) = call.func.as_ref() else {
            return None;
        };
        let Expr::Name(binding) = method.value.as_ref() else {
            return None;
        };
        let args = &call.arguments;
        if method.attr.as_str() != "from_row" || !args.args.is_empty() || args.keywords.len() != 3 {
            return None;
        }
        let form = binding.id.as_str();
        let Expr::Dict(mapping) = &args.find_keyword("fields")?.value else {
            return None;
        };
        let mut fields = BTreeMap::new();
        for item in &mapping.items {
            if fields
                .insert(literal(item.key.as_ref()?)?, literal(&item.value)?)
                .is_some()
            {
                return None;
            }
        }
        let edit = RowEdit {
            form: form.to_owned(),
            identity: literal(&args.find_keyword("identity")?.value)?,
            revision: literal(&args.find_keyword("revision")?.value)?,
            fields,
        };
        edit.matches(self.locals.get(form)?, table).then_some(edit)
    }
    pub(super) fn events(&self, expr: &Expr) -> Option<String> {
        let events = match expr {
            Expr::Tuple(t) if !t.elts.is_empty() => t.elts.as_slice(),
            _ => std::slice::from_ref(expr),
        };
        let mut seen = BTreeSet::new();
        events
            .iter()
            .map(|item| {
                let Expr::Attribute(attr) = item else {
                    return None;
                };
                let Expr::Name(form) = attr.value.as_ref() else {
                    return None;
                };
                (attr.attr.as_str() == "success"
                    && self.locals.get(form.id.as_str())?.kind == "form"
                    && seen.insert(form.id.as_str()))
                .then(|| format!("{}.success", form.id))
            })
            .collect::<Option<Vec<_>>>()
            .map(|v| v.join(", "))
    }
}

// Never evaluate the predicate or copy its text into the layout.
pub(super) fn plain_or_constrained(f: &StmtFunctionDef) -> bool {
    f.decorator_list.iter().all(|d| {
        let Expr::Call(c) = &d.expression else {
            return false;
        };
        if super::super::dependencies::literal(c).is_some() {
            return true;
        }
        super::checks::member(c) == Some("require")
            && matches!(
                c.arguments.args.as_slice(),
                [Expr::Lambda(_) | Expr::Name(_)]
            )
            && c.arguments.keywords.len() == 2
            && ["field", "message"].iter().all(|k| {
                c.arguments
                    .find_keyword(k)
                    .and_then(|kw| literal(&kw.value))
                    .is_some()
            })
    })
}

// Allow a guarded page to mention the actor without projecting any text or
// making this placement editable. Expressions and formatting stay opaque.
pub(super) fn actor_text(value: &Expr) -> bool {
    use ruff_python_ast::InterpolatedStringElement::{Interpolation, Literal};
    let Expr::FString(f) = value else {
        return false;
    };
    let mut count = 0;
    for el in f.value.elements() {
        match el {
            Literal(_) => (),
            Interpolation(i)
                if i.format_spec.is_none()
                    && i.debug_text.is_none()
                    && matches!(i.expression.as_ref(),Expr::Name(n) if n.id=="_actor") =>
            {
                count += 1
            }
            _ => return false,
        }
    }
    count == 1
}
