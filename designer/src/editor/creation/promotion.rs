//! Rebuild the saved placements before copying a reader into a public page.
//! Automatic siblings, passive snapshots and target-specific projections stay local.
use super::{connected, Component, Intent, Snapshot, Transaction, Workspace, STALE};
use crate::editor::adaptive::canvas;
use hug_source::adaptive::{
    self, settings,
    visual::{self, Block},
};
use std::path::Path;

#[derive(serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub struct Promotion {
    scope: String,
    revision: String,
}

const PLAIN: &str = "Copy one visible plain form and its unfiltered list reader with an explicit hug.refresh connection. Reset presentation overrides first.";
const CHANGED: &str =
    "The page no longer matches the saved canvas. Reopen the module before copying.";

// Only literal groups can be nested. Neither a tool nor a styled container
// can disappear inside a copied section.
fn matches_block(block: &Block, node: &Component) -> bool {
    let plain = Block {
        id: block.id.clone(),
        kind: block.kind.clone(),
        target: block.target.clone(),
        text: block.text.clone(),
        children: block.children.clone(),
        ..Block::default()
    };
    if *block != plain {
        return false;
    }
    match (block.kind.as_str(), node) {
        ("heading", Component::Heading { text, level: 1 }) | ("text", Component::Text { text }) => {
            block.text.as_ref() == Some(text)
        }
        ("column", Component::Column { children }) | ("row", Component::Row { children }) => {
            children.len() == block.children.len()
                && block
                    .children
                    .iter()
                    .zip(children)
                    .all(|(b, n)| matches_block(b, n))
        }
        _ => false,
    }
}

impl Promotion {
    pub(super) fn check(
        &self,
        root: &Path,
        inputs: &Workspace,
        intent: &Intent,
        tx: &Transaction,
        review: &mut Vec<String>,
    ) -> Result<(), String> {
        let scope = &self.scope;
        // Resolve the scope through the server's selected, sibling-only workspace.
        let source = inputs
            .get(scope)
            .filter(|_| inputs.len() == 1)
            .ok_or(PLAIN)?;
        canvas::verify(root, scope, &self.revision)?;
        let layout = std::str::from_utf8(tx.reviewed_layout()?.ok_or(STALE)?).map_err(|_| STALE)?;
        let (symbols, page) = adaptive::module_from_text(Path::new(scope), source)?;
        if page {
            return Err(PLAIN.into());
        }
        let (model, origins) =
            settings::resolve_model(adaptive::project(&symbols), layout, scope, true)?;
        let description = visual::describe(&symbols, layout, scope)?;
        let visible = visual::visible(
            &description,
            scope,
            &adaptive::sections(&model, &origins.organization),
        );
        let design = &description.design;
        let Intent::CreatePage {
            root: Component::Column { children },
            ..
        } = intent
        else {
            return Err(PLAIN.into());
        };
        if children.len() != design.blocks.len() {
            return Err(CHANGED.into());
        }
        let mut writer = None;
        let mut reader = None;
        for (block, node) in design.blocks.iter().zip(children) {
            if block.kind != "tool" {
                if !matches_block(block, node) {
                    return Err(CHANGED.into());
                }
                continue;
            }
            let target = match node {
                Component::Form { target, .. } | Component::Table { target, .. } => target,
                _ => return Err(CHANGED.into()),
            };
            let id = format!("{scope}:{}", target.name);
            let plain = Block {
                id: block.id.clone(),
                kind: "tool".into(),
                target: Some(id.clone()),
                ..Block::default()
            };
            if block != &plain
                || !visible.iter().any(|s| s.names.contains(&target.name))
                || design.results.contains_key(&id)
                || design.result_sources.contains_key(&id)
                || design.prefills.contains_key(&id)
                || design.prefills.values().any(|p| p.target == id)
            {
                return Err(PLAIN.into());
            }
            let symbol = symbols
                .iter()
                .find(|s| s.name == target.name)
                .ok_or(STALE)?;
            match node {
                Component::Form {
                    binding,
                    button,
                    clear_on_success,
                    focus_on_success,
                    ..
                } if writer.is_none() => {
                    let options = design.forms.get(&id).cloned().unwrap_or_default();
                    if description.results.contains_key(&id)
                        || options.confirmation.is_some()
                        || symbol
                            .fields
                            .iter()
                            .any(|f| f.reference || !f.item_fields.is_empty())
                    {
                        return Err(PLAIN.into());
                    }
                    let snapshot = Snapshot::read(&root.join(scope))?;
                    let tool = canvas::tool(symbol, 0, snapshot.toml())?;
                    let caption = (tool["button_saved"] == true)
                        .then(|| tool["button"].as_str())
                        .flatten();
                    if *binding != format!("{}_form", target.name)
                        || button.as_deref() != caption
                        || *clear_on_success != options.clear_on_success
                        || *focus_on_success != options.focus_on_success
                    {
                        return Err(CHANGED.into());
                    }
                    writer = Some((&symbol.name, binding));
                }
                Component::Table {
                    columns,
                    page_size: 20,
                    refresh_on: Some(binding),
                    refresh_every: None,
                    ..
                } if reader.is_none() => {
                    let rows = symbol.display_rows().ok_or(PLAIN)?;
                    if !symbol.fields.is_empty()
                        || rows.page_size.is_some()
                        || rows.after.len() != 1
                        || description
                            .results
                            .get(&id)
                            .is_none_or(|shape| shape.columns != *columns)
                    {
                        return Err(PLAIN.into());
                    }
                    reader = Some((&rows.after[0], binding));
                }
                _ => return Err(PLAIN.into()),
            }
        }
        if writer.is_none() || writer != reader {
            return Err(PLAIN.into());
        }
        connected::review_placements(inputs, std::iter::once(intent), review, true)?;
        tx.verify_current()
    }
}

#[cfg(test)]
mod tests {
    use crate::{
        editor::{Action, Project},
        run::Runner,
    };
    use serde_json::{json, Value};
    use std::{fs, sync::Mutex};

    const SOURCE: &str = r#"import hug
from dataclasses import dataclass
from pathlib import Path
Path(__file__).with_suffix('.imported').touch()

@dataclass
class Entry:
    title: str
    count: int

def save(title: str) -> str:
    return title

def recent() -> list[Entry]:
    raise RuntimeError('unexpected read')

def other(title: str) -> str:
    return title

hug.refresh(recent, after=save)
"#;
    const LAYOUT: &str = r#"[visual."parts.py"]
version = 1
blocks = [
  {kind="heading", id="heading", text="Workshop"},
  {kind="tool", id="entry", target="parts.py:save"},
  {kind="tool", id="list", target="parts.py:recent"},
]
[visual."parts.py".forms."parts.py:save"]
clear_on_success = ["title"]
focus_on_success = "title"
"#;

    fn api(project: &Project, payload: Value) -> Result<Value, String> {
        let action: Action = serde_json::from_value(payload).unwrap();
        project.handle(
            action,
            &Mutex::new(Runner::new(&project.root.join("unused"))),
        )
    }

    fn fixture(source: &str, layout: &str) -> (tempfile::TempDir, Project, Value) {
        let folder = tempfile::tempdir().unwrap();
        let root = folder.path().canonicalize().unwrap();
        fs::write(root.join("parts.py"), source).unwrap();
        fs::write(root.join("hug.layout.toml"), layout).unwrap();
        fs::write(root.join("parts.hug.toml"), "[save]\nbutton='Record'\n").unwrap();
        let project = Project::discover(&root).unwrap();
        let revision = hug_source::adaptive::review(&root, "parts")
            .unwrap()
            .revision;
        let request = json!({"op":"create","mode":"preview",
        "promotion":{"scope":"parts.py","revision":revision},
        "intent":{"kind":"create_page","path":"app.py","name":"home","route":"/",
          "root":{"kind":"column","children":[
            {"kind":"heading","level":1,"text":"Workshop"},
            {"kind":"form","target":{"path":"parts.py","name":"save"},"binding":"save_form",
             "button":"Record","clear_on_success":["title"],"focus_on_success":"title"},
            {"kind":"table","target":{"path":"parts.py","name":"recent"},
             "columns":["title","count"],"page_size":20,"refresh_on":"save_form"}
          ]}}});
        (folder, project, request)
    }

    #[test]
    fn generated_fields_are_public_output_only_and_private_fields_stay_out() {
        let source=SOURCE.replace("import dataclass","import dataclass, field\nfrom datetime import datetime").replace("    count: int","    count: int\n    recorded: datetime = field(default_factory=datetime.now, init=False)\n    _secret: str = field(default='never echo', init=False)");
        let (_folder, project, mut request) = fixture(&source, LAYOUT);
        request["mode"] = json!("review");
        request["intent"]["root"]["children"][2]["columns"] = json!(["title", "count", "recorded"]);
        let review = api(&project, request.clone()).unwrap();
        assert!(review["review"]
            .to_string()
            .contains("Anyone can see title, count, recorded"));
        assert!(!review.to_string().contains("never echo"));
        request["intent"]["root"]["children"][2]["columns"] = json!(["title", "count", "_secret"]);
        assert!(api(&project, request).is_err());
    }

    #[test]
    fn exact_copy_rechecks_source_caption_and_layout_through_undo_and_redo() {
        let (_folder, project, mut request) = fixture(SOURCE, LAYOUT);
        let root = &project.root;
        let app = root.join("app.py");
        let layout = root.join("hug.layout.toml");
        let preview = api(&project, request.clone()).unwrap();
        assert!(preview.get("digest").is_none());
        request["mode"] = json!("review");
        let review = api(&project, request.clone()).unwrap();
        let notes = review["review"].to_string();
        assert!(notes.contains("Opening / automatically calls parts.py:recent"));
        assert!(notes.contains("Anyone can see title, count"));
        assert!(notes.contains("Read again after save_form succeeds."));
        assert!(!app.exists());
        request["mode"] = json!("save");
        request["digest"] = review["digest"].clone();
        assert!(api(&project, request.clone()).is_err());
        request["acknowledged"] = json!(true);
        for file in ["parts.py", "parts.hug.toml", "hug.layout.toml"] {
            let path = root.join(file);
            let before = fs::read_to_string(&path).unwrap();
            fs::write(&path, format!("{before}# changed\n")).unwrap();
            assert!(api(&project, request.clone()).is_err());
            fs::write(path, before).unwrap();
        }
        assert!(!app.exists());
        let saved = api(&project, request).unwrap();
        let id = saved["target"].as_u64().unwrap() as usize;
        let bytes = fs::read_to_string(&app).unwrap();
        assert!(
            bytes.contains("refresh_on=save_form.success") && bytes.contains("clear_on_success=")
        );
        assert!(!bytes.contains("other"));
        for removing in [true, false] {
            let review = project.history(id, None).unwrap();
            fs::write(&layout, format!("{LAYOUT}# changed\n")).unwrap();
            assert!(project
                .history(id, Some(review["digest"].as_str().unwrap().into()))
                .is_err());
            assert_eq!(app.exists(), removing);
            fs::write(&layout, LAYOUT).unwrap();
            let review = project.history(id, None).unwrap();
            project
                .history(id, Some(review["digest"].as_str().unwrap().into()))
                .unwrap();
            assert_eq!(app.exists(), !removing);
        }
        assert_eq!(fs::read_to_string(app).unwrap(), bytes);
        assert!(!root.join("parts.imported").exists());
    }

    #[test]
    fn deny_changed_controls_even_at_preview() {
        let (_folder, project, request) = fixture(SOURCE, LAYOUT);
        for (key, value) in [
            ("/promotion/revision", json!("old")),
            ("/intent/root/children/0/text", json!("Different")),
            ("/intent/root/children/1/button", json!("Changed")),
            ("/intent/root/children/1/focus_on_success", Value::Null),
            ("/intent/root/children/1/clear_on_success", json!([])),
            ("/intent/root/children/1/target/name", json!("other")),
            ("/intent/root/children/2/columns", json!(["title"])),
            ("/intent/root/children/2/page_size", json!(100)),
            ("/intent/root/children/2/refresh_on", Value::Null),
        ] {
            let mut changed = request.clone();
            *changed.pointer_mut(key).unwrap() = value;
            assert!(api(&project, changed).is_err(), "{key}");
        }
        for source in [
            SOURCE.replace("hug.refresh(recent, after=save)", ""),
            SOURCE.replace("after=save", "after=(save, other)"),
            SOURCE.replace("after=save", "after=other"),
            SOURCE.replace("recent()", "recent(*, category: str = 'All')"),
        ] {
            let (_folder, project, request) = fixture(&source, LAYOUT);
            assert!(api(&project, request).is_err());
        }
        for layout in [
            LAYOUT.replace("blocks =", "members=['parts.py:save']\nblocks ="),
            LAYOUT.replace("id=\"entry\"", "id=\"entry\", padding=9"),
            format!("{LAYOUT}confirmation='Continue?'\n"),
            format!("{LAYOUT}[visual.'parts.py'.results.'parts.py:recent'.shared]\nkind='cards'\n"),
        ] {
            let (_folder, project, request) = fixture(SOURCE, &layout);
            assert!(api(&project, request).is_err(), "{layout}");
        }
    }
}
