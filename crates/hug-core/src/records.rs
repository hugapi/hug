//! Map JSON objects to the same field paths used by CLI options and HTML.
use super::{Errors, FieldError, Inputs, Plan};
use serde_json::Value;
use std::collections::BTreeSet;

pub(super) fn flatten(plan: &Plan, input: &Inputs) -> Result<Inputs, Errors> {
    let mut groups = BTreeSet::new();
    for field in &plan.fields {
        for (index, _) in field.name.match_indices('.') {
            groups.insert(&field.name[..index]);
        }
    }
    let mut flat = Inputs::new();
    let mut errors = Vec::new();
    let mut pending: Vec<_> = input.iter().map(|(k, v)| (k.clone(), v)).collect();
    while let Some((path, value)) = pending.pop() {
        if groups.remove(path.as_str()) {
            if let Value::Object(children) = value {
                for (key, child) in children {
                    pending.push((format!("{path}.{key}"), child));
                }
            } else {
                errors.push(issue(path, "invalid_record", "Expected an object."));
            }
        } else {
            flat.insert(path, value.clone());
        }
    }
    for name in groups {
        errors.push(issue(
            name.to_owned(),
            "required",
            "Missing required object.",
        ));
    }
    if errors.is_empty() {
        Ok(flat)
    } else {
        Err(errors)
    }
}

fn issue(field: String, code: &'static str, message: &str) -> FieldError {
    FieldError {
        field,
        code,
        message: message.into(),
    }
}

pub(super) fn rows(
    name: &str,
    item: &Plan,
    raw: &Value,
    source: super::Source,
) -> Result<Value, Errors> {
    use super::{Source, MAX_COLUMNS, MAX_ROWS};
    let bad = || {
        vec![issue(
            name.to_owned(),
            "invalid_rows",
            "Expected a JSON array of up to 32 records with unique field names.",
        )]
    };
    let decoded;
    let (raw, source) = if source == Source::Command || (source == Source::Form && raw.is_string())
    {
        decoded =
            super::unique_json(raw.as_str().ok_or_else(bad)?.as_bytes()).map_err(|_| bad())?;
        (&decoded, Source::Json)
    } else {
        (raw, source)
    };
    let rows = raw
        .as_array()
        .filter(|v| v.len() <= MAX_ROWS)
        .ok_or_else(bad)?;
    let mut result = Vec::new();
    let mut errors = Errors::new();
    for (index, row) in rows.iter().enumerate() {
        let path = format!("{name}[{index}]");
        let Some(fields) = row.as_object().filter(|row| row.len() <= MAX_COLUMNS * 2) else {
            errors.push(issue(
                path,
                "invalid_record",
                "Expected one record with public fields.",
            ));
            continue;
        };
        let input = fields.iter().map(|(k, v)| (k.clone(), v.clone())).collect();
        match item.bind(&input, source) {
            Ok(values) => result.push(Value::Object(values.into_iter().collect())),
            Err(issues) => {
                for mut error in issues {
                    error.field = if error.code == "unexpected" {
                        path.clone()
                    } else {
                        format!("{path}.{}", error.field)
                    };
                    errors.push(error);
                }
            }
        }
    }
    if errors.is_empty() {
        Ok(Value::Array(result))
    } else {
        Err(errors)
    }
}
