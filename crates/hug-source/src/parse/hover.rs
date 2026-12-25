//! A value-free view of the same public parameters used by source inspection.

use super::{aliases, exports::Exports, signature_with_aliases};
use ruff_python_ast::Stmt;
use ruff_text_size::Ranged;
use std::{collections::BTreeSet, ops::Range};

/// Byte offsets refer to the parameter identifier in the supplied buffer.
/// No source snippets, docstrings, choices or default values are retained.
pub struct FieldHover {
    pub span: Range<usize>,
    pub name: String,
    pub required: bool,
    pub binding: &'static str,
    pub control: Option<&'static str>,
    pub reason: String,
}

/// Return declarations in source order. Never guess a target if discovery
/// would refuse to select one from the same source.
pub(super) fn collect(body: &[Stmt], exports: &Exports<'_>) -> Vec<FieldHover> {
    let hints = aliases::collect(body, exports, &mut None);
    let mut functions = BTreeSet::new();
    let mut result = Vec::new();
    for stmt in body {
        let Stmt::FunctionDef(function) = stmt else {
            continue;
        };
        let name = function.name.as_str();
        if !exports.includes(name) || !exports.remains_function(name) {
            continue;
        }
        if !functions.insert(name) {
            return Vec::new();
        }
        let names = function
            .parameters
            .iter()
            .map(|p| p.name())
            .filter(|id| !id.starts_with('_'));
        for (id, field) in names.zip(signature_with_aliases(function, &hints).1) {
            debug_assert_eq!(id.as_str(), field.name);
            result.push(FieldHover {
                span: id.start().to_usize()..id.end().to_usize(),
                name: field.name,
                required: field.required,
                binding: field.binding,
                control: field.control,
                reason: if field.choices.is_empty() {
                    field.reason
                } else {
                    "Literal annotation (choices omitted)".into()
                },
            });
        }
    }
    result
}
