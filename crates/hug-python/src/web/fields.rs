//! Preserve order on repeated form and query keys. Only a list field may
//! consume multiple values. A form edit changes the draft without binding it.
use super::{Inputs, StatusCode};
use hug_core::{Kind, Plan, MAX_ITEMS};
use serde_json::Value;
use std::collections::btree_map::Entry;

const BAD: StatusCode = StatusCode::BAD_REQUEST;
pub(super) fn decode(text: &str) -> Result<Inputs, StatusCode> {
    let mut values = Inputs::new();
    for (name, value) in form_urlencoded::parse(text.as_bytes()) {
        append(&mut values, name.into_owned(), value.into_owned())?;
    }
    Ok(values)
}

pub(super) fn append(values: &mut Inputs, name: String, text: String) -> Result<(), StatusCode> {
    let value = Value::String(text);
    match values.entry(name) {
        Entry::Vacant(e) => {
            e.insert(value);
        }
        Entry::Occupied(mut e) => {
            if e.key().starts_with('_') {
                return Err(BAD);
            }
            if let Value::Array(items) = e.get_mut() {
                if items.len() >= MAX_ITEMS {
                    return Err(BAD);
                }
                items.push(value);
            } else {
                let first = e.get_mut().take();
                e.insert(Value::Array(vec![first, value]));
            }
        }
    }
    Ok(())
}

pub(crate) fn normalize(plan: &Plan, values: &mut Inputs, form: bool) -> Result<(), StatusCode> {
    for field in &plan.fields {
        if !field.kind.repeated() {
            continue;
        }
        if form {
            if let Some(marker) = values.remove(&format!("_hug_list.{}", field.name)) {
                if marker != "true" {
                    return Err(BAD);
                }
                values
                    .entry(field.name.clone())
                    .or_insert_with(|| Value::Array(vec![]));
            }
        }
        if let Some(value @ Value::String(_)) = values.get_mut(&field.name) {
            *value = Value::Array(vec![value.take()]);
        }
    }
    for (name, value) in values {
        if value.is_array()
            && !plan.fields.iter().any(|f| {
                matches!(
                    f.kind,
                    Kind::Strings | Kind::ScalarList(_) | Kind::Records(_)
                ) && f.name == *name
            })
        {
            return Err(BAD);
        }
    }
    Ok(())
}

pub(super) fn edit(
    plan: &Plan,
    values: &mut Inputs,
) -> Result<Option<(String, usize)>, StatusCode> {
    normalize(plan, values, true)?;
    let Some(edit) = values.remove("_hug_edit") else {
        return Ok(None);
    };
    let parts: Vec<_> = edit.as_str().ok_or(BAD)?.split(':').collect();
    let name = *parts.get(1).ok_or(BAD)?;
    let items = values
        .get_mut(name)
        .and_then(Value::as_array_mut)
        .ok_or(BAD)?;
    let focus = match parts.as_slice() {
        ["add", _] if items.len() < MAX_ITEMS => {
            items.push(Value::String(String::new()));
            items.len() - 1
        }
        ["remove", _, index] => {
            let i = index.parse::<usize>().map_err(|_| BAD)?;
            if i >= items.len() {
                return Err(BAD);
            }
            items.remove(i);
            i.min(items.len().saturating_sub(1))
        }
        _ => return Err(BAD),
    };
    Ok(Some((name.to_owned(), focus)))
}
