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
