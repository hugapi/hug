//! Validate a signature observed by an explicitly trusted interpreter.
//! This metadata cannot authorize an import or authenticate a worker.
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeSet;
const UNAVAILABLE: &str = "Cannot inspect this function. Check the selected interpreter, origin, registrations and live signature.";
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    version: u8,
    status: String,
    target: String,
    origin: String,
    kind: String,
    pub fields: Vec<Field>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Field {
    pub name: String,
    pub binding: String,
    pub required: bool,
    pub annotation: Value,
}

pub fn validate(
    bytes: &[u8],
    target: &str,
    origin: &str,
    kind: &str,
) -> Result<Receipt, &'static str> {
    if bytes.len() > 64 * 1024 {
        return Err(UNAVAILABLE);
    }
    let data: Receipt = serde_json::from_slice(bytes).map_err(|_| UNAVAILABLE)?;
    if data.version != 1
        || data.status != "inspected"
        || data.target != target
        || data.origin != origin
        || data.kind != kind
        || data.fields.len() > 32
    {
        return Err(UNAVAILABLE);
    }
    let mut names = BTreeSet::new();
    for f in &data.fields {
        if !f.name.starts_with(|c: char| c.is_ascii_alphabetic())
            || !f
                .name
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || c == b'_')
            || crate::hide_default(&f.name)
            || !names.insert(&f.name)
            || !matches!(
                f.binding.as_str(),
                "positional_only" | "positional_or_keyword" | "keyword_only"
            )
            || !(f.annotation.is_null()
                || matches!(
                    f.annotation.as_str(),
                    Some("int" | "str" | "float" | "bool")
                ))
        {
            return Err(UNAVAILABLE);
        }
    }
    Ok(data)
}
