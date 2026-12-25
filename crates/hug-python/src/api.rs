//! JSON is a transport. Validation and defaults belong to the live plan.
use hug_core::{Inputs, Kind, Plan};
use serde::{
    de::{DeserializeSeed, Error, MapAccess, SeqAccess, Visitor},
    Deserializer,
};
use serde_json::{json, Value};
use std::fmt;

// Deserializing a nested object directly into Value would silently keep
// only the last occurrence of each key. Visit every level before binding.
struct UniqueKeys;

impl<'de> DeserializeSeed<'de> for UniqueKeys {
    type Value = Value;

    fn deserialize<D: Deserializer<'de>>(self, decoder: D) -> Result<Value, D::Error> {
        decoder.deserialize_any(self)
    }
}

impl<'de> Visitor<'de> for UniqueKeys {
    type Value = Value;

    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("JSON with unique field names")
    }

    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Value, A::Error> {
        let mut fields = serde_json::Map::new();
        while let Some(key) = map.next_key::<String>()? {
            if key.contains('.') {
                return Err(A::Error::custom(
                    "use nested objects instead of dotted keys",
                ));
            }
            let serde_json::map::Entry::Vacant(slot) = fields.entry(key) else {
                return Err(A::Error::custom("duplicate key"));
            };
            slot.insert(map.next_value_seed(UniqueKeys)?);
        }
        Ok(Value::Object(fields))
    }

    fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<Value, A::Error> {
        let mut items = Vec::new();
        while let Some(item) = seq.next_element_seed(UniqueKeys)? {
            items.push(item);
        }
        Ok(Value::Array(items))
    }

    fn visit_bool<E>(self, value: bool) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_i64<E>(self, value: i64) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_u64<E>(self, value: u64) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_f64<E>(self, value: f64) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_str<E>(self, value: &str) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_unit<E>(self) -> Result<Value, E> {
        Ok(Value::Null)
    }
}

pub fn parse(bytes: &[u8]) -> serde_json::Result<Inputs> {
    let mut decoder = serde_json::Deserializer::from_slice(bytes);
    let Value::Object(fields) = decoder.deserialize_map(UniqueKeys)? else {
        return Err(serde_json::Error::custom("expected an object"));
    };
    decoder.end()?;
    Ok(fields.into_iter().collect())
}

fn record() -> Value {
    json!({"type":"object","properties":{},"required":[],"additionalProperties":false})
}

fn add_field(mut object: &mut Value, mut path: &str, schema: Value, required: bool) {
    // Record parents are required once, even if all their leaves have defaults.
    while let Some((name, rest)) = path.split_once('.') {
        if object["properties"].get(name).is_none() {
            object["required"].as_array_mut().unwrap().push(name.into());
            object["properties"][name] = record();
        }
        object = &mut object["properties"][name];
        path = rest;
    }
    if required {
        object["required"].as_array_mut().unwrap().push(path.into());
    }
    object["properties"][path] = schema;
}

pub fn schema(plan: &Plan, path: &str) -> Value {
    let mut body = record();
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
        if let Some(default) = &field.default {
            schema["default"] = default.clone();
        }
        add_field(&mut body, &field.name, schema, field.default.is_none());
    }
    json!({
        "openapi":"3.1.0",
        "info":{"title":plan.name,"version":env!("CARGO_PKG_VERSION")},
        "paths":{(path):{"post":{
            "operationId":plan.name,
            "description":plan.doc,
            "requestBody":{"required":true,"content":{"application/json":{"schema":body}}},
            "responses":{
                "200":{"description":"Function result","content":{"application/json":{"schema":{}}}},
                "400":{"description":"Invalid JSON object or arguments"},
                "415":{"description":"Expected application/json"},
                "503":{"description":"All execution slots occupied"}
            }
        }}}
    })
}
