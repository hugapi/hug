use hug_source::{
    adaptive::visual::{describe, plan, Block, Design},
    symbols_from_text, Symbol,
};
use serde_json::json;
use std::path::Path;

const FILE: &str = "board.py";
const READER: &str = "board.py:tasks";
const HISTORY: &str = "board.py:history";

fn board() -> Vec<Symbol> {
    symbols_from_text(
        Path::new(FILE),
        r#"from dataclasses import dataclass
raise RuntimeError("layout discovery must not import this module")

@dataclass
class Task:
    title: str
    _note: str = ""

_tasks: list[Task] = []
def add(task: Task):
    _tasks.append(task)
def remove(task: Task):
    _tasks.remove(task)
def tasks() -> list[Task]:
    return _tasks
def history() -> list[Task]:
    return list(_tasks)
"#,
    )
    .unwrap()
}

fn snapshot() -> Block {
    serde_json::from_value(json!({
        "id":"preview", "kind":"snapshot", "view":"cards", "target":READER
    }))
    .unwrap()
}

#[test]
fn reopening_rechecks_the_reader_and_last_visible_writer() {
    let symbols = board();
    let design = Design {
        blocks: vec![snapshot()],
        ..Design::default()
    };
    let base = "[modules.'board.py']\nhidden = ['board.py:add']\n";
    let saved = plan(&symbols, base, FILE, &design).unwrap();
    let reopened = describe(&symbols, &saved, FILE).unwrap();
    assert_eq!(reopened.results[READER].columns, ["title"]);
    assert_eq!(reopened.design, design);
    assert_eq!(
        plan(&symbols, &saved, FILE, &reopened.design).unwrap(),
        saved
    );

    for (hidden, reason) in [
        ("board.py:remove", "visible linked writer"),
        (READER, "visible public reader"),
    ] {
        let changed = saved.replace("'board.py:add'", &format!("'board.py:add', '{hidden}'"));
        let error = describe(&symbols, &changed, FILE).unwrap_err();
        assert!(
            error.contains("placement preview") && error.contains(reason),
            "{error}"
        );
    }

    // The same public columns on a manual reader do not authorize automatic reads.
    let mut draft = reopened.design;
    draft.blocks[0].target = Some(HISTORY.into());
    let error = plan(&symbols, &saved, FILE, &draft).unwrap_err();
    assert!(error.contains("visible linked writer"), "{error}");
}

#[test]
fn snapshot_conflicts_identify_the_placement_and_preserve_saved_mappings() {
    let symbols = board();
    let mapping = "Disconnect prefill and shared result mappings";
    for (settings, reason) in [
        (
            json!({"results":{READER:{
                "shared":{"kind":"table"}, "targets":{"web":{"kind":"json"}}
            }}}),
            "every source view",
        ),
        (
            json!({
                "results":{READER:{"shared":{"kind":"list"}}},
                "result_sources":{HISTORY:READER}
            }),
            mapping,
        ),
        (
            json!({
                "results":{HISTORY:{"shared":{"kind":"list"}}},
                "result_sources":{READER:HISTORY}
            }),
            mapping,
        ),
        (
            json!({
                "results":{READER:{"shared":{"kind":"selection","title":"title","fields":["title"]}}},
                "prefills":{READER:{"target":"board.py:add","fields":{"task.title":"title"}}}
            }),
            mapping,
        ),
    ] {
        // Each mapping must be valid on its own before the author adds a snapshot.
        let original: Design = serde_json::from_value(settings).unwrap();
        let saved = plan(&symbols, "", FILE, &original).unwrap();
        let mut draft = describe(&symbols, &saved, FILE).unwrap().design;
        assert_eq!(draft, original);
        draft.blocks.push(snapshot());
        let error = plan(&symbols, &saved, FILE, &draft).unwrap_err();
        assert!(
            error.contains("placement preview") && error.contains(reason),
            "{error}"
        );
        draft.blocks.pop();
        assert_eq!(plan(&symbols, &saved, FILE, &draft).unwrap(), saved);
    }
}
