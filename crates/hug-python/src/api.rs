//! JSON is a transport. Validation and defaults belong to the live plan.
use hug_core::{Field, Inputs, Kind, Plan};
use serde::de::Error;
use serde_json::{json, value::RawValue, Value};
pub struct Operand {
    pub json_value: bool,
    pub types: &'static [&'static str],
    pub record: Option<Value>,
}

pub type Operands = std::collections::BTreeMap<String, Operand>;

impl super::App {
    pub fn bind_http(
        &self,
        mut input: Inputs,
        source: hug_core::Source,
        mut captures: Inputs,
        raw: Option<&[u8]>,
        whole: Option<&str>,
    ) -> Result<Inputs, hug_core::Errors> {
        // Coerce only text parameters. JSON values retain their wire types.
        for field in &self.plan.fields {
            if field.kind.base() != &Kind::Boolean
                && !matches!(&field.kind, Kind::ScalarList(k) if k.base()==&Kind::Boolean)
            {
                continue;
            }
            let value = captures.get_mut(&field.name).or_else(|| {
                if source == hug_core::Source::Query {
                    input.get_mut(&field.name)
                } else {
                    None
                }
            });
            let Some(value) = value else { continue };
            let items = match value {
                Value::Array(items) => items.as_mut_slice(),
                other => std::slice::from_mut(other),
            };
            for item in items {
                let Value::String(text) = item else { continue };
                match text.to_ascii_lowercase().as_str() {
                    "0" | "no" | "off" | "n" | "f" | "false" => *text = "false".into(),
                    "1" | "yes" | "on" | "y" | "t" | "true" => *text = "true".into(),
                    _ => {}
                }
            }
        }
        if source == hug_core::Source::Json {
            // Structural and duplicate checks have already run. Preserve original
            // numeric tokens when handing a model to its Python validator.
            let mut documents: std::collections::BTreeMap<String, &serde_json::value::RawValue> =
                std::collections::BTreeMap::new();
            if let Some(bytes) = raw.filter(|_| !self.operands.is_empty()) {
                let invalid = |_| {
                    vec![hug_core::FieldError {
                        field: String::new(),
                        code: "invalid_json",
                        message: "Expected a JSON document.".into(),
                    }]
                };
                if let Some(key) = whole {
                    documents.insert(
                        key.to_owned(),
                        serde_json::from_slice(bytes).map_err(invalid)?,
                    );
                } else {
                    documents = serde_json::from_slice(bytes).map_err(invalid)?;
                }
            }
            for (name, operand) in &self.operands {
                let types = operand.types;
                let Some(value) = input.get_mut(name) else {
                    continue;
                };
                let kind = match value {
                    Value::Null
                        if self
                            .plan
                            .fields
                            .iter()
                            .any(|f| f.name == *name && f.nullable) =>
                    {
                        continue
                    }
                    Value::Null => "null",
                    Value::Bool(_) => "boolean",
                    Value::Number(_) => "number",
                    Value::String(_) => "string",
                    Value::Array(_) => "array",
                    Value::Object(_) => "object",
                };
                if !types.contains(&kind) {
                    return Err(vec![hug_core::FieldError {
                        field: name.clone(),
                        code: "invalid_operand",
                        message: format!("{name} must be a JSON {}.", types.join(" or ")),
                    }]);
                }
                *value = Value::String(
                    documents
                        .get(name)
                        .map_or_else(|| value.to_string(), |raw| raw.get().to_owned()),
                );
            }
        }
        if source == hug_core::Source::Json {
            if let Some(name) = raw.and_then(|bytes| rounded(&self.plan, bytes, whole)) {
                // Inside a list of records, a message names the member alone.
                let member = name.rsplit("].").next().unwrap_or(&name);
                return Err(vec![hug_core::FieldError {
                    message: format!("{member} must be {}.", hug_core::FLOAT_EXACT),
                    field: name,
                    code: "invalid_float",
                }]);
            }
        }
        self.plan.bind_http(input, source, captures)
    }
}

type Document<'a> = std::collections::BTreeMap<String, &'a RawValue>;

/// The decoder holds at most 64 bits of an integer and turns a longer one into
/// the nearest float. Only the original digits show that the number changed.
fn rounded(plan: &Plan, bytes: &[u8], whole: Option<&str>) -> Option<String> {
    let long = |run: &[u8]| run.len() >= 19;
    if !bytes.split(|b| !b.is_ascii_digit()).any(long) {
        return None;
    }
    let document = match whole {
        Some(key) => Document::from([(key.to_owned(), serde_json::from_slice(bytes).ok()?)]),
        None => serde_json::from_slice(bytes).ok()?,
    };
    rounded_field(plan, &document)
}

fn rounded_field(plan: &Plan, document: &Document) -> Option<String> {
    plan.fields.iter().find_map(|field| {
        let mut parts = field.name.split('.');
        let mut value = *document.get(parts.next()?)?;
        for part in parts {
            value = serde_json::from_str::<Document>(value.get())
                .ok()?
                .get(part)?;
        }
        rounded_value(&field.kind, value).map(|inner| format!("{}{inner}", field.name))
    })
}

/// The path of a changed number below this value, or an empty one for itself.
fn rounded_value(kind: &Kind, value: &RawValue) -> Option<String> {
    let text = value.get();
    match kind.base() {
        Kind::Float => {
            let held = text.parse().ok()?;
            (!hug_core::exact(text, held)).then(String::new)
        }
        // A list names the field, like every other correction to its items.
        Kind::ScalarList(item) => serde_json::from_str::<Vec<&RawValue>>(text)
            .ok()?
            .into_iter()
            .find_map(|value| rounded_value(item, value)),
        Kind::Records(row) => serde_json::from_str::<Vec<Document>>(text)
            .ok()?
            .iter()
            .enumerate()
            .find_map(|(i, item)| Some(format!("[{i}].{}", rounded_field(row, item)?))),
        _ => None,
    }
}

pub fn parse(bytes: &[u8]) -> serde_json::Result<Inputs> {
    let Value::Object(fields) = hug_core::unique_json(bytes)? else {
        return Err(serde_json::Error::custom("expected an object"));
    };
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
        Kind::Records(row) => {
            let mut items = record();
            for child in &row.fields {
                add_field(
                    &mut items,
                    &child.name,
                    field_schema(child, false),
                    child.required(),
                );
            }
            json!({"type":"array", "maxItems":hug_core::MAX_ROWS, "items":items})
        }
        Kind::ScalarList(kind) => {
            let member = Field {
                name: field.name.clone(),
                kind: *kind.clone(),
                nullable: false,
                omit_if_missing: false,
                keyword_only: false,
                default: None,
            };
            json!({"type":"array","items":field_schema(&member,false),"maxItems":hug_core::MAX_ITEMS})
        }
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
    if query && field.kind.repeated() {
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
        "name":field.name, "in":location, "required":location == "path" || field.required(),
        "schema":field_schema(field, true)
    });
    if location == "path" && field.kind == Kind::Text {
        // Apply to decoded text. A forbidden-character search also catches
        // trailing newlines in validators where '$' can precede a final LF.
        param["schema"]["minLength"] = json!(1);
        param["schema"]["not"] = json!({
            "pattern": r"^\.{1,2}$|[/\\%\u0000-\u001f\u007f-\u009f]"
        });
    } else if field.kind.repeated() {
        param["style"] = json!("form");
        param["explode"] = json!(true);
    }
    param
}

pub fn operation(
    plan: &Plan,
    operands: &Operands,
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
            "403":{"description":"Access denied"},
            "413":{"description":"Request body too large"},
            "500":{"description":"Operation failed"},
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
            let schema = if let Some(operand) = operands.get(&field.name) {
                let mut kinds = operand.types.to_vec();
                if field.nullable {
                    kinds.push("null");
                }
                let mut schema = operand.record.clone().unwrap_or_else(|| json!({}));
                if operand.json_value {
                    if field.nullable {
                        schema = json!({"anyOf":[schema,{"type":"null"}]});
                    }
                } else {
                    schema["type"] = if kinds.len() == 1 {
                        json!(kinds[0])
                    } else {
                        json!(kinds)
                    };
                }
                schema
            } else {
                field_schema(field, false)
            };
            add_field(&mut body, &field.name, schema, field.required());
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

pub fn schema(
    plan: &Plan,
    operands: &Operands,
    path: &str,
    result: Option<Value>,
    example: Option<&Inputs>,
) -> Value {
    let mut post = operation(
        plan,
        operands,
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
