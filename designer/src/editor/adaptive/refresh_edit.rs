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

impl Project {
    pub(in crate::editor) fn edit_refresh(&self, mut edit: RefreshEdit) -> Result<Value, String> {
        if edit.acknowledged != edit.digest.is_some() {
            return Err("Review the Python and reader effects before saving.".into());
        }
        let scope = &edit.scope;
        if Path::new(scope).components().count() != 1 || !scope.ends_with(".py") {
            return Err(MISSING.into());
        }
        let visible = self.module_functions(scope)?;
        if !visible.contains(&edit.reader)
            || edit.writers.iter().any(|name| !visible.contains(name))
        {
            return Err("Select a visible reader and visible writers in the same module.".into());
        }
        let mut state = self.arrangement.lock().map_err(|_| STALE)?;
        if let Some(token) = &edit.digest {
            if !state
                .pending_refresh
                .as_ref()
                .is_some_and(|(expected, _, _)| expected == token)
            {
                return Err(STALE.into());
            }
        }
        state.pending = None;
        state.pending_sketch = None;
        state.reviewed = None;
        let pending = state.pending_refresh.take();
        if edit.digest.take().is_some() {
            let (_, reviewed, tx) = pending.ok_or(STALE)?;
            edit.acknowledged = false;
            if reviewed != edit {
                return Err(STALE.into());
            }
            canvas::verify(&self.root, scope, &edit.visual_revision)?;
            state.inverse = Some(tx.commit()?);
            state.redo = false;
            return Ok(json!({"saved":true}));
        }

        let selected = canvas::reviewed(&self.root, scope)?;
        if selected.revision != edit.visual_revision {
            return Err(STALE.into());
        }
        let snapshot = Snapshot::read(&selected.path)?;
        let bytes = snapshot.source_bytes()?;
        let source = std::str::from_utf8(&bytes).map_err(|_| STALE)?;
        let settings = transaction::read_layout(&self.root)?;
        let layout =
            std::str::from_utf8(settings.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
        let path = Path::new(scope);
        let plan = crate::refresh::plan(path, source, layout, &edit.reader, &edit.writers)?;
        let tx = Transaction::sketched_functions(
            &self.root,
            transaction::Change {
                path: path.into(),
                before: Some(bytes),
                after: Some(plan.text.into_bytes()),
            },
            vec![(path.with_extension("hug.toml"), snapshot.companion_bytes())],
        )?;
        if tx.reviewed_layout()? != settings.as_deref() {
            return Err(STALE.into());
        }
        canvas::verify(&self.root, scope, &edit.visual_revision)?;
        let token = nonce()?;
        let response = json!({"review":plan.review,"digest":token,"diff":super::super::creation::diff_with_context(&tx,0)?});
        state.pending_refresh = Some((token, edit, tx));
        Ok(response)
    }
}
