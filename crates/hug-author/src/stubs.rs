//! Draft a single module-level function. No imports, file access or dispatch.
use crate::{identifier, quoted};
use hug_source::ByteSpan;
use serde_json::Value;
use std::fmt::Write;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    Text,
    Integer,
    Float,
    Boolean,
    Strings,
}

impl Kind {
    fn python(self) -> &'static str {
        match self {
            Self::Text => "str",
            Self::Integer => "int",
            Self::Float => "float",
            Self::Boolean => "bool",
            Self::Strings => "list[str]",
        }
    }

    fn input(self) -> hug_core::Kind {
        match self {
            Self::Text => hug_core::Kind::Text,
            Self::Integer => hug_core::Kind::Integer,
            Self::Float => hug_core::Kind::Float,
            Self::Boolean => hug_core::Kind::Boolean,
            Self::Strings => hug_core::Kind::Strings,
        }
    }
}

pub struct Field {
    pub name: String,
    pub kind: Kind,
    pub nullable: bool,
    /// None means required. Some(Value::Null) means an explicit Python None.
    pub default: Option<Value>,
}

#[derive(Debug)]
pub struct Stub {
    pub source: String,
    /// UTF-8 byte offsets of the placeholder statement, excluding indentation.
    pub body: ByteSpan,
}

fn default_literal(kind: Kind, value: &Value) -> Result<String, String> {
    // Already checked by hug_core. Mutable defaults have no safe spelling here.
    Ok(match value {
        Value::Null => "None".into(),
        Value::Bool(true) => "True".into(),
        Value::Bool(false) => "False".into(),
        Value::String(value) => quoted(value),
        Value::Number(n) if kind == Kind::Float => {
            if !n.is_f64() && !n.as_i64().is_some_and(|i| i.unsigned_abs() <= 1 << 53) {
                return Err("Use a float or an integer default between -2^53 and 2^53.".into());
            }
            format!("{:?}", n.as_f64().unwrap())
        }
        Value::Number(n) => n.to_string(),
        _ => return Err("Use a required list or choose a nullable list with default None.".into()),
    })
}

/// Leave the return annotation to the developer.
pub fn generate(name: &str, fields: &[Field]) -> Result<Stub, String> {
    draft(name, fields, None)
}

/// Include a return annotation selected by the developer.
///
/// ```
/// use hug_author::stubs::{generate_typed, Field, Kind};
/// let fields = [
///     Field { name: "weight".into(), kind: Kind::Float, nullable: false, default: None },
///     Field { name: "international".into(), kind: Kind::Boolean,
///             nullable: false, default: Some(false.into()) },
/// ];
/// let draft = generate_typed("calculate_shipping", &fields, Kind::Float).unwrap();
/// assert_eq!(&draft.source[draft.body.start..draft.body.end], "raise NotImplementedError");
/// ```
pub fn generate_typed(name: &str, fields: &[Field], result: Kind) -> Result<Stub, String> {
    draft(name, fields, Some(result))
}

fn draft(name: &str, fields: &[Field], result: Option<Kind>) -> Result<Stub, String> {
    if !identifier(name)
        || matches!(
            name,
            "str" | "list" | "int" | "bool" | "float" | "NotImplementedError"
        )
    {
        return Err(
            "Use a public Python function name that avoids built-in types and NotImplementedError."
                .into(),
        );
    }
    if fields.len() > 512 {
        return Err("Use at most 512 inputs.".into());
    }
    let mut plan = hug_core::Plan {
        name: name.into(),
        doc: String::new(),
        fields: vec![],
    };
    let mut source = format!("def {name}(");
    if !fields.is_empty() {
        source.push_str("\n    *,\n");
    }
    for (index, field) in fields.iter().enumerate() {
        if !identifier(&field.name) || field.name == "NotImplementedError" {
            return Err(format!(
                "Input {} needs a public Python name other than NotImplementedError.",
                index + 1
            ));
        }
        let input = hug_core::Field {
            name: field.name.clone(),
            kind: field.kind.input(),
            keyword_only: true,
            nullable: field.nullable,
            default: field.default.clone(),
        };
        input.validate_default()?;
        plan.fields.push(input);
        write!(source, "    {}: {}", field.name, field.kind.python()).unwrap();
        if field.nullable {
            source.push_str(" | None");
        }
        if let Some(default) = &field.default {
            source.push_str(" = ");
            source.push_str(&default_literal(field.kind, default)?);
        }
        source.push_str(",\n");
    }
    plan.check_flags()?;
    source.push(')');
    if let Some(kind) = result {
        write!(source, " -> {}", kind.python()).unwrap();
    }
    source.push_str(":\n    ");
    let start = source.len();
    source.push_str("raise NotImplementedError");
    let body = ByteSpan {
        start,
        end: source.len(),
    };
    source.push('\n');

    let analysis = hug_source::analyze_editor(&source);
    if !analysis.diagnostics.is_empty() || analysis.fields.len() != fields.len() {
        return Err("Cannot verify the generated function. Check names and defaults.".into());
    }
    if let Some(input) = analysis.fields.iter().find(|f| f.control.is_none()) {
        return Err(format!(
            "{} requires a custom interface. Keep secrets out of generated source.",
            input.name
        ));
    }
    Ok(Stub { source, body })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn field(name: &str, kind: Kind, nullable: bool, default: Option<Value>) -> Field {
        Field {
            name: name.into(),
            kind,
            nullable,
            default,
        }
    }

    #[test]
    fn preserves_order_and_distinguishes_nullable_from_omittable() {
        let draft = generate_typed(
            "quote",
            &[
                field("international", Kind::Boolean, false, Some(json!(false))),
                field("weight", Kind::Float, false, None),
                field("discount", Kind::Integer, true, None),
                field("tags", Kind::Strings, true, Some(Value::Null)),
            ],
            Kind::Float,
        )
        .unwrap();
        assert_eq!(draft.source, "def quote(\n    *,\n    international: bool = False,\n    weight: float,\n    discount: int | None,\n    tags: list[str] | None = None,\n) -> float:\n    raise NotImplementedError\n");
        let parsed = hug_source::analyze_editor(&draft.source);
        assert!(parsed.diagnostics.is_empty());
        assert!(parsed.fields.iter().all(|f| f.binding == "keyword_only"));
        assert_eq!(
            parsed.fields.iter().map(|f| f.required).collect::<Vec<_>>(),
            [false, true, true, false]
        );
    }

    #[test]
    fn literal_is_one_argument_and_body_span_selects_only_the_placeholder() {
        let text = "Café 📦\"\\\n):\n    dangerous()\r\0";
        let draft = generate(
            "label",
            &[field("text", Kind::Text, false, Some(json!(text)))],
        )
        .unwrap();
        assert!(draft
            .source
            .contains(r#""Café 📦\"\\\n):\n    dangerous()\r\u0000""#));
        let target = draft.body.start..draft.body.end;
        assert_eq!(&draft.source[target.clone()], "raise NotImplementedError");
        let mut edited = draft.source;
        edited.replace_range(target, "return text");
        let parsed = hug_source::analyze_editor(&edited);
        assert!(parsed.diagnostics.is_empty());
        assert_eq!(parsed.fields.len(), 1);
        assert!(edited.ends_with("\n    return text\n"));
    }

    #[test]
    fn empty_signature_and_scalar_defaults_are_ordinary_python() {
        assert_eq!(
            generate("ping", &[]).unwrap().source,
            "def ping():\n    raise NotImplementedError\n"
        );
        let draft = generate(
            "adjust",
            &[
                field("factor", Kind::Float, false, Some(json!(1))),
                field("count", Kind::Integer, false, Some(json!(-1))),
                field("enabled", Kind::Boolean, true, Some(json!(true))),
            ],
        )
        .unwrap();
        assert!(draft.source.contains("factor: float = 1.0,"));
        assert!(draft.source.contains("count: int = -1,"));
        assert!(draft.source.contains("enabled: bool | None = True,"));
        assert_eq!(hug_source::analyze_editor(&draft.source).fields.len(), 3);
    }

    #[test]
    fn rejects_private_names_reserved_words_and_overlapping_flags() {
        for name in [
            "",
            "_actor",
            "class",
            "a.b",
            "x): pass",
            "NotImplementedError",
        ] {
            assert!(generate(name, &[]).is_err());
            assert!(generate("quote", &[field(name, Kind::Text, false, None)]).is_err());
        }
        assert!(generate("int", &[]).is_err());
        let flag = || field("gift", Kind::Boolean, true, Some(json!(false)));
        for name in ["gift", "no_gift", "null_gift", "help"] {
            assert!(generate("quote", &[flag(), field(name, Kind::Text, false, None)]).is_err());
        }
    }

    #[test]
    fn invalid_defaults_and_protected_inputs_never_appear_in_errors() {
        for invalid in [
            field("password", Kind::Text, false, Some(json!("private value"))),
            field("count", Kind::Integer, false, Some(json!("private value"))),
            field("amount", Kind::Integer, false, Some(json!(u64::MAX))),
            field(
                "scale",
                Kind::Float,
                false,
                Some(json!(9007199254740993_i64)),
            ),
            field("count", Kind::Integer, false, Some(Value::Null)),
            field("enabled", Kind::Boolean, false, Some(json!(1))),
            field("tags", Kind::Strings, false, Some(json!([]))),
        ] {
            let err = generate("adjust", &[invalid]).unwrap_err();
            assert!(!err.contains("private value"));
        }
    }
}
