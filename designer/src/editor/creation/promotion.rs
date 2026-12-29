//! Rebuild the saved placements before copying a reader into a public page.
//! Automatic siblings and target-specific projections stay local.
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

const PLAIN: &str = "Copy one visible plain form and its unfiltered list reader with a single verified writer. Reset presentation overrides first.";
const CHANGED: &str =
    "The page no longer matches the saved canvas. Reopen the module before copying.";

// Match the tree before checking the pair. Flattening first would allow a
// request to move, reorder or omit children of the saved layout.
fn match_tree<'a>(
    blocks: &[Block],
    nodes: &'a [Component],
    tools: &mut Vec<&'a Component>,
) -> Result<(), String> {
    if blocks.len() != nodes.len() {
        return Err(CHANGED.into());
    }
    for (block, node) in blocks.iter().zip(nodes) {
        let plain = Block {
            id: block.id.clone(),
            kind: block.kind.clone(),
            target: block.target.clone(),
            text: block.text.clone(),
            children: block.children.clone(),
            ..Block::default()
        };
        if *block != plain {
            return Err(PLAIN.into());
        }
        match (block.kind.as_str(), node) {
            ("heading", Component::Heading { text, level: 1 })
            | ("text", Component::Text { text })
                if block.text.as_ref() == Some(text) => {}
            ("column", Component::Column { children }) | ("row", Component::Row { children }) => {
                match_tree(&block.children, children, tools)?
            }
            ("tool", Component::Form { target, .. } | Component::Table { target, .. })
                if block.target.as_ref() == Some(&format!("{}:{}", target.path, target.name)) =>
            {
                tools.push(node)
            }
            _ => return Err(CHANGED.into()),
        }
    }
    Ok(())
}

impl Promotion {
    pub(super) fn check(
        &self,
        root: &Path,
        inputs: &Workspace,
        intent: &Intent,
        tx: &Transaction,
        removing: bool,
        review: &mut Vec<String>,
    ) -> Result<Option<Vec<u8>>, String> {
        let scope = &self.scope;
        // Resolve the scope through the server's selected, sibling-only workspace.
        let source = inputs
            .get(scope)
            .filter(|_| inputs.len() == 1)
            .ok_or(PLAIN)?;
        // Undo reconstructs the original bytes from the appended section
        // below. The history path checks the complete inverse digest before
        // exposing a diff, including source, companion, page and both layouts.
        if !removing {
            canvas::verify(root, scope, &self.revision)?;
        }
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
            path,
            name,
            root: Component::Column { children },
            ..
        } = intent
        else {
            return Err(PLAIN.into());
        };
        let mut tools = Vec::new();
        match_tree(&design.blocks, children, &mut tools)?;
        let shown = |name: &String| visible.iter().any(|s| s.names.contains(name));
        let mut writer = None;
        let mut reader = None;
        let mut mapping = None;
        for node in tools {
            let target = match node {
                Component::Form { target, .. } | Component::Table { target, .. } => target,
                _ => return Err(CHANGED.into()),
            };
            let id = format!("{scope}:{}", target.name);
            if target.path != *scope
                || !shown(&target.name)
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
                        || description
                            .results
                            .get(&id)
                            .is_none_or(|shape| shape.columns != *columns)
                    {
                        return Err(PLAIN.into());
                    }
                    let linked = match rows.after.as_slice() {
                        [name] => name,
                        [] => {
                            let mut candidates = rows.passive_after.iter().filter(|n| shown(n));
                            let name = candidates.next().ok_or(PLAIN)?;
                            if candidates.next().is_some() {
                                return Err(PLAIN.into());
                            }
                            name
                        }
                        _ => return Err(PLAIN.into()),
                    };
                    if let Some(result) = design.results.get(&id) {
                        let dest = format!("{path}:{name}/{}", target.name);
                        let base = if removing {
                            let (before, _) = layout.rsplit_once("[appearance.").ok_or(STALE)?;
                            before
                        } else {
                            layout
                        };
                        if !base.ends_with('\n') {
                            return Err(
                                "End hug.layout.toml with a newline before adding a page view."
                                    .into(),
                            );
                        }
                        let next = adaptive::appearance::plan_result(base, &dest, columns, result)?;
                        if removing && next != layout {
                            return Err(STALE.into());
                        }
                        mapping = Some(if removing {
                            base.as_bytes().to_vec()
                        } else {
                            next.into_bytes()
                        });
                        review.push(format!("The new Flutter table uses an independent copy of the result views at {dest}. Every listed column remains public at every width. Website HTML keeps its table."));
                    }
                    reader = Some((linked, binding));
                }
                _ => return Err(PLAIN.into()),
            }
        }
        if writer.is_none() || writer != reader {
            return Err(PLAIN.into());
        }
        connected::review_placements(inputs, std::iter::once(intent), review, true)?;
        if removing && mapping.is_none() {
            canvas::verify(root, scope, &self.revision)?;
        }
        tx.verify_current()?;
        Ok(mapping)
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

    const NESTED: &str = r#"[visual."parts.py"]
version = 1
blocks = [
  {kind="heading", id="heading", text="Workshop"},
  {kind="row", id="pair", children=[
    {kind="column", id="left", children=[{kind="tool", id="entry", target="parts.py:save"}]},
    {kind="tool", id="list", target="parts.py:recent"},
  ]},
]
"#;

    fn nested(source: &str, layout: &str) -> (tempfile::TempDir, Project, Value) {
        let (folder, project, mut request) = fixture(source, layout);
        let children = &mut request["intent"]["root"]["children"];
        let mut form = children[1].clone();
        form["clear_on_success"] = json!([]);
        form["focus_on_success"] = Value::Null;
        *children = json!([children[0], {"kind":"row","children":[
            {"kind":"column","children":[form]},children[2]
        ]}]);
        (folder, project, request)
    }

    fn passive() -> String {
        SOURCE
            .replace("hug.refresh(recent, after=save)", "")
            .replace(
                "def save(title: str) -> str:\n    return title",
                "_items: list[Entry] = []\n\ndef save(entry: Entry):\n    _items.append(entry)",
            )
            .replace("raise RuntimeError('unexpected read')", "return _items")
    }

    #[test]
    fn page_results_preserve_reviewed_columns_history_and_unrelated_bytes() {
        let layout=format!("{NESTED}[visual.'parts.py'.results.'parts.py:recent'.narrow]\nkind='cards'\ntitle='title'\n# private unrelated comment\n").replace('\n',"\r\n");
        let (_folder, project, mut request) = nested(&passive(), &layout);
        let settings = project.root.join("hug.layout.toml");
        let page = project.root.join("app.py");
        request["mode"] = json!("review");
        let review = api(&project, request.clone()).unwrap();
        assert!(review["diff"]
            .as_str()
            .unwrap()
            .contains("app.py:home/recent"));
        assert!(!review["diff"]
            .as_str()
            .unwrap()
            .contains("private unrelated"));
        request["mode"] = json!("save");
        request["digest"] = review["digest"].clone();
        request["acknowledged"] = json!(true);
        let response = api(&project, request).unwrap();
        let saved = fs::read_to_string(&settings).unwrap();
        assert!(saved.starts_with(&layout));
        let target = response["target"].as_u64().unwrap() as usize;
        for expected in [&layout, &saved] {
            let review = project.history(target, None).unwrap();
            assert!(!review["diff"]
                .as_str()
                .unwrap()
                .contains("private unrelated"));
            project
                .history(target, Some(review["digest"].as_str().unwrap().into()))
                .unwrap();
            assert_eq!(&fs::read_to_string(&settings).unwrap(), expected);
            assert_eq!(page.exists(), expected == &saved);
        }
        fs::write(&settings, format!("{saved}# new\n")).unwrap();
        assert!(project.history(target, None).is_err());
        assert!(page.exists());
        assert!(!project.root.join("parts.imported").exists());
    }

    #[test]
    fn nested_pair_opens_only_after_review_and_discloses_the_change_to_a_call() {
        for (source, snapshot) in [(passive(), true), (SOURCE.into(), false)] {
            let (_folder, project, mut request) = nested(&source, NESTED);
            let app = project.root.join("app.py");
            let preview = api(&project, request.clone()).unwrap();
            let row = &preview["page"]["root"]["children"][1];
            assert_eq!(row["kind"], "row");
            assert_eq!(row["children"][0]["children"][0]["target"], "save");
            assert_eq!(row["children"][1]["target"], "recent");
            request["mode"] = json!("review");
            let review = api(&project, request.clone()).unwrap();
            let notes = review["review"].to_string();
            assert_eq!(notes.contains("passive snapshot"), snapshot);
            assert_eq!(notes.contains("beginning of the returned list"), snapshot);
            assert!(notes.contains("Opening / automatically calls parts.py:recent"));
            assert!(notes.contains("Read again after save_form succeeds."));
            assert!(!app.exists());
            request["mode"] = json!("save");
            request["digest"] = review["digest"].clone();
            assert!(api(&project, request.clone()).is_err());
            request["acknowledged"] = json!(true);
            let layout = project.root.join("hug.layout.toml");
            fs::write(&layout, NESTED.replace("pair", "changed")).unwrap();
            assert!(api(&project, request.clone()).is_err());
            assert!(!app.exists());
            fs::write(&layout, NESTED).unwrap();
            api(&project, request).unwrap();
            let reopened = Project::file(&app).unwrap().open_target(0).unwrap();
            let table = &reopened["page"]["root"]["children"][1]["children"][1];
            assert_eq!(
                table["properties"]["refresh_on"]["value"],
                "save_form.success"
            );
            assert_eq!(
                fs::read_to_string(project.root.join("parts.py")).unwrap(),
                source
            );
            assert!(!project.root.join("parts.imported").exists());
        }
    }

    #[test]
    fn passive_requires_one_visible_match_and_preserves_exact_tree_and_columns() {
        let source = passive();
        for bad in [
            source.replace("return _items", "return list(_items)"),
            source.replace("= []", "= list()"),
            source.replace("def other(title: str)", "def other(entry: Entry)"),
            source.replace("def save(entry: Entry)", "def save(entry: str)"),
        ] {
            let (_folder, project, request) = nested(&bad, NESTED);
            assert!(api(&project, request).is_err(), "{bad}");
        }
        let two = source.replace("def other(title: str)", "def other(entry: Entry)");
        let curated = NESTED.replace(
            "blocks =",
            "members=['parts.py:save','parts.py:recent']\nblocks =",
        );
        let (_folder, project, request) = nested(&two, &curated);
        api(&project, request.clone()).unwrap();
        for (key, value) in [
            ("/intent/root/children/1/kind", json!("column")),
            ("/intent/root/children/1/children/0/kind", json!("row")),
            (
                "/intent/root/children/1/children/1/columns",
                json!(["count", "title"]),
            ),
            ("/intent/root/children/1/children/1/refresh_on", Value::Null),
        ] {
            let mut bad = request.clone();
            *bad.pointer_mut(key).unwrap() = value;
            assert!(api(&project, bad).is_err(), "{key}");
        }
        for bad in [
            curated.replace("parts.py:save','", "parts.py:other','"),
            curated.replace("id=\"pair\"", "id=\"pair\", padding=5"),
            format!(
                "{curated}[visual.'parts.py'.results.'parts.py:recent'.wide]\nkind='summary'\n"
            ),
        ] {
            let (_folder, project, request) = nested(&source, &bad);
            assert!(api(&project, request).is_err(), "{bad}");
        }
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
            format!(
                "{LAYOUT}[visual.'parts.py'.results.'parts.py:recent'.shared]\nkind='summary'\n"
            ),
        ] {
            let (_folder, project, request) = fixture(SOURCE, &layout);
            assert!(api(&project, request).is_err(), "{layout}");
        }
    }
}
