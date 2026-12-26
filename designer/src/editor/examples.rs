//! Only an explicit selection releases public literal values from the shared catalog.
use super::{find, form_boundary, Snapshot, Target, STALE};
use hug_source::{example_catalog, Example, ExampleExpectation, ExampleValue, Symbol};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

const CHANGED: &str =
    "This example changed or is unavailable. Reopen the function and select it again.";
const RANGE: &str = "An example integer is outside the exact range shared by both editors.";

pub(super) fn observe(result: &mut Value, companion: &Result<Option<String>, String>) {
    match companion {
        Ok(None) => (),
        Err(_) => result["example_revision"] = json!("unavailable"),
        Ok(Some(text)) => {
            result["example_revision"] = json!(format!("{:x}", Sha256::digest(text.as_bytes())));
        }
    }
}

// A stable id alone would select replacement inputs after an external edit.
fn selection(snapshot: &Snapshot, text: Option<&str>, function: &str, id: &str) -> String {
    let digest = Sha256::new()
        .chain_update(snapshot.revision())
        .chain_update(function)
        .chain_update([0])
        .chain_update(id)
        .chain_update([u8::from(text.is_some())])
        .chain_update(text.unwrap_or_default())
        .finalize();
    format!("{digest:x}")
}

fn exact(case: &Example) -> bool {
    fn safe(value: &ExampleValue) -> bool {
        !matches!(value, ExampleValue::Int(i) if i.unsigned_abs() >= (1_u64 << 53))
    }
    case.inputs.values().all(safe)
        && !matches!(&case.expectation, ExampleExpectation::Returns(value) if !safe(value))
}

// Case-folded function names can share one file on another host.
fn owner(symbol: &Symbol, snapshot: &Snapshot) -> Result<(), String> {
    let source = snapshot.source_bytes()?;
    let text = std::str::from_utf8(&source).map_err(|_| STALE)?;
    let folded = symbol.name.to_lowercase();
    let symbols = hug_source::symbols_from_text(&symbol.path, text).map_err(|_| STALE)?;
    if symbols
        .iter()
        .filter(|s| s.name.to_lowercase() == folded)
        .count()
        != 1
    {
        return Err("Choose function names that keep their examples distinct on case-insensitive filesystems.".into());
    }
    Ok(())
}

pub(super) fn describe(result: &mut Value, symbol: &Symbol, snapshot: &Snapshot) {
    let companion = snapshot.examples(&symbol.name);
    observe(result, &companion);
    let text = match companion {
        Ok(text) => text,
        Err(error) => {
            result["example_issues"] = json!([error]);
            return;
        }
    };
    if text.is_some() {
        if let Err(issue) = owner(symbol, snapshot) {
            result["example_issues"] = json!([issue]);
            return;
        }
    }
    let mut catalog = example_catalog(symbol, text.as_deref());
    let mut choices = vec![];
    for item in catalog.cases {
        let case = item.example;
        if !exact(&case) {
            catalog.issues.push(RANGE.into());
            continue;
        }
        let kind = match case.expectation {
            ExampleExpectation::Unspecified => "input",
            ExampleExpectation::Returns(_) => "returns",
            ExampleExpectation::Raises(_) => "raises",
        };
        choices.push(json!({
            "id":selection(snapshot, text.as_deref(), &symbol.name, &item.id),
            "name":case.name, "source":case.source, "line":case.line, "expectation":kind
        }));
    }
    if catalog.issues.is_empty() && !choices.is_empty() {
        result["examples"] = Value::Array(choices);
    }
    if !catalog.issues.is_empty() {
        result["example_issues"] = json!(catalog.issues);
    }
}

pub(super) fn load(target: &Target, revision: &str, id: &str) -> Result<Value, String> {
    let snapshot = Snapshot::read(&target.source)?;
    if snapshot.revision() != revision {
        return Err(STALE.into());
    }
    let symbol = find(&target.source, &target.name)?;
    if form_boundary(&symbol, &snapshot)?.is_some() || !symbol.example_eligible {
        return Err(CHANGED.into());
    }
    let text = snapshot.examples(&target.name)?;
    if text.is_some() {
        owner(&symbol, &snapshot)?;
    }
    let catalog = example_catalog(&symbol, text.as_deref());
    if !catalog.issues.is_empty() {
        return Err(CHANGED.into());
    }
    let mut matches = catalog
        .cases
        .into_iter()
        .filter(|item| selection(&snapshot, text.as_deref(), &symbol.name, &item.id) == id);
    let case = matches.next().ok_or(CHANGED)?.example;
    let after = Snapshot::read(&target.source)?;
    if matches.next().is_some()
        || !exact(&case)
        || after.revision() != revision
        || after.examples(&target.name)? != text
    {
        return Err(CHANGED.into());
    }
    Ok(json!({"inputs":case.inputs,"expectation":case.expectation}))
}

use crate::transaction::Transaction;
use serde::Deserialize;
use std::{collections::BTreeMap, path::Path};

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "lowercase", deny_unknown_fields)]
pub enum Edit {
    Create { id: String, case: Draft },
    Replace { selection: String, case: Draft },
    Remove { selection: String },
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draft {
    name: Option<String>,
    inputs: BTreeMap<String, ExampleValue>,
    expectation: ExampleExpectation,
}

impl Draft {
    fn entry(self, id: &str) -> Value {
        let mut entry = json!({"id":id,"inputs":self.inputs,"expectation":self.expectation});
        if let Some(name) = self.name {
            entry["name"] = json!(name);
        }
        entry
    }
}

const REVIEW: &str =
    "Review the exact examples file and confirm that the values are safe to share.";
const INVALID: &str =
    "Check the example name, public inputs, expectation and unique case ID before saving.";
pub(super) struct Undo {
    target: usize,
    inverse: Transaction,
    token: String,
    reviewed: bool,
}

fn candidate(
    symbol: &Symbol,
    snapshot: &Snapshot,
    old: Option<&str>,
    edit: Edit,
) -> Result<Option<String>, String> {
    let catalog = example_catalog(symbol, old);
    if !symbol.example_eligible
        || !catalog.issues.is_empty()
        || catalog.cases.iter().any(|c| !exact(&c.example))
    {
        return Err(INVALID.into());
    }
    // Preserve the authored id of a replacement. A source case is never
    // a companion edit target, even when its display name matches.
    let mut entries = vec![];
    let mut edit = Some(edit);
    for item in catalog
        .cases
        .into_iter()
        .filter(|item| item.example.source == "companion")
    {
        let key = selection(snapshot, old, &symbol.name, &item.id);
        match edit.as_ref() {
            Some(Edit::Remove { selection }) if *selection == key => {
                edit = None;
                continue;
            }
            Some(Edit::Replace { selection, .. }) if *selection == key => {
                if let Some(Edit::Replace { case, .. }) = edit.take() {
                    entries.push(case.entry(&item.id));
                }
                continue;
            }
            _ => (),
        }
        let example = item.example;
        entries.push(
            Draft {
                name: example.name,
                inputs: example.inputs,
                expectation: example.expectation,
            }
            .entry(&item.id),
        );
    }
    match edit {
        Some(Edit::Create { id, case }) => entries.push(case.entry(&id)),
        Some(_) => return Err(CHANGED.into()),
        None => (),
    }
    if entries.is_empty() {
        return Ok(None);
    }
    let text = serde_json::to_string_pretty(&json!({"version":1,"cases":entries}))
        .map_err(|_| INVALID)?
        + "\n";
    let checked = example_catalog(symbol, Some(&text));
    if !checked.issues.is_empty() || checked.cases.iter().any(|c| !exact(&c.example)) {
        return Err(INVALID.into());
    }
    Ok(Some(text))
}

fn review(tx: &Transaction) -> Result<Value, String> {
    let [file] = tx.changes() else {
        return Err(INVALID.into());
    };
    let path = file.path.to_str().ok_or(INVALID)?;
    let before =
        std::str::from_utf8(file.before.as_deref().unwrap_or_default()).map_err(|_| INVALID)?;
    let after =
        std::str::from_utf8(file.after.as_deref().unwrap_or_default()).map_err(|_| INVALID)?;
    let diff = similar::TextDiff::from_lines(before, after)
        .unified_diff()
        .header(path, path)
        .to_string();
    Ok(
        json!({"file":path,"digest":tx.digest(),"diff":diff,"delete":file.after.is_none(),"review":REVIEW}),
    )
}

impl super::Project {
    pub(super) fn edit_examples(
        &self,
        target: usize,
        revision: &str,
        example_revision: Option<String>,
        edit: Edit,
        digest: Option<String>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        let t = self.target(target)?;
        let snapshot = Snapshot::read(&t.source)?;
        if snapshot.revision() != revision {
            return Err(STALE.into());
        }
        let symbol = find(&t.source, &t.name)?;
        let companion = snapshot.examples(&t.name);
        let mut status = json!({});
        observe(&mut status, &companion);
        if status["example_revision"].as_str() != example_revision.as_deref() {
            return Err(CHANGED.into());
        }
        let old = companion?;
        owner(&symbol, &snapshot)?;
        let next = candidate(&symbol, &snapshot, old.as_deref(), edit)?;
        let tx = Transaction::examples(
            t.source.parent().ok_or(STALE)?,
            Path::new(t.source.file_name().ok_or(STALE)?),
            &t.name,
            snapshot.source_bytes()?,
            old.map(String::into_bytes),
            next.map(String::into_bytes),
        )?;
        if digest.is_none() && !acknowledged {
            return review(&tx);
        }
        if !acknowledged || digest.as_deref() != Some(tx.digest()) {
            return Err(REVIEW.into());
        }
        let mut last = self.example_undo.lock().map_err(|_| STALE)?;
        let token = super::reversal::nonce()?;
        *last = Some(Undo {
            target,
            inverse: tx.commit()?,
            token: token.clone(),
            reviewed: false,
        });
        Ok(json!({"reverse":token}))
    }

    pub(super) fn undo_examples(
        &self,
        target: usize,
        token: &str,
        digest: Option<String>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        self.target(target)?;
        let mut last = self.example_undo.lock().map_err(|_| STALE)?;
        let undo = last
            .as_mut()
            .filter(|u| u.target == target && u.token == token)
            .ok_or(CHANGED)?;
        if digest.is_none() && !acknowledged {
            undo.reviewed = true;
            return review(&undo.inverse);
        }
        if !undo.reviewed || !acknowledged || digest.as_deref() != Some(undo.inverse.digest()) {
            return Err(REVIEW.into());
        }
        let token = super::reversal::nonce()?;
        let inverse = last.take().ok_or(CHANGED)?.inverse.commit()?;
        *last = Some(Undo {
            target,
            inverse,
            token: token.clone(),
            reviewed: false,
        });
        Ok(json!({"reverse":token}))
    }
}
