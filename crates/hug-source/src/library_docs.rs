//! Advisory scalar types from explicitly structured parameter documentation.
//! A suggestion never changes the function description or its runtime binding.
use crate::{hide_default, Symbol};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct TypeSuggestion {
    pub name: String,
    pub annotation: &'static str,
    pub style: &'static str,
    /// Another scalar declaration, literal default or suggestion disagrees.
    /// False does not imply the type has been verified.
    pub conflict: bool,
}

fn scalar(text: &str) -> Option<&'static str> {
    match text.trim() {
        "bool" | "boolean" => Some("bool"),
        "int" | "integer" => Some("int"),
        "float" => Some("float"),
        "str" | "string" => Some("str"),
        _ => None,
    }
}

fn sphinx(text: &str) -> Option<(&str, &str)> {
    if let Some(pair) = text.strip_prefix(":type ") {
        return pair.split_once(':');
    }
    let (typed, _) = text.strip_prefix(":param ")?.split_once(':')?;
    let (ty, name) = typed.split_once(' ')?;
    Some((name, ty))
}

fn google(text: &str) -> Option<(&str, &str)> {
    let (head, _) = text.split_once("):")?;
    head.split_once(" (")
}

/// Read a bounded docstring, retain only public parameter names and closed
/// type/style vocabularies. No prose, defaults or expressions are copied.
pub fn suggestions(symbol: &Symbol) -> Vec<TypeSuggestion> {
    let doc = &symbol.docstring;
    if !symbol.public || doc.len() > 64 * 1024 {
        return vec![];
    }
    let fields: BTreeMap<_, _> = symbol
        .fields
        .iter()
        .filter(|f| {
            !f.name.starts_with('_')
                && !f.name.contains('.')
                && !hide_default(&f.name)
                && matches!(
                    f.binding,
                    "positional_only" | "positional_or_keyword" | "keyword_only"
                )
        })
        .map(|f| (f.name.as_str(), f))
        .collect();
    let mut found = BTreeMap::<_, BTreeSet<_>>::new();
    let mut record = |name: &str, ty: &str, style| {
        let ty = ty.trim().strip_suffix(", optional").unwrap_or(ty);
        if let (Some(field), Some(ty)) = (fields.get(name.trim()), scalar(ty)) {
            found
                .entry(field.name.as_str())
                .or_default()
                .insert((ty, style));
        }
    };

    // Python's opening docstring line may begin immediately after the quotes.
    let margin = doc
        .lines()
        .skip(1)
        .filter(|line| !line.trim().is_empty())
        .map(|line| line.len() - line.trim_start().len())
        .min()
        .unwrap_or_default();
    let mut lines = doc.lines().enumerate().peekable();
    let mut args_indent = None;
    let mut parameter_indent = None;
    let mut numpy = false;
    let mut fenced = false;
    while let Some((index, line)) = lines.next() {
        let text = line.trim();
        if text.starts_with("```") || text.starts_with("~~~") {
            fenced = !fenced;
            continue;
        }
        if fenced || text.is_empty() {
            continue;
        }
        let indent = line.len() - line.trim_start().len();
        if args_indent.is_some_and(|header| indent > header) {
            if *parameter_indent.get_or_insert(indent) == indent {
                if let Some((name, ty)) = google(text) {
                    record(name, ty, "google");
                }
            }
            continue;
        }
        if index != 0 && indent > margin {
            continue;
        }
        args_indent = matches!(text, "Args:" | "Arguments:").then_some(indent);
        parameter_indent = None;
        if lines.peek().is_some_and(|(_, next)| {
            let underline = next.trim();
            underline.len() >= 3 && underline.bytes().all(|c| c == b'-')
        }) {
            numpy = text == "Parameters";
            lines.next();
        } else if let Some((name, ty)) = sphinx(text) {
            record(name, ty, "sphinx");
        } else if numpy {
            if let Some((names, ty)) = text.split_once(" : ") {
                for name in names.split(',') {
                    record(name, ty, "numpy");
                }
            }
        }
    }
    let mut result = vec![];
    for field in &symbol.fields {
        let Some(entries) = found.get(field.name.as_str()) else {
            continue;
        };
        let declared = field
            .annotation
            .as_deref()
            .and_then(|ty| scalar(ty.trim_end_matches(" | None")));
        for &(annotation, style) in entries {
            result.push(TypeSuggestion {
                name: field.name.clone(),
                annotation,
                style,
                conflict: declared.is_some_and(|ty| ty != annotation)
                    || entries.iter().any(|(ty, _)| *ty != annotation),
            });
        }
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::symbols_from_text;
    use std::path::Path;

    fn parse(doc: &str) -> Symbol {
        let code = format!(
            r#"raise RuntimeError()
def normalize(size, /, radius: float, *, clip=False, password="", _actor=None, **options):
    """{doc}"""
"#
        );
        symbols_from_text(Path::new("lib.py"), &code)
            .unwrap()
            .remove(0)
    }

    #[test]
    fn opening_google_header_supports_only_immediate_children() {
        let f = parse("Args:\n        size (int): Count\n            radius (bool): nested text");
        let hints = suggestions(&f);
        assert_eq!(hints.len(), 1);
        assert_eq!(hints[0].name, "size");
    }

    #[test]
    fn google_fields_preserve_signature_order_and_leave_controls_untouched() {
        let f = parse("Scale.\n\n    Args:\n        clip (bool): Clip\n        size (int): Scale\n        radius (float, optional): Radius\n    Returns:\n        size (str): Ignore");
        let hints = suggestions(&f);
        assert_eq!(hints.len(), 3);
        assert!(hints.iter().all(|s| s.style == "google" && !s.conflict));
        assert_eq!(hints[0].name, "size");
        assert_eq!(hints[0].annotation, "int");
        assert!(f.fields[0].annotation.is_none() && f.fields[0].control.is_none());
    }

    #[test]
    fn numpy_and_sphinx_keep_disagreements_visible() {
        let f = parse("Parameters\n    ----------\n    size, radius : float\n        size : bool\n    Returns\n    -------\n    size : bool\n    :type size: int\n    :param str clip: why\n    :type clip: str");
        let hints = suggestions(&f);
        assert_eq!(hints.len(), 4);
        assert_eq!(hints[0].style, "numpy");
        assert_eq!(hints[1].style, "sphinx");
        assert!(hints[0].conflict && hints[1].conflict);
        assert!(!hints[2].conflict);
        assert!(hints[3].conflict);
    }

    #[test]
    fn ignore_prose_code_unrelated_private_and_unsupported_inputs() {
        let f = parse("size (int): prose\n    :type _actor: str\n    :type password: str\n    :type missing: int\n    :type options: int\n    :type size: int or str\n    :type radius: factory()\n    ```\n    :type clip: bool\n    ```");
        assert!(suggestions(&f).is_empty());
        assert!(suggestions(&parse(&format!(":type size: int\n{}", "x".repeat(65536)))).is_empty());
    }
}
