//! JSON is a transport. Validation and defaults belong to the live plan.
use hug_core::{Field, Inputs, Kind, Plan};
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

// The Python adapter rejects sensitive arguments before building HTTP plans.
// Generic keys remain usable, but their defaults must stay out of public docs.
fn hide_default(name: &str) -> bool {
    name.to_lowercase()
        .split(['.', '_'])
        .any(|part| part == "key")
}

fn field_schema(field: &Field, query: bool) -> Value {
    let mut schema = match &field.kind {
        Kind::Strings => {
            json!({"type":"array","items":{"type":"string"},"maxItems":hug_core::MAX_ITEMS})
        }
        Kind::Bounded(rule) => rule.schema(),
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
        Kind::File { .. } => json!(false), // No JSON value grants file access.
        Kind::Text | Kind::TextArea(_) => json!({"type":"string"}),
        Kind::Boolean => json!({"type":"boolean"}),
        Kind::Choices(options) => json!({"type":"string","enum":options}),
    };

    // Queries can omit a value, but have no wire encoding for null or [].
    if field.nullable && !query {
        schema["type"] = json!([schema["type"], "null"]);
        if let Some(values) = schema.get_mut("enum").and_then(Value::as_array_mut) {
            values.push(Value::Null);
        }
    }
    if query && field.kind == Kind::Strings {
        schema["minItems"] = json!(1);
    }
    if let Some(default) = field
        .default
        .as_ref()
        .filter(|_| !hide_default(&field.name))
    {
        if query && (default.is_null() || default.as_array().is_some_and(Vec::is_empty)) {
            schema["description"] = json!(format!(
                "Omit this parameter to use the default ({default})."
            ));
        } else {
            schema["default"] = default.clone();
        }
    }
    schema
}

fn parameter(field: &Field, location: &str) -> Value {
    let mut param = json!({
        "name":field.name, "in":location, "required":location == "path" || field.default.is_none(),
        "schema":field_schema(field, true)
    });
    if location == "path" && field.kind == Kind::Text {
        // Apply to decoded text. A forbidden-character search also catches
        // trailing newlines in validators where '$' can precede a final LF.
        param["schema"]["minLength"] = json!(1);
        param["schema"]["not"] = json!({
            "pattern": r"^\.{1,2}$|[/\\%\u0000-\u001f\u007f-\u009f]"
        });
    } else if field.kind == Kind::Strings {
        param["style"] = json!("form");
        param["explode"] = json!(true);
    }
    param
}

pub fn operation(
    plan: &Plan,
    method: &str,
    path: &str,
    result: Value,
    timeout_ms: Option<u32>,
) -> Value {
    let mut op = json!({
        "operationId":format!("{method}:{path}"),
        "description":plan.doc,
        "responses":{
            "200":{"description":"Function result","content":{"application/json":{"schema":result}}},
            "503":{"description":"Capacity exhausted or operation explicitly declined before effects"}
        }
    });
    // Registered paths and their field types are checked before export.
    // Temporary single-function servers use literal paths only.
    let captures = hug_core::route::parameters(path).unwrap_or_default();
    let mut parameters: Vec<_> = captures
        .iter()
        .filter_map(|name| plan.fields.iter().find(|field| field.name == *name))
        .map(|field| parameter(field, "path"))
        .collect();
    let remaining = plan
        .fields
        .iter()
        .filter(|field| !captures.contains(&field.name.as_str()));
    if method == "get" {
        parameters.extend(remaining.map(|field| parameter(field, "query")));
        op["responses"]["400"] = json!({"description":if captures.is_empty() {
            "Invalid query arguments"
        } else {
            "Invalid path or query arguments"
        }});
    } else {
        debug_assert_eq!(method, "post");
        let mut body = record();
        for field in remaining {
            add_field(
                &mut body,
                &field.name,
                field_schema(field, false),
                field.default.is_none(),
            );
        }
        op["requestBody"] = json!({"required":true,"content":{"application/json":{"schema":body}}});
        op["responses"]["400"] = json!({"description":if captures.is_empty() {
            "Invalid JSON object or arguments"
        } else {
            "Invalid path arguments or JSON object"
        }});
        op["responses"]["415"] = json!({"description":"Expected application/json"});
    }
    if method == "get" || !parameters.is_empty() {
        op["parameters"] = Value::Array(parameters);
    }
    if let Some(ms) = timeout_ms {
        op["x-hug-timeout-ms"] = json!(ms);
        op["responses"]["504"] = json!({"description":"Callback deadline expired. The outcome is unknown. Verify changes before retrying."});
    }
    op
}

pub fn schema(plan: &Plan, path: &str, result: Option<Value>, example: Option<&Inputs>) -> Value {
    let mut post = operation(
        plan,
        "post",
        path,
        result.unwrap_or_else(|| json!({})),
        None,
    );
    post["operationId"] = json!(plan.name);
    if let Some(inputs) = example {
        post["requestBody"]["content"]["application/json"]["example"] = json!(inputs);
    }
    json!({
        "openapi":"3.1.0",
        "info":{"title":plan.name,"version":env!("CARGO_PKG_VERSION")},
        "paths":{(path):{"post":post}}
    })
}

#[cfg(test)]
mod tests;
