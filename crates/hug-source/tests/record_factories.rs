use hug_source::{
    adaptive::{exclusion, visual::describe},
    symbols_from_text, Symbol,
};
use std::path::Path;

const MODULE: &str = r#"from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Literal

class Station(Enum):
    BENCH = "Bench"
    LATHE = "Lathe"

@dataclass
class Details:
    station: Station = Station.BENCH

@dataclass
class Task:
    _private: int = field(init=False, default=71234)
    created: date = field(init=False, default_factory=date.today)
    state: Literal["New", "Ready"] = field(default="Ready", init=False)
    place: Station = field(init=False, default=Station.LATHE)
    done: bool = field(init=False, default=False)
    last: date | None = field(init=False, default=None)
    title: str
    tags: list[str] = field(default_factory=list)
    details: Details = field(default_factory=Details)

def submit(task: Task): pass
def recent() -> list[Task]: pass
raise RuntimeError("no class body execution")
"#;

fn tools(source: &str) -> Vec<Symbol> {
    symbols_from_text(Path::new("tasks.py"), source).unwrap()
}

#[test]
fn constructor_controls_exclude_generated_values() {
    let tools = tools(MODULE);
    let first = &tools[0];
    assert_eq!(exclusion(first), None);
    assert!(!serde_json::to_string(&tools).unwrap().contains("71234"));
    assert_eq!(
        first
            .fields
            .iter()
            .map(|f| f.name.as_str())
            .collect::<Vec<_>>(),
        ["task.title", "task.tags", "task.details.station"]
    );
    let tags = &first.fields[1];
    assert_eq!(tags.control, Some("repeatable_text"));
    assert_eq!(tags.default.as_deref(), Some("[]"));
    assert!(!tags.required);
    assert_eq!(first.fields[2].choices, ["Bench", "Lathe"]);
}

#[test]
fn generated_fields_are_public_display_columns_only() {
    let flat = MODULE.replace(
        "    details: Details = field(default_factory=Details)\n",
        "",
    );
    let tools = tools(&flat);
    let shape = describe(&tools, "", "tasks.py").unwrap();
    let result = &shape.results["tasks.py:recent"];
    assert_eq!(
        result.columns,
        ["created", "state", "place", "done", "last", "title", "tags"]
    );
    assert_eq!(result.fields[0].kind, "date");
    assert!(!serde_json::to_string(&shape).unwrap().contains("71234"));
}

#[test]
fn unknown_or_mismatched_factories_do_not_enable_a_partial_form() {
    for source in [
        MODULE.replace("default_factory=list", "default_factory=tuple"),
        MODULE.replace("default_factory=list", "default_factory=list()"),
        MODULE.replace("default_factory=Details", "default_factory=Station"),
        MODULE.replace("station: Station = Station.BENCH", "station: Station"),
        MODULE.replace("date.today", "date.fromtimestamp"),
        MODULE.replace("date.today", "today"),
        MODULE.replace("default=False", "default=0"),
        MODULE.replace("default=\"Ready\"", "default=\"other\""),
        MODULE.replace("from datetime import date", "from elsewhere import date"),
        format!("{MODULE}\nlist = other"),
        format!("{MODULE}\nfield = other"),
    ] {
        let tools = tools(&source);
        assert!(exclusion(&tools[0]).is_some(), "{source}");
        assert_eq!(tools[0].fields[0].name, "task", "{source}");
    }
}
