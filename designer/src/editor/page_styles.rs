//! An authored page edits only its own sparse Flutter appearance rules.
use super::{creation::diff_with_context, reversal::nonce, Project, Target, STALE};
use crate::{
    pages,
    storage::Snapshot,
    transaction::{self, Transaction},
};
use hug_source::adaptive::appearance;
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    sync::Arc,
};

#[derive(Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Edit {
    target: usize,
    revision: String,
    layout_revision: String,
    placement: Option<String>,
    rules: appearance::Rules,
    digest: Option<String>,
    #[serde(default)]
    acknowledged: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Undo {
    reverse: String,
    target: usize,
    digest: Option<String>,
    #[serde(default)]
    acknowledged: bool,
}

struct History {
    scope: String,
    reverse: String,
    target: Arc<Target>,
    revision: String,
    tx: Transaction,
    reviewed: Option<String>,
}

#[derive(Default)]
pub(super) struct State {
    pending: Option<(Edit, History)>,
    inverse: Option<History>,
}

pub(super) fn stamp(bytes: Option<&[u8]>) -> String {
    match bytes {
        None => "absent".into(),
        Some(data) => format!("{:x}", Sha256::digest(data)),
    }
}

// Resolve only the direct public page. An explicit container key starts
// another namespace. Unkeyed controls still claim their function names and
// can collide with explicit keys even though we do not offer to style them.
fn placement_nodes(doc: &Value) -> BTreeMap<&str, &Value> {
    let mut controls = BTreeMap::new();
    if !doc["readonly"].is_null()
        || doc.get("actor").is_some()
        || doc["shared"] == true
        || doc.get("page_parameter").is_some()
        || !doc["page"]["route"]
            .as_str()
            .is_some_and(hug_source::literal_route)
    {
        return controls;
    }
    let mut claimed = BTreeSet::new();
    let mut handlers = BTreeMap::new();
    let mut nodes = vec![&doc["page"]["root"]];
    while let Some(node) = nodes.pop() {
        let key = node["properties"]["key"]["value"].as_str();
        if let Some(id) = key {
            if !hug_source::valid_component_key(id) || !claimed.insert(id) {
                return BTreeMap::new();
            }
        }
        match node["kind"].as_str() {
            Some("row" | "column") => {
                if key.is_none() {
                    nodes.extend(node["children"].as_array().into_iter().flatten());
                }
            }
            Some("form" | "table") => {
                let Some(name) = node["target"].as_str() else {
                    return BTreeMap::new();
                };
                if handlers
                    .insert(name, key.is_some())
                    .is_some_and(|explicit| !explicit || key.is_none())
                {
                    return BTreeMap::new();
                }
                if key.is_none() && !claimed.insert(name) {
                    return BTreeMap::new();
                }
                controls.insert(key.unwrap_or(name), node);
            }
            Some("heading" | "text" | "link" | "image") => (),
            _ => return BTreeMap::new(),
        }
    }
    controls
}

pub(super) fn placement_appearance(
    doc: &mut Value,
    text: &str,
    file: &str,
    page: &str,
) -> Result<(), String> {
    let mut saved = appearance::placements(text, file, page)?;
    let mut styles = BTreeMap::new();
    let mut results = BTreeMap::new();
    let mut unmatched = false;
    for (key, node) in placement_nodes(doc) {
        let layer = saved.remove(key).unwrap_or_default();
        if node["properties"]["key"]["value"].is_string() {
            styles.insert(key.to_owned(), layer.rules);
        } else if !layer.rules.is_empty() {
            unmatched = true;
        }
        // The authored reader's implicit key is sufficient to preview a
        // promoted result. It never grants permission to edit a style.
        if let Some(view) = layer.result {
            if node["kind"] == "table"
                && node.get("row_edit").is_none()
                && node["fields"] == json!(layer.columns)
            {
                results.insert(key.to_owned(), view);
            } else {
                unmatched = true;
            }
        }
    }
    if unmatched || !saved.is_empty() {
        doc["placement_warning"] = json!("Some saved styles or result views cannot be previewed here. Check the component keys, ordered table columns and hug.layout.toml before reusing a key.");
    }
    doc["placement_styles"] = json!(styles);
    doc["placement_results"] = json!(results);
    Ok(())
}

// For a replacement the planner edits one inline TOML value. Show the
// precise assignment with its line number, never a neighboring comment.
// Check the unchanged bytes on both sides again for inverse reviews.
fn style_diff(tx: &Transaction) -> Result<String, String> {
    let [change] = tx.changes() else {
        return Err(STALE.into());
    };
    let old =
        std::str::from_utf8(change.before.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
    let new =
        std::str::from_utf8(change.after.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
    if old.starts_with(new) || new.starts_with(old) {
        return diff_with_context(tx, 0);
    }
    let (line, (a, b)) = old
        .lines()
        .zip(new.lines())
        .enumerate()
        .find(|(_, (a, b))| a != b)
        .ok_or(STALE)?;
    fn assignment(line: &str) -> Result<&str, String> {
        let span = toml_edit::Document::parse(line)
            .ok()
            .and_then(|doc| doc.get("rules")?.span())
            .ok_or("Place page rules on their own line before editing styles.")?;
        Ok(&line[..span.end])
    }
    let before = assignment(a)?;
    let after = assignment(b)?;
    let start: usize = old.split_inclusive('\n').take(line).map(str::len).sum();
    if old.get(..start) != new.get(..start)
        || old.get(start + before.len()..) != new.get(start + after.len()..)
    {
        return Err(STALE.into());
    }
    let number = line + 1;
    Ok(format!("hug.layout.toml · assignment on line {number} (unchanged suffix omitted)\n-{before}\n+{after}\n"))
}

impl History {
    fn verify(&self, target: &Arc<Target>) -> Result<(), String> {
        if !Arc::ptr_eq(target, &self.target)
            || pages::revision(&target.source, &Snapshot::read(&target.source)?)? != self.revision
        {
            return Err(STALE.into());
        }
        self.tx.verify_current()
    }

    fn preview(&mut self) -> Result<Value, String> {
        let token = nonce()?;
        let note = if self
            .scope
            .split_once(':')
            .is_some_and(|(_, suffix)| suffix.contains('/'))
        {
            "Only this component’s Flutter appearance changes in hug.layout.toml. The style follows the key, even if a function name later supplies the same implicit key. Python, access and website CSS stay unchanged."
        } else {
            "Only this page’s Flutter appearance changes in hug.layout.toml. Existing site settings can override page styles. Python, access and website CSS stay unchanged."
        };
        let result = json!({"digest":token,"diff":style_diff(&self.tx)?,
        "review":[self.scope,note]});
        self.reviewed = Some(token);
        Ok(result)
    }
    fn commit(mut self, target: &Arc<Target>, token: String) -> Result<Self, String> {
        if self.reviewed.take() != Some(token) {
            return Err(STALE.into());
        }
        self.verify(target)?;
        self.tx = self.tx.commit()?;
        Ok(self)
    }
}

impl Project {
    pub(super) fn page_style(&self, mut edit: Edit) -> Result<Value, String> {
        let target = self.target(edit.target)?;
        let mut state = self.page_styles.lock().map_err(|_| STALE)?;

        if edit.acknowledged != edit.digest.is_some() {
            return Err(STALE.into());
        }
        if let Some(token) = edit.digest.take() {
            edit.acknowledged = false;
            if state
                .pending
                .as_ref()
                .and_then(|(_, h)| h.reviewed.as_ref())
                != Some(&token)
            {
                return Err(STALE.into());
            }
            let (approved, history) = state.pending.take().ok_or(STALE)?;
            if approved != edit {
                return Err(STALE.into());
            }
            let result = json!({"saved":true,"reverse":history.reverse});
            state.inverse = Some(history.commit(&target, token)?);
            return Ok(result);
        }
        state.pending = None;
        if let Some(history) = &mut state.inverse {
            history.reviewed = None;
        }
        let snapshot = Snapshot::read(&target.source)?;
        let doc = pages::describe(&target.source, &target.name, &snapshot)?.ok_or(STALE)?;
        if doc["revision"] != edit.revision
            || doc["page"]["root"]["kind"]
                .as_str()
                .is_none_or(|k| k == "opaque")
        {
            return Err(STALE.into());
        }
        let path = target.source.strip_prefix(&self.root).map_err(|_| STALE)?;
        let file = path
            .to_str()
            .ok_or(STALE)?
            .replace(std::path::MAIN_SEPARATOR, "/");
        let before = transaction::read_layout(&self.root)?;
        if stamp(before.as_deref()) != edit.layout_revision {
            return Err(STALE.into());
        }
        let text = std::str::from_utf8(before.as_deref().unwrap_or_default()).map_err(|_| STALE)?;
        let mut scope = format!("{file}:{}", target.name);
        if let Some(key) = &edit.placement {
            if !placement_nodes(&doc)
                .get(key.as_str())
                .is_some_and(|node| node["properties"]["key"]["value"].is_string())
            {
                return Err(
                    "Select a direct form or table with a unique explicit key on a public page."
                        .into(),
                );
            }
            super::find(&target.source, &target.name)?;
            scope.push('/');
            scope.push_str(key);
        }
        let candidate = appearance::plan(text, &scope, &edit.rules)?;
        // Even a zero-context line diff would echo the last unrelated line
        // when the append also supplies its missing newline.
        if candidate.starts_with(text)
            && !text.is_empty()
            && !text.ends_with('\n')
            && candidate != text
        {
            return Err(
                "Add a final newline to hug.layout.toml before appending a page style.".into(),
            );
        }
        let after = Some(candidate.into_bytes());
        let tx = if self.scope.recursive() {
            let mut files = transaction::layout_sources(&self.root)?;
            files.push((path.with_extension("hug.toml"), snapshot.companion_bytes()));
            Transaction::layout(&self.root, before, after, files)?
        } else {
            Transaction::module_layout(
                &self.root,
                path,
                before,
                after,
                snapshot.source_bytes()?,
                snapshot.companion_bytes(),
            )?
        };
        let mut history = History {
            reverse: nonce()?,
            scope,
            target: target.clone(),
            revision: edit.revision.clone(),
            tx,
            reviewed: None,
        };
        history.verify(&target)?;
        let result = history.preview()?;
        state.pending = Some((edit, history));
        Ok(result)
    }
    pub(super) fn page_style_undo(&self, edit: Undo) -> Result<Value, String> {
        let target = self.target(edit.target)?;
        let mut state = self.page_styles.lock().map_err(|_| STALE)?;
        let history = state.inverse.as_mut().ok_or(STALE)?;
        if history.reverse != edit.reverse || !Arc::ptr_eq(&history.target, &target) {
            return Err(STALE.into());
        }
        transaction::begin_inverse(
            &mut history.reviewed,
            edit.digest.as_deref(),
            edit.acknowledged,
        )?;
        history.verify(&target)?;
        if edit.digest.is_some() {
            let next = nonce()?;
            history.tx.commit_in_place()?;
            history.reverse = next;
            return Ok(json!({"saved":true,"reverse":history.reverse}));
        }
        history.preview()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::run::Runner;
    use std::{fs, path::Path, sync::Mutex};

    const APP:&str="import hug\nfrom pathlib import Path\nPath('imported').touch()\n@hug.page('/')\ndef home():return hug.heading('Tools')\n";
    const BASE: &str =
        "# private note\r\n[appearance.project]\r\nversion=1\r\nrules={shared={scale=110}}\r\n";
    fn call(project: &Project, action: Value) -> Result<Value, String> {
        project.handle(
            serde_json::from_value(action).unwrap(),
            &Mutex::new(Runner::new(Path::new("unused"))),
        )
    }
    fn edit(project: &Project) -> Value {
        let doc = project.open_target(0).unwrap();
        json!({"op":"page_style","target":0,"revision":doc["revision"],"layout_revision":doc["layout_revision"],"rules":{"narrow":{"scale":125}}})
    }
    fn approve(project: &Project, mut command: Value) -> Value {
        let reviewed = call(project, command.clone()).unwrap();
        assert!(!reviewed.to_string().contains("private"));
        command["digest"] = reviewed["digest"].clone();
        command["acknowledged"] = json!(true);
        command
    }
    #[test]
    fn reviewed_page_rules_are_local_and_reversible_in_file_and_folder() {
        for folder in [false, true] {
            let d = tempfile::tempdir().unwrap();
            let root = d.path().canonicalize().unwrap();
            let file = root.join("board.py");
            let layout = root.join("hug.layout.toml");
            fs::write(&file, APP).unwrap();
            fs::write(&layout, BASE).unwrap();
            let project = if folder {
                Project::discover(&root)
            } else {
                Project::file(&file)
            }
            .unwrap();
            let save = approve(&project, edit(&project));
            assert_eq!(fs::read_to_string(&layout).unwrap(), BASE);
            let saved = call(&project, save.clone()).unwrap();
            assert_eq!(saved["saved"], true);
            assert!(call(&project, save).is_err());
            let new = fs::read_to_string(&layout).unwrap();
            assert!(
                new.starts_with(BASE)
                    && new.contains("board.py:home")
                    && new.contains("scale = 125")
            );
            let mut undo = json!({"op":"page_style_undo","target":0,"reverse":saved["reverse"]});
            let stale = approve(&project, undo.clone());
            fs::write(&layout, "# changed").unwrap();
            assert!(call(&project, stale.clone()).is_err());
            fs::write(&layout, &new).unwrap();
            assert!(call(&project, stale).is_err());
            for expected in [BASE, &new] {
                let next = call(&project, approve(&project, undo.clone())).unwrap();
                assert!(call(&project, undo.clone()).is_err());
                undo["reverse"] = next["reverse"].clone();
                assert_eq!(fs::read_to_string(&layout).unwrap(), expected);
            }
            let mut reset = edit(&project);
            reset["rules"] = json!({});
            call(&project, approve(&project, reset)).unwrap();
            assert_eq!(
                project.open_target(0).unwrap()["appearance"][2]["rules"],
                json!({})
            );
            assert_eq!(fs::read_to_string(&file).unwrap(), APP);
            assert!(!root.join("imported").exists());
        }
    }
    #[test]
    fn refuse_stale_unreviewed_or_disclosing_page_rule_changes() {
        let d = tempfile::tempdir().unwrap();
        let root = d.path().canonicalize().unwrap();
        let file = root.join("board.py");
        let layout = root.join("hug.layout.toml");
        fs::write(&file, APP).unwrap();
        let project = Project::file(&file).unwrap();
        let first = edit(&project);
        let mut pending = approve(&project, first.clone());
        pending["rules"] = json!({});
        assert!(call(&project, pending).is_err());
        let pending = approve(&project, first.clone());
        fs::write(&layout, BASE).unwrap();
        assert!(call(&project, pending).is_err());
        assert!(call(&project, first).is_err());
        let pending = approve(&project, edit(&project));
        fs::write(&file, format!("{APP}# changed")).unwrap();
        assert!(call(&project, pending).is_err());
        assert_eq!(fs::read_to_string(&layout).unwrap(), BASE);
        fs::write(&layout, "# private").unwrap();
        let err = call(&project, edit(&project)).unwrap_err();
        assert!(!err.contains("private"));

        let commented = "[appearance.\"board.py:home\"]\r\nversion=1\r\nrules = {shared={scale=110}}  # private }\r\n# private\r\n";
        fs::write(&layout, commented).unwrap();
        let command = edit(&project);
        let review = call(&project, command.clone()).unwrap();
        let diff = review["diff"].as_str().unwrap();
        assert!(
            diff.contains("line 3")
                && diff.contains("-rules = {shared={scale=110}}")
                && diff.contains("scale = 125")
        );
        let mut receipt = call(&project, approve(&project, command)).unwrap();
        let changed = fs::read_to_string(&layout).unwrap();
        assert!(changed.ends_with("  # private }\r\n# private\r\n"));
        for expected in [commented, &changed] {
            let undo = json!({"op":"page_style_undo","target":0,"reverse":receipt["reverse"]});
            receipt = call(&project, approve(&project, undo)).unwrap();
            assert_eq!(fs::read_to_string(&layout).unwrap(), expected);
        }
    }

    const KEYED: &str = r#"import hug
from pathlib import Path
Path(__file__).with_suffix('.imported').touch()
def save(note: str): raise AssertionError
def recent(): raise AssertionError
@hug.page('/')
def home():
    entry = hug.form(save, key='editor')
    return hug.column(hug.row(entry), hug.table(recent, columns=['note'], key='history'))
"#;

    #[test]
    fn placement_review_rechecks_identity_and_reverses_one_inline_value() {
        let d = tempfile::tempdir().unwrap();
        let root = d.path().canonicalize().unwrap();
        let file = root.join("board.py");
        let layout = root.join("hug.layout.toml");
        fs::write(&file, KEYED).unwrap();
        let original = format!("{BASE}[appearance.\"board.py:home/editor\"]\r\nversion=1\r\nrules={{wide={{scale=120}}}} # private\r\n[appearance.\"board.py:home/obsolete\"]\r\nversion=1\r\nrules={{shared={{scale=145}}}}\r\n[appearance.\"board.py:other/history\"]\r\nversion=1\r\nrules={{wide={{scale=105}}}}\r\n");
        fs::write(&layout, &original).unwrap();
        let open = || Project::one(&file, "home").unwrap();
        let project = open();
        let doc = project.open_target(0).unwrap();
        assert_eq!(
            doc["placement_styles"],
            json!({"editor":{"wide":{"scale":120}},"history":{}}),
            "{doc}"
        );
        assert!(doc["placement_warning"].is_string());
        assert!(!doc.to_string().contains("obsolete"));
        let mut command = edit(&project);
        command["placement"] = json!("editor");
        let review = call(&project, command.clone()).unwrap();
        assert_eq!(review["review"][0], "board.py:home/editor");
        assert!(!review.to_string().contains("private"));
        assert_eq!(fs::read_to_string(&layout).unwrap(), original);
        let mut switched = approve(&project, command.clone());
        switched["placement"] = json!("history");
        assert!(call(&project, switched).is_err());
        let pending = approve(&project, command.clone());
        fs::write(&file, KEYED.replace("'editor'", "'changed'")).unwrap();
        assert!(call(&project, pending).is_err());
        fs::write(&file, KEYED).unwrap();
        let pending = approve(&project, command.clone());
        fs::write(&layout, format!("{original}# changed")).unwrap();
        assert!(call(&project, pending).is_err());
        assert!(call(&project, command.clone()).is_err());
        fs::write(&layout, &original).unwrap();
        let receipt = call(&project, approve(&project, command)).unwrap();
        let applied = open().open_target(0).unwrap();
        assert_eq!(
            applied["placement_styles"],
            json!({"editor":{"narrow":{"scale":125}},"history":{}})
        );
        assert_eq!(applied["appearance"], doc["appearance"]);
        assert!(fs::read_to_string(&layout)
            .unwrap()
            .contains(" # private\r\n"));
        let undo = json!({"op":"page_style_undo","target":0,"reverse":receipt["reverse"]});
        call(&project, approve(&project, undo)).unwrap();
        assert_eq!(fs::read_to_string(&layout).unwrap(), original);
        let mut table = edit(&project);
        table["placement"] = json!("history");
        call(&project, approve(&project, table)).unwrap();
        assert_eq!(
            open().open_target(0).unwrap()["placement_styles"]["history"],
            json!({"narrow":{"scale":125}})
        );
        let mut reset = edit(&project);
        reset["placement"] = json!("history");
        reset["rules"] = json!({});
        call(&project, approve(&project, reset)).unwrap();
        assert_eq!(
            open().open_target(0).unwrap()["placement_styles"],
            doc["placement_styles"]
        );
        assert_eq!(fs::read_to_string(&file).unwrap(), KEYED);
        assert!(!file.with_extension("imported").exists());
    }

    #[test]
    fn deny_implicit_ambiguous_scoped_dynamic_shared_and_guarded_keys() {
        let d = tempfile::tempdir().unwrap();
        let file = d.path().canonicalize().unwrap().join("board.py");
        let helper = "def helper(): return hug.column(hug.heading('Help'), hug.text('Note'))\n@hug.page('/')";
        let guarded = "def identify(request) -> str: raise PermissionError\n@hug.page('/', provide={'_actor':identify})\ndef home(*, _actor):";
        for (source, key) in [
            (KEYED.replace(", key='editor'", ""), "save"),
            (KEYED.replace("'history'", "'editor'"), "editor"),
            (
                KEYED
                    .replace("key='editor'", "key='recent'")
                    .replace(", key='history'", ""),
                "recent",
            ),
            (
                KEYED.replace("hug.row(entry)", "hug.row(entry, key='group')"),
                "editor",
            ),
            (
                KEYED.replace("hug.row(entry)", "hug.row(entry, key='group')"),
                "group",
            ),
            (KEYED.replace("'editor'", "key_name"), "editor"),
            (
                KEYED.replace("hug.row(entry)", "hug.row(entry, other())"),
                "editor",
            ),
            (
                KEYED
                    .replace("@hug.page('/')", helper)
                    .replace("hug.row(entry)", "hug.row(entry, helper())"),
                "editor",
            ),
            (
                KEYED.replace("@hug.page('/')\ndef home():", guarded),
                "editor",
            ),
            (KEYED.to_owned(), "editor/other"),
        ] {
            fs::write(&file, &source).unwrap();
            let project = Project::one(&file, "home").unwrap();
            let doc = project.open_target(0).unwrap();
            assert!(doc["placement_styles"].get(key).is_none(), "{source} {doc}");
            let mut command = edit(&project);
            command["layout_revision"] = json!("absent");
            command["placement"] = json!(key);
            assert!(call(&project, command).is_err(), "{source}");
        }
        assert!(!file.with_extension("imported").exists());
        assert!(!d.path().join("hug.layout.toml").exists());
    }
    #[test]
    fn placement_warning_is_confined_to_unmatched_rules_on_the_open_page() {
        let d = tempfile::tempdir().unwrap();
        let root = d.path().canonicalize().unwrap();
        let file = root.join("board.py");
        fs::write(&file, KEYED).unwrap();
        let layout = root.join("hug.layout.toml");
        let project = Project::one(&file, "home").unwrap();
        let external =
            "[appearance.\"board.py:other/secret\"]\nversion=1\nrules={shared={scale=170}}\n";
        fs::write(&layout, external).unwrap();
        assert!(project
            .open_target(0)
            .unwrap()
            .get("placement_warning")
            .is_none());
        fs::write(&layout, external.replace("other/secret", "home/editor")).unwrap();
        assert!(project
            .open_target(0)
            .unwrap()
            .get("placement_warning")
            .is_none());
        fs::write(&file, KEYED.replace(", key='editor'", "")).unwrap();
        let doc = project.open_target(0).unwrap();
        assert!(doc["placement_warning"].is_string());
        assert!(doc["placement_styles"].get("editor").is_none());
        assert!(!doc["placement_warning"]
            .as_str()
            .unwrap()
            .contains("editor"));
    }

    #[test]
    fn promoted_views_reopen_on_the_exact_public_table_only() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let file = root.join("app.py");
        let layout = root.join("hug.layout.toml");
        let source = r#"import hug
from activities import activities, create_activity
@hug.page("/")
def home():
    create_activity_form = hug.form(create_activity)
    return hug.column(hug.row(create_activity_form, hug.table(activities, columns=["title", "author", "timestamp"], page_size=20, refresh_on=create_activity_form.success)))
"#;
        let fixture = include_str!("../../flutter/fixtures/activities.py");
        fs::write(root.join("activities.py"), format!("from pathlib import Path\nPath(__file__).with_suffix('.imported').touch()\n{fixture}")).unwrap();
        let original =
            "[appearance.\"app.py:other/unrelated\"]\nversion=1\nrules={shared={scale=170}}\n";
        let view = json!({"narrow":{"kind":"cards","title":"title","subtitle":"author"},"wide":{"kind":"table","fields":["title","timestamp","author"]}});
        let columns = [
            "title".to_owned(),
            "author".to_owned(),
            "timestamp".to_owned(),
        ];
        let mapped = |key: &str| {
            appearance::plan_result(
                original,
                &format!("app.py:home/{key}"),
                &columns,
                &serde_json::from_value(view.clone()).unwrap(),
            )
            .unwrap()
        };
        for (key, app) in [
            ("activities", source.to_owned()),
            (
                "history",
                source.replace("page_size=20", "key='history', page_size=20"),
            ),
        ] {
            fs::write(&file, app).unwrap();
            fs::write(&layout, mapped(key)).unwrap();
            let project = Project::one(&file, "home").unwrap();
            let doc = project.open_target(0).unwrap();
            assert_eq!(doc["placement_results"], json!({(key):view}), "{doc}");
            assert!(doc.get("placement_warning").is_none());
            assert!(!doc.to_string().contains("unrelated"));
            assert_eq!(doc["placement_styles"].get(key).is_some(), key == "history");
            let mut command = edit(&project);
            command["placement"] = json!(key);
            if key == "activities" {
                assert!(call(&project, command).is_err());
            } else {
                call(&project, approve(&project, command)).unwrap();
                let after = project.open_target(0).unwrap();
                assert_eq!(after["placement_results"], doc["placement_results"]);
                assert_eq!(
                    after["placement_styles"][key],
                    json!({"narrow":{"scale":125}})
                );
            }
        }
        fs::write(&layout, mapped("activities")).unwrap();
        for changed in [
            source.replace(r#""title", "author""#, r#""author", "title""#),
            source.replace("page_size=20", "key='other', page_size=20"),
            source.replace("hug.form(create_activity)", "hug.form(create_activity, key='activities')"),
            source.replace(".success)))", ".success), key='group'))"),
            source.replace("@hug.page(\"/\")\ndef home():", "def identify(request) -> str: raise PermissionError\n@hug.page('/', provide={'_actor': identify})\ndef home(*, _actor):"),
        ] {
            fs::write(&file, &changed).unwrap();
            let doc = Project::one(&file, "home").unwrap().open_target(0).unwrap();
            assert_eq!(doc["placement_results"], json!({}), "{changed}");
            assert!(doc["placement_warning"].is_string());
            assert!(!doc.to_string().contains("unrelated"));
        }
        assert!(!root.join("activities.imported").exists());
        assert_eq!(fs::read_to_string(layout).unwrap(), mapped("activities"));
    }

    #[test]
    fn never_apply_a_result_to_a_correction_table_or_to_a_form() {
        let text = r#"[appearance."app.py:home/history"]
version=1
rules={wide={scale=125}}
columns=["title"]
result={shared={kind="table"}}
"#;
        for (kind, edit) in [("table", true), ("form", false)] {
            let mut doc = json!({"page":{"route":"/","root":{"kind":kind,"target":"recent","properties":{"key":{"value":"history"}},"fields":["title"]}}});
            if edit {
                doc["page"]["root"]["row_edit"] = json!({"form":"correct"});
            }
            placement_appearance(&mut doc, text, "app.py", "home").unwrap();
            assert!(doc["placement_warning"].is_string());
            assert_eq!(doc["placement_results"], json!({}));
            assert_eq!(
                doc["placement_styles"]["history"],
                json!({"wide":{"scale":125}})
            );
        }
    }
}
