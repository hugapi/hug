//! JSON is a transport. Validation and defaults belong to the live plan.
use hug_core::{Inputs, Kind, Plan};
use serde::{
    de::{Error, MapAccess, Visitor},
    Deserializer,
};
use serde_json::{json, Value};
use std::fmt;

pub fn parse(bytes: &[u8]) -> serde_json::Result<Inputs> {
    struct Object;
    impl<'de> Visitor<'de> for Object {
        type Value = Inputs;
        fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
            f.write_str("an object with unique keys")
        }
        fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Inputs, A::Error> {
            let mut inputs = Inputs::new();
            while let Some((key, value)) = map.next_entry()? {
                if inputs.insert(key, value).is_some() {
                    return Err(A::Error::custom("duplicate key"));
                }
            }
            Ok(inputs)
        }
    }
    let mut decoder = serde_json::Deserializer::from_slice(bytes);
    let input = decoder.deserialize_map(Object)?;
    decoder.end()?;
    Ok(input)
}

pub fn schema(plan: &Plan, path: &str) -> Value {
    let mut properties = json!({});
    let mut required = Vec::new();
    for field in &plan.fields {
        let mut schema = match &field.kind {
            Kind::Strings => {
                json!({"type":"array","items":{"type":"string"},"maxItems":hug_core::MAX_ITEMS})
            }
            Kind::Integer => json!({"type":"integer","format":"int64"}),
            Kind::Float => json!({"type":"number","format":"double"}),
            Kind::Date => json!({"type":"string","format":"date"}),
            Kind::Time => {
                json!({"type":"string","pattern":r"^([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9](\.[0-9]{1,3})?)?$"})
            }
            Kind::DateTime => {
                json!({"type":"string","pattern":r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9](\.[0-9]{1,3})?)?$"})
            }
            Kind::Email => json!({"type":"string","format":"email"}),
            Kind::NonEmpty | Kind::NonEmptyTextArea(_) => json!({"type":"string","pattern":r"\S"}),
            Kind::Text | Kind::TextArea(_) => json!({"type":"string"}),
            Kind::Boolean => json!({"type":"boolean"}),
            Kind::Choices(options) => json!({"type":"string","enum":options}),
        };
        if field.nullable {
            schema["type"] = json!([schema["type"], "null"]);
            if let Some(values) = schema.get_mut("enum").and_then(Value::as_array_mut) {
                values.push(Value::Null);
            }
        }
        match &field.default {
            Some(default) => schema["default"] = default.clone(),
            None => required.push(&field.name),
        }
        properties[&field.name] = schema;
    }
    json!({
        "openapi":"3.1.0",
        "info":{"title":plan.name,"version":env!("CARGO_PKG_VERSION")},
        "paths":{(path):{"post":{
            "operationId":plan.name,
            "description":plan.doc,
            "requestBody":{"required":true,"content":{"application/json":{"schema":{
                "type":"object","properties":properties,"required":required,"additionalProperties":false
            }}}},
            "responses":{
                "200":{"description":"Function result","content":{"application/json":{"schema":{}}}},
                "400":{"description":"Invalid JSON object or arguments"},
                "415":{"description":"Expected application/json"},
                "503":{"description":"All execution slots occupied"}
            }
        }}}
    })
}
