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

#[derive(serde::Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct LinkEdit {
    scope: String,
    visual_revision: String,
    record: String,
    field: String,
    alias: String,
    digest: Option<String>,
    #[serde(default)]
    acknowledged: bool,
}

pub(super) enum ModelReview {
    Label(Value),
    Link { review: Value, alias: String },
}

#[derive(PartialEq)]
pub(in crate::editor) enum SourceEdit {
    Refresh(RefreshEdit),
    Label(LabelEdit),
    Link(LinkEdit),
}
pub(super) struct PendingSource {
    pub token: String,
    edit: SourceEdit,
    tx: Transaction,
    model_review: Option<ModelReview>,
}

impl Project {
    pub(in crate::editor) fn edit_declaration(
        &self,
        mut edit: SourceEdit,
    ) -> Result<Value, String> {
        let (digest, acknowledged) = match &mut edit {
            SourceEdit::Refresh(e) => (e.digest.take(), std::mem::take(&mut e.acknowledged)),
            SourceEdit::Label(e) => (e.digest.take(), std::mem::take(&mut e.acknowledged)),
            SourceEdit::Link(e) => (e.digest.take(), std::mem::take(&mut e.acknowledged)),
        };
        let (scope, revision) = match &edit {
            SourceEdit::Refresh(e) => (&e.scope, &e.visual_revision),
            SourceEdit::Label(e) => (&e.scope, &e.visual_revision),
            SourceEdit::Link(e) => (&e.scope, &e.visual_revision),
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
                model_review,
                ..
            } = pending.ok_or(STALE)?;

            if reviewed != edit {
                return Err(STALE.into());
            }
            canvas::verify(&self.root, scope, revision)?;
            state.inverse = Some(tx.commit()?);
            state.membership = None;
            state.model_review = model_review;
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
        let (text, review, model_review) = match &edit {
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
                (plan.text, review.clone(), Some(ModelReview::Label(review)))
            }
            SourceEdit::Link(e) => {
                if !Transaction::isolated(&self.root, scope, source)
                    || snapshot.companion_bytes().is_some()
                    || settings.is_some()
                {
                    return Err(
                        "Choose a standalone module without existing presentation settings.".into(),
                    );
                }
                let choices = crate::model_edit::link::choices(path, source);
                let choice = choices
                    .iter()
                    .find(|c| c.record == e.record && c.field == e.field && c.alias == e.alias)
                    .ok_or(STALE)?;
                let plan =
                    crate::model_edit::link::plan(path, source, &e.record, &e.field, &e.alias)?;
                let review=json!([
                    format!("{}.{} → {} via {}. Affected inputs: {}",e.record,e.field,choice.target,e.alias,plan.uses.join(", ")),
                    format!("The picker looks up {}.{} and an ID. Check who can see and search these values.",choice.target,choice.label),
                    "With the reference, hug checks the selected record before submission. Plain Python still receives an integer. Without the reference, the field accepts integers without this lookup.",
                    "Only the input annotation changes. No data is migrated. Confirm this record is never persisted, including by external code."
                ]);
                (
                    plan.text,
                    review.clone(),
                    Some(ModelReview::Link {
                        review,
                        alias: e.alias.clone(),
                    }),
                )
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
        let tx = if matches!(model_review, Some(ModelReview::Link { .. })) {
            tx.single_source()?
        } else {
            tx
        };
        if tx.reviewed_layout()? != settings.as_deref() {
            return Err(STALE.into());
        }
        canvas::verify(&self.root, scope, revision)?;
        let token = nonce()?;
        let response = if let Some(ref model) = model_review {
            model_response(&tx, &token, model)?
        } else {
            json!({"review":review,"digest":token,"diff":super::super::creation::diff_with_context(&tx,0)?})
        };
        state.pending_source = Some(PendingSource {
            token,
            edit,
            tx,
            model_review,
        });
        Ok(response)
    }
}

pub(super) fn model_response(
    tx: &Transaction,
    token: &str,
    model: &ModelReview,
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
    let scope = super::slash(&change.path).ok_or(STALE)?;
    let line = before[..mismatch].iter().filter(|b| **b == 10).count() + 1;
    let review = match model {
        ModelReview::Link { review, alias } => {
            let (a, b) = ("int", alias.as_str());
            let replace = |old: &str, new: &str| {
                let common = old
                    .bytes()
                    .zip(new.bytes())
                    .take_while(|(a, b)| a == b)
                    .count();
                let Some(start) = mismatch.checked_sub(common) else {
                    return false;
                };
                before[start..].starts_with(old.as_bytes())
                    && after[start..].starts_with(new.as_bytes())
                    && before[start + old.len()..] == after[start + new.len()..]
            };
            let (old, new) = if replace(a, b) {
                (a, b)
            } else if replace(b, a) {
                (b, a)
            } else {
                return Err(STALE.into());
            };
            return Ok(
                json!({"link_change":true,"scope":scope,"review":review,"digest":token,
                "diff":format!("{scope} · line {line} · field annotation only\n- {old}\n+ {new}")}),
            );
        }
        ModelReview::Label(review) => review,
    };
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
    Ok(
        json!({"label_change":true,"scope":scope,"review":review,"digest":token,
        "diff":format!("{scope} · line {line} · label literal only\n- {old}\n+ {new}")}),
    )
}
