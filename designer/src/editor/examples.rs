//! Only an explicit selection releases public literal values from the shared catalog.
use super::{find, form_boundary, signature, Snapshot, Target, STALE};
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
    // Explain missing actions on an otherwise clean form. Keep the shared
    // catalog's diagnostics intact, including any rejected example.
    if !symbol.example_eligible && catalog.issues.is_empty() {
        if symbol.fields.iter().any(|field| field.has_file_hint()) {
            result["example_issues"] = json!([
                "Source examples cannot include uploads. You can still edit the file label and hint."
            ]);
        } else if symbol.fields.iter().any(|field| field.name.contains('.')) {
            result["example_issues"] = json!([
                "Source examples require scalar inputs. You can still edit labels and hints for nested fields."
            ]);
        }
        return;
    }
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
        let mut choice = json!({
            "id":selection(snapshot, text.as_deref(), &symbol.name, &item.id),
            "name":case.name, "source":case.source, "line":case.line, "expectation":kind
        });
        if case.source == "companion" {
            choice["case_id"] = json!(item.id);
        }
        choices.push(choice);
    }
    if catalog.issues.is_empty() && symbol.example_eligible {
        result["example_editable"] = json!(true);
    }
    if catalog.issues.is_empty() && !choices.is_empty() {
        result["examples"] = Value::Array(choices);
    }
    if !catalog.issues.is_empty() {
        result["example_issues"] = json!(catalog.issues);
        // Only the shared planner may disclose old field names. Never return
        // stale inputs, expectations or a loadable case before repair.
        if let Some(repair) = text.as_deref().and_then(|old| repairable(symbol, old)) {
            result["example_repair"] = json!({
                "case_id":repair.id, "previous":repair.previous,"missing":repair.missing,
                "id":selection(snapshot,text.as_deref(),&symbol.name,&repair.id)
            });
        }
    }
}

pub(super) fn load(target: &Target, revision: &str, id: &str) -> Result<Value, String> {
    let case = selected(target, revision, id)?.example;
    Ok(json!({"inputs":case.inputs,"expectation":case.expectation}))
}

// A loaded case remains the original function's example. Reuse the core
// planner for compatibility checks, discarding its in-memory candidate.
// No defaults, companions or approvals are created for the proposed stub.
pub(super) fn draft(
    target: &Target,
    revision: &str,
    id: &str,
    signature: &signature::Signature,
) -> Result<Value, String> {
    if !target.surfaces.is_empty() {
        return Err("Choose a standalone function with a loaded example.".into());
    }
    let case = selected(target, revision, id)?.example;
    let stub = signature::generate(signature)?;
    let symbol = signature::symbol(signature, &stub)?;
    let draft = Draft {
        name: None,
        inputs: case.inputs,
        expectation: case.expectation,
    };
    let edit = PlannedEdit::Create {
        id: "preview".into(),
        draft: draft.clone(),
    };
    const MISMATCH: &str = "This example does not fit the proposed function. Check the input names, types and required fields.";
    plan(&symbol, None, edit).map_err(|_| MISMATCH)?;
    Ok(json!({"inputs":draft.inputs,"expectation":draft.expectation}))
}

pub(super) fn selected(
    target: &Target,
    revision: &str,
    id: &str,
) -> Result<hug_source::ExampleCase, String> {
    let snapshot = Snapshot::read(&target.source)?;
    if snapshot.revision() != revision {
        return Err(STALE.into());
    }
    let symbol = hug_source::inspect_adjacent(find(&target.source, &target.name)?);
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
    let case = matches.next().ok_or(CHANGED)?;
    let after = Snapshot::read(&target.source)?;
    if matches.next().is_some()
        || !exact(&case.example)
        || after.revision() != revision
        || after.examples(&target.name)? != text
    {
        return Err(CHANGED.into());
    }
    Ok(case)
}

use crate::transaction::Transaction;
use hug_source::example_edits::{plan, rename_inputs, repairable, Draft, Edit as PlannedEdit};
use serde::Deserialize;
use std::path::Path;

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "lowercase", deny_unknown_fields)]
pub enum Edit {
    Create {
        id: String,
        case: Draft,
    },
    Replace {
        selection: String,
        case: Draft,
    },
    Remove {
        selection: String,
    },
    Repair {
        selection: String,
        names: std::collections::BTreeMap<String, String>,
    },
}

const REVIEW: &str =
    "Review the exact examples file and confirm that the values are safe to share.";
const INVALID: &str =
    "Check the example name, public inputs, expectation and unique case ID before saving.";
pub(super) struct Undo {
    target: usize,
    inverse: Transaction,
    token: String,
    reviewed: Option<String>,
}

fn candidate(
    symbol: &Symbol,
    snapshot: &Snapshot,
    old: Option<&str>,
    edit: Edit,
) -> Result<Option<String>, String> {
    let catalog = example_catalog(symbol, old);
    if !symbol.example_eligible
        || (!catalog.issues.is_empty() && !matches!(&edit, Edit::Repair { .. }))
        || catalog.cases.iter().any(|c| !exact(&c.example))
    {
        return Err(INVALID.into());
    }
    // Preserve the authored id of a replacement. A source case is never
    // a companion edit target, even when its display name matches.
    let resolve = |key: &str| {
        catalog
            .cases
            .iter()
            .find(|item| {
                item.example.source == "companion"
                    && selection(snapshot, old, &symbol.name, &item.id) == key
            })
            .map(|item| item.id.clone())
            .ok_or(CHANGED)
    };
    let request = match edit {
        Edit::Repair {
            selection: key,
            names,
        } => {
            let existing = old.ok_or(CHANGED)?;
            let repair = repairable(symbol, existing).ok_or(CHANGED)?;
            if key != selection(snapshot, old, &symbol.name, &repair.id) {
                return Err(CHANGED.into());
            }
            return checked_candidate(symbol, rename_inputs(symbol, existing, &repair.id, &names)?);
        }
        Edit::Create { id, case } => PlannedEdit::Create { id, draft: case },
        Edit::Replace { selection, case } => PlannedEdit::Replace {
            id: resolve(&selection)?,
            draft: case,
        },
        Edit::Remove { selection } => PlannedEdit::Remove {
            id: resolve(&selection)?,
        },
    };
    let Some(text) = plan(symbol, old, request)? else {
        return Ok(None);
    };
    checked_candidate(symbol, text)
}

fn checked_candidate(symbol: &Symbol, text: String) -> Result<Option<String>, String> {
    let checked = example_catalog(symbol, Some(&text));
    if !checked.issues.is_empty() || checked.cases.iter().any(|c| !exact(&c.example)) {
        return Err(INVALID.into());
    }
    Ok(Some(text))
}

fn review(tx: &Transaction, digest: &str) -> Result<Value, String> {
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
        json!({"file":path,"digest":digest,"diff":diff,"delete":file.after.is_none(),"review":REVIEW}),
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
        let symbol = hug_source::inspect_adjacent(find(&t.source, &t.name)?);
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
            return review(&tx, tx.digest());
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
            reviewed: None,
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
        crate::transaction::begin_inverse(&mut undo.reviewed, digest.as_deref(), acknowledged)?;
        if digest.is_none() {
            undo.inverse.verify_current()?;
            // A stale tab cannot confirm another review of the same bytes.
            let id = format!(
                "{:x}",
                Sha256::new()
                    .chain_update(super::reversal::nonce()?)
                    .chain_update(undo.inverse.digest())
                    .finalize()
            );
            let proposal = review(&undo.inverse, &id)?;
            undo.reviewed = Some(id);
            return Ok(proposal);
        }
        let token = super::reversal::nonce()?;
        undo.inverse.commit_in_place()?;
        undo.token.clone_from(&token);
        Ok(json!({"reverse":token}))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{editor::Project, run::Runner};
    use std::{fs, sync::Mutex};

    #[test]
    fn undo_and_redo_survive_a_refused_commit_but_require_fresh_review() {
        let dir = tempfile::tempdir().unwrap();
        let source = dir.path().canonicalize().unwrap().join("quotes.py");
        let companion = source.with_extension("quote.examples.json");
        fs::write(&source, "def quote(weight: float): return weight\n").unwrap();
        let original = br#"{"version":1,"cases":[
            {"id":"keep","inputs":{"weight":0},"expectation":{"kind":"returns","value":0}},
            {"id":"remove","inputs":{"weight":1},"expectation":{"kind":"input"}}
        ]}"#;
        fs::write(&companion, original).unwrap();
        let project = Project::one(&source, "quote").unwrap();
        let runner = Mutex::new(Runner::new(&project.root.join("unused")));
        let ask =
            |data: &Value| project.handle(serde_json::from_value(data.clone()).unwrap(), &runner);
        let opened = project.open_target(0).unwrap();
        let mut remove = json!({
            "op":"examplechange", "target":0, "revision":opened["revision"],
            "example_revision":opened["example_revision"],
            "edit":{"kind":"remove", "selection":opened["examples"][1]["id"]}
        });
        remove["digest"] = ask(&remove).unwrap()["digest"].clone();
        remove["acknowledged"] = json!(true);
        let mut saved = ask(&remove).unwrap();
        let edited = fs::read(&companion).unwrap();
        let kept: Value = serde_json::from_slice(&edited).unwrap();
        let initial: Value = serde_json::from_slice(original).unwrap();
        assert_eq!(kept["cases"], json!([initial["cases"][0]]));

        for expected in [original.as_slice(), edited.as_slice()] {
            let review = json!({"op":"exampleundo","target":0,"token":saved["reverse"]});
            let mut confirm = review.clone();
            confirm["acknowledged"] = json!(true);
            for changed in [&source, &companion] {
                let unchanged = fs::read(changed).unwrap();
                confirm["digest"] = ask(&review).unwrap()["digest"].clone();
                fs::write(changed, b"external edit").unwrap();
                assert!(ask(&confirm).is_err());
                assert_eq!(fs::read(changed).unwrap(), b"external edit");
                // Restoring the same file permits review, never automatic retry.
                fs::write(changed, unchanged).unwrap();
                assert!(ask(&confirm).is_err());
            }
            let stale_tab = confirm.clone();
            confirm["digest"] = ask(&review).unwrap()["digest"].clone();
            assert_ne!(stale_tab["digest"], confirm["digest"]);
            assert!(ask(&stale_tab).is_err());
            saved = ask(&confirm).unwrap();
            assert_ne!(saved["reverse"], review["token"]);
            assert!(ask(&confirm).is_err());
            assert!(ask(&review).is_err());
            assert_eq!(fs::read(&companion).unwrap(), expected);
        }
    }
}
