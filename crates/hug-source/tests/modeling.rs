use hug_source::modeling::describe;
use serde_json::{json, Value};
use std::path::Path;

const JOURNAL: &str = r#"from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Annotated, Optional
import hug
raise RuntimeError("never import this module")

@dataclass(frozen=True, slots=True)
class Activity:
    title: str
    _subject: str
    archived: bool = False
    recorded: datetime = field(default_factory=datetime.now, init=False)

db = hug.store.sqlite("private-journal.sqlite")
_activities = db.collection("private-table", Activity)
ActivityID = Annotated[int, hug.Reference(_activities, label="title", archived="archived", owner="_subject")]

@dataclass
class Appointment:
    activity: ActivityID
    follow_up: Annotated[int, hug.Reference(_activities, label="title")] | None
    start: time
    planned: Optional[date]
    duration: float = 42.125
    token: str = "hidden"
    note: Unknown["classified"] = get_private_note()
"#;

fn model(source: &str) -> Value {
    serde_json::to_value(describe(Path::new("missing/journal.py"), source).unwrap()).unwrap()
}

#[test]
fn public_facts_only() {
    for text in [JOURNAL.to_owned(), JOURNAL.replace('\n', "\r\n")] {
        assert_eq!(
            model(&text),
            json!({"records":[
                {"name":"Activity","line":8,"fields":[
                    {"name":"title","kind":"str","optional":false},
                    {"name":"archived","kind":"bool","optional":false},
                    {"name":"recorded","kind":"datetime","optional":false}
                ]},
                {"name":"Appointment","line":19,"fields":[
                    {"name":"activity","kind":"int","optional":false,"relation":"reference","target":"Activity","label":"title","archived":"archived"},
                    {"name":"follow_up","kind":"int","optional":true,"relation":"reference","target":"Activity","label":"title"},
                    {"name":"start","kind":"time","optional":false},
                    {"name":"planned","kind":"date","optional":true},
                    {"name":"duration","kind":"float","optional":false},
                    {"name":"note","kind":"opaque","optional":false}
                ]}
            ]})
        );
    }
}

#[test]
fn earlier_embedded_types_only() {
    let text = "from dataclasses import dataclass
import datetime
import typing
@dataclass
class Entry:
    when: datetime.date
@dataclass
class Bundle:
    primary: Entry
    backup: typing.Optional[Entry]
    rest: list[Entry]
    unknown: list[Missing]
    later: Following
@dataclass
class Following:
    amount: int
";
    let data = model(text);
    assert_eq!(data["records"][0]["fields"][0]["kind"], "date");
    assert_eq!(
        data["records"][1]["fields"],
        json!([
            {"name":"primary","kind":"record","optional":false,"relation":"embedded","target":"Entry"},
            {"name":"backup","kind":"record","optional":true,"relation":"embedded","target":"Entry"},
            {"name":"rest","kind":"record","optional":false,"relation":"many","target":"Entry"},
            {"name":"unknown","kind":"opaque","optional":false},
            {"name":"later","kind":"opaque","optional":false}
        ])
    );
    assert_eq!(
        model(&format!("{text}list = tuple\n"))["records"][1]["fields"][2]["kind"],
        "opaque"
    );
}

#[test]
fn uncertain_references_stay_opaque() {
    for text in [
        format!("{JOURNAL}ActivityID = int\n"),
        format!("{JOURNAL}int = str\n"),
        format!("{JOURNAL}_activities = other\n"),
        format!("{JOURNAL}db = another\n"),
        format!("{JOURNAL}hug = other\n"),
        format!("{JOURNAL}Annotated = other\n"),
        JOURNAL.replace("title: str", "title: str | None"),
        JOURNAL.replace("archived: bool", "archived: int"),
        JOURNAL.replace("archived=\"archived\"", "archived=\"_subject\""),
        JOURNAL.replace("label=\"title\"", "label=name"),
        JOURNAL.replace("label=\"title\"", "label=\"private-note\""),
        JOURNAL.replace("from typing import", "from another import"),
        JOURNAL.replace("hug.store.sqlite", "hug.sync.sqlite"),
        JOURNAL.replace("db.collection", "unknown.collection"),
    ] {
        let data = model(&text);
        assert_eq!(
            data["records"][1]["fields"][0],
            json!({"name":"activity","kind":"opaque","optional":false})
        );
    }
}

#[test]
fn avoid_claims_about_shadowed_or_unexported_records() {
    for suffix in [
        "dataclass = replacement",
        "__all__ = []",
        "__all__ = unknown()",
        "from other import *",
        "exec(code)",
    ] {
        assert_eq!(
            model(&format!("{JOURNAL}{suffix}\n")),
            json!({"records":[]})
        );
    }
    for suffix in ["Activity = object", "__all__ = ['Appointment']"] {
        let data = model(&format!("{JOURNAL}{suffix}\n"));
        assert_eq!(data["records"].as_array().unwrap().len(), 1);
        assert_eq!(data["records"][0]["fields"][0]["kind"], "opaque");
    }
    let err = describe(Path::new("/private/path.py"), "unsafe-default = )").unwrap_err();
    assert!(!err.contains("private") && !err.contains("unsafe-default"));
}

#[test]
fn references_require_an_earlier_collection_and_bound_expansion() {
    let line = "_activities = db.collection(\"private-table\", Activity)\n";
    let misplaced = JOURNAL.replace(line, "").replace(
        "@dataclass\nclass Appointment",
        &format!("{line}@dataclass\nclass Appointment"),
    );
    assert_eq!(
        model(&misplaced)["records"][1]["fields"][0]["kind"],
        "opaque"
    );
    let huge = JOURNAL
        .replace("Activity", "Activity".repeat(512).as_str())
        .replace(&format!("{}ID", "Activity".repeat(512)), "ID");
    let mut source = huge;
    for i in 0..1200 {
        source.push_str(&format!("\n@dataclass\nclass Book{i}:\n    ref: ID\n"));
    }
    assert!(describe(Path::new("file.py"), &source)
        .unwrap_err()
        .contains("inspection limit"));
}
