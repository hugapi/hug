//! A proposed companion file, never an instruction to write one.
//! Callers review the exact diff and recheck both source and companion before saving.
use super::{example_catalog, unique, Companion, Entry};
use crate::{hide_default, ExampleExpectation, ExampleValue, Symbol};
use serde::Deserialize;
use std::collections::BTreeMap;

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draft {
    pub name: Option<String>,
    #[serde(deserialize_with = "unique")]
    pub inputs: BTreeMap<String, ExampleValue>,
    pub expectation: ExampleExpectation,
}

#[derive(Clone, Debug)]
pub enum Edit {
    Create { id: String, draft: Draft },
    Replace { id: String, draft: Draft },
    Remove { id: String },
}

impl Draft {
    fn entry(self, id: String) -> Entry {
        Entry {
            id,
            name: self.name,
            inputs: self.inputs,
            expectation: self.expectation,
        }
    }
}

const INVALID: &str = "Check the version 1 examples file, unique keys and 64 KiB limit.";
const CONFLICT: &str =
    "Choose distinct example ids, names and inputs across Python and the companion.";
const UNSAFE: &str =
    "Only review public, nonsensitive scalar cases. Repair unsupported data in source.";

// Both forms of selector must remain unambiguous, including ids that match
// another example's display name. A case can have the same name as its own id.
fn conflicts(
    a: &str,
    label: Option<&str>,
    inputs: &BTreeMap<String, ExampleValue>,
    b: &Entry,
) -> bool {
    a == b.id
        || label == Some(&b.id)
        || b.name.as_deref() == Some(a)
        || label.is_some() && label == b.name.as_deref()
        || inputs == &b.inputs
}

fn review(target: &Symbol, data: &Companion, repair: Option<&str>) -> Result<(), String> {
    let python = example_catalog(target, None);
    if !target.public || !target.example_eligible || !python.issues.is_empty() {
        return Err(UNSAFE.into());
    }
    for (i, entry) in data.cases.iter().enumerate() {
        // A removed parameter can't be checked against the current signature.
        // Only the selected case can have stale fields. Keep its review safe.
        if !entry.safe()
            || entry.inputs.keys().any(|key| {
                key.starts_with('_')
                    || hide_default(key)
                    || !(target.fields.iter().any(|field| field.name == *key)
                        || key.starts_with(char::is_alphabetic)
                            && key.chars().all(|c| c == '_' || c.is_alphanumeric()))
            })
        {
            return Err(UNSAFE.into());
        }
        if python
            .cases
            .iter()
            .any(|c| conflicts(&c.id, c.example.name.as_deref(), &c.example.inputs, entry))
            || data.cases[..i]
                .iter()
                .any(|c| conflicts(&c.id, c.name.as_deref(), &c.inputs, entry))
        {
            return Err(CONFLICT.into());
        }
        if repair != Some(entry.id.as_str()) && !entry.valid(target) {
            return Err(format!(
                "Companion case {}: match the current public signature.",
                i + 1
            ));
        }
    }
    Ok(())
}

/// Return the complete reviewed candidate, or None to propose deleting the
/// companion after removing its last case. Never reads or changes a file.
pub fn plan(target: &Symbol, existing: Option<&str>, edit: Edit) -> Result<Option<String>, String> {
    let mut data = match existing {
        Some(text) => Companion::parse(text).ok_or(INVALID)?,
        None => Companion {
            version: 1,
            cases: vec![],
        },
    };
    let selected = match &edit {
        Edit::Create { .. } => None,
        Edit::Replace { id, .. } | Edit::Remove { id } => Some(id.as_str()),
    };
    review(target, &data, selected)?;
    let find = |id: &str| {
        data.cases
            .iter()
            .position(|c| c.id == id)
            .ok_or("Choose an existing companion id. Python examples remain in Python.")
    };
    match edit {
        Edit::Create { id, draft } => data.cases.push(draft.entry(id)),
        Edit::Replace { id, draft } => {
            let i = find(&id)?;
            let entry = draft.entry(id);
            if data.cases[i] == entry {
                return Err("The selected example is unchanged.".into());
            }
            data.cases[i] = entry;
        }
        Edit::Remove { id } => {
            let i = find(&id)?;
            data.cases.remove(i);
            if data.cases.is_empty() {
                return Ok(None);
            }
        }
    }
    review(target, &data, None)?;
    let mut candidate = serde_json::to_string_pretty(&data).map_err(|_| INVALID)?;
    candidate.push('\n');
    // In particular, a typed nonfinite float would serialize as JSON null.
    if Companion::parse(&candidate).as_ref() != Some(&data) {
        return Err("Use finite, representable scalar values in a companion up to 64 KiB.".into());
    }
    Ok(Some(candidate))
}
