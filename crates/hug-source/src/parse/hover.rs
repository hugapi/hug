//! A value-free view of the same public parameters used by source inspection.

use super::{aliases, exports::Exports, files, signature_with_aliases, surfaces};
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
pub(super) fn collect<'a>(
    body: &'a [Stmt],
    exports: &Exports<'a>,
    mut check_file: impl FnMut(&'a str, ruff_text_size::TextRange, &crate::StaticField),
) -> Vec<FieldHover> {
    let mut bindings = None;
    let hints = aliases::collect(body, exports, &mut bindings);
    let mut registrations = None;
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
        let mut names = function
            .parameters
            .iter()
            .map(|p| p.name())
            .filter(|id| !id.starts_with('_'))
            .peekable();
        let mut fields = signature_with_aliases(function, &hints).1;
        if fields.iter().any(|f| f.file.is_some()) {
            let registered = registrations
                .get_or_insert_with(|| surfaces::collect(body, &mut bindings))
                .get(name)
                .is_some_and(|items| !items.is_empty());
            files::restrict(&mut fields, registered);
        }
        for field in fields {
            let root = field.name.split('.').next().unwrap();
            while names.peek().is_some_and(|id| id.as_str() != root) {
                names.next();
            }
            let Some(id) = names.peek() else { break };
            if field.has_file_hint() {
                check_file(name, id.range(), &field);
            }
            result.push(FieldHover {
                span: id.start().to_usize()..id.end().to_usize(),
                name: field.name,
                required: field.required,
                binding: field.binding,
                control: field.control,
                reason: if field.control == Some("file") && super::requires_private_input(function) {
                    crate::PRIVATE_INPUT_GUIDANCE.into()
                } else if field.control == Some("file") {
                    "Use hug ui on this unregistered function. Submit sends the selected file as bytes.".into()
                } else if field.choices.is_empty() {
                    field.reason
                } else {
                    "Literal annotation (choices omitted)".into()
                },
            });
        }
    }
    result
}
