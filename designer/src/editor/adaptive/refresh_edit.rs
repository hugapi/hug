//! One reviewed declaration in a module that is already visible on the canvas.
use super::{canvas, nonce, transaction, Project, Snapshot, Transaction, MISSING, STALE};
use serde_json::{json, Value};
use std::path::Path;

#[derive(serde::Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct RefreshEdit {
    scope: String,
    visual_revision: String,
    reader: String,
    writers: Vec<String>,
    digest: Option<String>,
    #[serde(default)]
    acknowledged: bool,
}

#[derive(serde::Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct LabelEdit {
    scope: String,
    visual_revision: String,
    record: String,
    field: String,
    label: String,
    digest: Option<String>,
    #[serde(default)]
    acknowledged: bool,
}

#[derive(PartialEq)]
pub(in crate::editor) enum SourceEdit {
    Refresh(RefreshEdit),
    Label(LabelEdit),
}
pub(super) struct PendingSource {
    pub token: String,
    edit: SourceEdit,
    tx: Transaction,
    label_review: Option<Value>,
}

impl Project {
    pub(in crate::editor) fn edit_declaration(
        &self,
        mut edit: SourceEdit,
    ) -> Result<Value, String> {
        let (digest, acknowledged) = match &mut edit {
            SourceEdit::Refresh(e) => (e.digest.take(), std::mem::take(&mut e.acknowledged)),
            SourceEdit::Label(e) => (e.digest.take(), std::mem::take(&mut e.acknowledged)),
        };
        let (scope, revision) = match &edit {
            SourceEdit::Refresh(e) => (&e.scope, &e.visual_revision),
            SourceEdit::Label(e) => (&e.scope, &e.visual_revision),
        };
        if acknowledged != digest.is_some() {
            return Err("Review the Python change and its effects before saving.".into());
        }
        if Path::new(scope).components().count() != 1 || !scope.ends_with(".py") {
            return Err(MISSING.into());
        }
        let visible = self.module_functions(scope)?;
        if let SourceEdit::Refresh(e) = &edit {
            if !visible.contains(&e.reader) || e.writers.iter().any(|name| !visible.contains(name))
            {
                return Err(
                    "Select a visible reader and visible writers in the same module.".into(),
                );
            }
        }
        let mut state = self.arrangement.lock().map_err(|_| STALE)?;
        if let Some(token) = &digest {
            if !state
                .pending_source
                .as_ref()
                .is_some_and(|pending| &pending.token == token)
            {
                return Err(STALE.into());
            }
        }
        state.pending = None;
        state.pending_sketch = None;
        state.reviewed = None;
        let pending = state.pending_source.take();
        if digest.is_some() {
            let PendingSource {
                edit: reviewed,
                tx,
                label_review,
                ..
            } = pending.ok_or(STALE)?;

            if reviewed != edit {
                return Err(STALE.into());
            }
            canvas::verify(&self.root, scope, revision)?;
            state.inverse = Some(tx.commit()?);
            state.label_review = label_review;
            state.redo = false;
            return Ok(json!({"saved":true}));
        }

        let selected = canvas::reviewed(&self.root, scope)?;
        if &selected.revision != revision {
            return Err(STALE.into());
        }
        let snapshot = Snapshot::read(&selected.path)?;
        let bytes = snapshot.source_bytes()?;
        let source = std::str::from_utf8(&bytes).map_err(|_| STALE)?;
        let settings = transaction::read_layout(&self.root)?;
        let layout =
            std::str::from_utf8(settings.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
        let path = Path::new(scope);
        let (text, review, label_review) = match &edit {
            SourceEdit::Refresh(e) => {
                let plan = crate::refresh::plan(path, source, layout, &e.reader, &e.writers)?;
                (plan.text, json!(plan.review), None)
            }
            SourceEdit::Label(e) => {
                let plan = crate::model_edit::plan(path, source, &e.record, &e.field, &e.label)?;
                let review=json!([
                    format!("Picker label for {}.{} affects {}",e.record,e.field,plan.uses.join(", ")),
                    "People who can use these pickers may see and search the chosen field. Check who can access it before saving.",
                    "Only the Python label changes. IDs, access rules and stored records stay unchanged."
                ]);
                (plan.text, review.clone(), Some(review))
            }
        };
        let tx = Transaction::sketched_functions(
            &self.root,
            transaction::Change {
                path: path.into(),
                before: Some(bytes),
                after: Some(text.into_bytes()),
            },
            vec![(path.with_extension("hug.toml"), snapshot.companion_bytes())],
        )?;
        if tx.reviewed_layout()? != settings.as_deref() {
            return Err(STALE.into());
        }
        canvas::verify(&self.root, scope, revision)?;
        let token = nonce()?;
        let response = if label_review.is_some() {
            label_response(&tx, &token, &review)?
        } else {
            json!({"review":review,"digest":token,"diff":super::super::creation::diff_with_context(&tx,0)?})
        };
        state.pending_source = Some(PendingSource {
            token,
            edit,
            tx,
            label_review,
        });
        Ok(response)
    }
}

pub(super) fn label_response(
    tx: &Transaction,
    token: &str,
    review: &Value,
) -> Result<Value, String> {
    let [change] = tx.changes() else {
        return Err(STALE.into());
    };
    let before = change.before.as_deref().ok_or(STALE)?;
    let after = change.after.as_deref().ok_or(STALE)?;
    let mismatch = before
        .iter()
        .zip(after)
        .position(|(a, b)| a != b)
        .ok_or(STALE)?;
    let start = before[..mismatch]
        .iter()
        .rposition(|b| matches!(b, 39 | 34))
        .ok_or(STALE)?;
    let quote = before[start];
    let literal = |bytes: &[u8]| -> Result<String, String> {
        let end = bytes[start + 1..]
            .iter()
            .position(|b| *b == quote)
            .ok_or(STALE)?
            + start
            + 1;
        let content = std::str::from_utf8(&bytes[start + 1..end]).map_err(|_| STALE)?;
        if content.is_empty() || !content.chars().all(|ch| ch.is_alphanumeric() || ch == '_') {
            return Err("Review this non-literal label in Python.".into());
        }
        Ok(format!("{0}{content}{0}", quote as char))
    };
    let old = literal(before)?;
    let new = literal(after)?;
    if before[start + old.len()..] != after[start + new.len()..] {
        return Err(STALE.into());
    }
    let line = before[..start].iter().filter(|b| **b == 10).count() + 1;
    let scope = super::slash(&change.path).ok_or(STALE)?;
    Ok(
        json!({"label_change":true,"scope":scope,"review":review,"digest":token,
        "diff":format!("{scope} · line {line} · label literal only\n- {old}\n+ {new}")}),
    )
}
