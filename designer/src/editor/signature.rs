//! Convert explicit control choices into hug's typed function proposal.
//! Values arrive as text so integer defaults never pass through a JS float.
use hug_author::stubs::{self, Field, Kind, Stub};
use hug_render::preview;
use serde::Deserialize;
use serde_json::{json, Value};
use std::path::Path;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Signature {
    pub path: String,
    pub name: String,
    fields: Vec<Input>,
    result: Option<Type>,
}

#[derive(Clone, Copy, Deserialize)]
enum Type {
    #[serde(rename = "str")]
    Text,
    #[serde(rename = "int")]
    Integer,
    #[serde(rename = "float")]
    Float,
    #[serde(rename = "bool")]
    Boolean,
    #[serde(rename = "list[str]")]
    Strings,
}

impl From<Type> for Kind {
    fn from(value: Type) -> Self {
        match value {
            Type::Text => Self::Text,
            Type::Integer => Self::Integer,
            Type::Float => Self::Float,
            Type::Boolean => Self::Boolean,
            Type::Strings => Self::Strings,
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    name: String,
    kind: Type,
    nullable: bool,
    initial: Initial,
    #[serde(default)]
    choices: Option<Vec<String>>,
}

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "lowercase", deny_unknown_fields)]
enum Initial {
    Required,
    None,
    Value { value: String },
}

impl Input {
    fn field(&self) -> Result<Field, String> {
        let default = match &self.initial {
            Initial::Required => None,
            Initial::None if self.nullable => Some(Value::Null),
            Initial::None => return Err("Allow None before using it as a default.".into()),
            Initial::Value { value } => Some(match self.kind {
                Type::Text => Value::String(value.clone()),
                Type::Boolean => Value::Bool(match value.as_str() {
                    "true" => true,
                    "false" => false,
                    _ => return Err("Select true or false.".into()),
                }),
                Type::Integer => json!(value
                    .parse::<i64>()
                    .map_err(|_| "Enter a whole number in the signed 64-bit range.")?),
                Type::Float => {
                    let n = value
                        .parse::<f64>()
                        .ok()
                        .filter(|n| n.is_finite())
                        .ok_or("Enter a finite number.")?;
                    json!(n)
                }
                Type::Strings => {
                    return Err("Use a required list or allow None as its default.".into())
                }
            }),
        };
        Ok(Field {
            name: self.name.clone(),
            kind: self.kind.into(),
            nullable: self.nullable,
            default,
        })
    }
}

pub(super) fn generate(signature: &Signature) -> Result<Stub, String> {
    let fields = signature
        .fields
        .iter()
        .enumerate()
        .map(|(i, input)| input.field().map_err(|e| format!("Input {}. {e}", i + 1)))
        .collect::<Result<Vec<_>, _>>()?;
    let choices = signature
        .fields
        .iter()
        .filter_map(|field| Some((field.name.clone(), field.choices.clone()?)))
        .collect();
    stubs::generate_with_choices(
        &signature.name,
        &fields,
        signature.result.map(Into::into),
        &choices,
    )
}

pub(super) fn body_line(stub: &Stub) -> usize {
    1 + stub.source[..stub.body.start]
        .bytes()
        .filter(|c| *c == b'\n')
        .count()
}

pub(super) fn symbol(signature: &Signature, stub: &Stub) -> Result<hug_source::Symbol, String> {
    let symbols = hug_source::symbols_from_text(Path::new(&signature.path), &stub.source)?;
    let [symbol]: [hug_source::Symbol; 1] = symbols
        .try_into()
        .map_err(|_| "Check the generated function.")?;
    if !symbol.public || symbol.name != signature.name {
        return Err("Choose a public function name.".into());
    }
    Ok(symbol)
}

pub(super) fn describe(signature: &Signature, stub: &Stub) -> Result<Value, String> {
    let symbol = &symbol(signature, stub)?;
    let html = preview::render(symbol, &preview::candidate(symbol, "")?)?;
    // Project the generated Python through the same controls as a saved form.
    let names = symbol
        .fields
        .iter()
        .map(|field| field.name.clone())
        .collect::<Vec<_>>();
    let mut result =
        json!({"html":html,"source":stub.source,"name":symbol.name,"body_line":body_line(stub)});
    result["form"] = super::form_model(symbol, &names, json!({}));
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn shipping() -> Signature {
        serde_json::from_value(json!({"path":"actions.py","name":"calculate_shipping","fields":[
            {"name":"weight","kind":"float","nullable":false,"initial":{"kind":"required"}},
            {"name":"international","kind":"bool","nullable":false,"initial":{"kind":"value","value":"false"}}
        ],"result":"float"})).unwrap()
    }
    #[test]
    fn shipping_signature_predicts_controls_but_has_no_implementation() {
        let form = shipping();
        let stub = generate(&form).unwrap();
        assert_eq!(stub.source,"def calculate_shipping(\n    *,\n    weight: float,\n    international: bool = False,\n) -> float:\n    raise NotImplementedError\n");
        let view = describe(&form, &stub).unwrap();
        assert_eq!(view["body_line"], 6);
        let native = &view["form"];
        assert_eq!(native["name"], "calculate_shipping");
        assert_eq!(
            native["defaults"]["order"]["value"],
            json!(["weight", "international"])
        );
        assert_eq!(native["fields"][0]["control"], "number");
        assert_eq!(native["fields"][1]["control"], "checkbox");
        assert_eq!(native["overrides"], json!({}));
        let html = view["html"].as_str().unwrap();
        assert!(html.contains(r#"type="text" inputmode="decimal""#));
        assert!(html.contains(r#"type="checkbox""#));
        assert!(!html.contains("<form"));
    }
    #[test]
    fn distinguish_absent_null_and_literal_defaults() {
        let mut form = shipping();
        let first = &mut form.fields[0];
        first.kind = Type::Text;
        first.initial = Initial::Value {
            value: "None".into(),
        };
        assert!(generate(&form)
            .unwrap()
            .source
            .contains("weight: str = \"None\""));
        form.fields[0].initial = Initial::None;
        assert!(generate(&form).is_err());
        form.fields[0].nullable = true;
        assert!(generate(&form)
            .unwrap()
            .source
            .contains("weight: str | None = None"));
        form.fields[0].initial = Initial::Required;
        assert!(generate(&form)
            .unwrap()
            .source
            .contains("weight: str | None,"));
    }
    #[test]
    fn invalid_types_duplicate_names_and_untrusted_expressions_fail() {
        let mut form = shipping();
        for value in ["NaN", "Infinity", "1.0 + 2", "import os"] {
            form.fields[0].initial = Initial::Value {
                value: value.into(),
            };
            assert!(generate(&form).is_err());
        }
        form.fields[0].initial = Initial::Required;
        form.fields[0].name = "international".into();
        assert!(generate(&form).is_err());
        form.fields[0].name = "weight".into();
        form.name = "call(): pass #".into();
        assert!(generate(&form).is_err());
        assert!(serde_json::from_value::<Signature>(
            json!({"path":"file.py","name":"x","fields":[],"result":"any","source":"pass"})
        )
        .is_err());
    }
}
