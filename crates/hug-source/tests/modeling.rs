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
            json!({"groups":[], "records":[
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
            json!({"groups":[], "records":[]})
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

const LINKED: &str = r#"import hug
from hug import sync
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

@dataclass
class Activity:
    title: str
    archived: bool = False

@dataclass
class Person:
    name: str

db = hug.store.sqlite("sensitive-location.sqlite")
_activities = db.collection("sensitive-table", Activity)
people = db.collection("people", Person)
ActivityID = Annotated[int, hug.Reference(_activities, label="title", archived="archived")]
PersonID = Annotated[int, hug.Reference(people, label="name")]

@dataclass
class Event:
    activity: ActivityID
    person: PersonID
    occurred: datetime
    note: str = ""

events = db.collection("events", Event)
"#;

const KEY: &str =
    "model = sync.model(_activities, people, events, unique={Event: [('activity','person')]})\n";

#[test]
fn only_explicit_reference_keys_on_their_own_group() {
    let data=model(&format!("{LINKED}ordinary = sync.model(_activities, people, events)\n{KEY}another = hug.sync.model(events, people, _activities, unique={{Event: (('person',), ('person','activity'))}})\n"));
    assert_eq!(
        data["groups"],
        json!([
            {"models":["Activity","Person","Event"],"unique":[]},
            {"models":["Activity","Person","Event"],"unique":[{"model":"Event","fields":["activity","person"]}]},
            {"models":["Event","Person","Activity"],"unique":[{"model":"Event","fields":["person"]},{"model":"Event","fields":["person","activity"]}]}
        ])
    );
    for marker in [
        "sensitive-",
        "_activities",
        "ordinary",
        "ActivityID",
        "another",
    ] {
        assert!(!data.to_string().contains(marker));
    }
}

#[test]
fn never_infer_a_partial_group() {
    let source = format!("{LINKED}{KEY}");
    for invalid in [
        source.replace("from hug import sync", "from elsewhere import sync"),
        source.replace("people, events, unique", "events, unique"),
        source.replace(
            "activities, people, events",
            "activities, people, people, events",
        ),
        source.replace(
            "people = db.",
            "other = hug.store.sqlite('b')\npeople = other.",
        ),
        source.replace(
            "model = sync.model(_activities",
            "other = db.collection('other', Activity)\nmodel = sync.model(other",
        ),
        source.replace(
            "model = sync.model(_activities",
            "model = sync.model(*items",
        ),
        source.replace(
            "\"people\", Person",
            "\"people\", Person, check_update=rule",
        ),
        source.replace("note: str", "_note: str"),
        source.replace("note: str", "note: Unknown"),
        source.replace("note: str", "note: list[Activity]"),
        source.replace("'activity','person'", "'activity','note'"),
        source.replace("'activity','person'", "'activity','activity'"),
        source.replace("'activity','person'", "'activity',lookup()"),
        source.replace("('activity','person')", "['activity','person']"),
        source.replace("unique=", "other="),
        source.replace("Event: [", "Person: ["),
        format!("{source}sync = other\n"),
        format!("{source}sync.model = other\n"),
        format!("{source}events = other\n"),
        format!("{source}model = other\n"),
        format!("{KEY}{LINKED}"),
    ] {
        assert_eq!(model(&invalid)["groups"], json!([]), "{invalid}");
    }
}

const REPLICA: &str = r#"
from file import Activity, Event, Person, model
from hug import sync
raise RuntimeError("never import")
cache = sync.replica("secret.db","private-table",model,subject="secret",household="private")
projects = cache.collection(Activity)
members = cache.collection(Person)
history = cache.collection(Event)
def capture(data):
    history.add(data)
def correct(data):
    history.update(data)
def _internal(data):
    history.update(data)
def entries():
    rows = history.snapshots()
    projects.get_many(row.activity for row in rows)
    members.get_many(row.person for row in rows)
"#;

fn replica(text: &str, module: &str, sibling: &str) -> Option<Value> {
    hug_source::modeling::replica_from_workspace(
        Path::new("demo/replica_app.py"),
        text,
        &std::collections::BTreeMap::from([(format!("demo/{module}.py"), sibling.into())]),
    )
    .unwrap()
    .map(|r| json!(r))
}

#[test]
fn linked_typed_collections_use_exact_sibling_bindings_and_public_calls() {
    let sibling = format!("{LINKED}{KEY}\n@dataclass\nclass Unrelated:\n    secret: str\n");
    let r = replica(REPLICA, "file", &sibling).unwrap();
    assert_eq!(r["module"], "file.py");
    assert_eq!(r["modeling"], model(&format!("{LINKED}{KEY}")));
    let read = json!([{"method":"get_many","function":"entries","effect":"read"}]);
    assert_eq!(
        r["collections"],
        json!([
            {"model":"Activity","provider":"linked_replica","operations":read},
            {"model":"Person","provider":"linked_replica","operations":read},
            {"model":"Event","provider":"linked_replica","operations":[
                {"method":"add","function":"capture","effect":"write"},
                {"method":"update","function":"correct","effect":"write"},
                {"method":"snapshots","function":"entries","effect":"read"}]}
        ])
    );
    for token in [
        "secret",
        "sensitive",
        "private",
        "cache",
        "internal",
        "projects",
        "history",
        "subject",
        "household",
        "demo/",
    ] {
        assert!(!r.to_string().contains(token));
    }
    let client = REPLICA
        .replace("file import", "workshop import")
        .replace("model", "catalog");
    let renamed = replica(
        &client,
        "workshop",
        &sibling.replace("model =", "catalog ="),
    )
    .unwrap();
    assert_eq!(renamed["module"], "workshop.py");
    assert_eq!(renamed["collections"], r["collections"]);
}

#[test]
fn uncertain_replica_or_model_bindings_omit_the_whole_projection() {
    let sibling = format!("{LINKED}{KEY}");
    for invalid in [
        REPLICA.replace("file import", ".file import"),
        REPLICA.replace("Person, model", "Person as Person, model"),
        REPLICA.replace("Event, Person", "Person"),
        REPLICA.replace("from hug import sync", "import sync"),
        REPLICA.replace("model,subject", "Event,subject"),
        REPLICA.replace("household=", "unknown="),
        REPLICA.replace("cache.collection(Person)", "cache.collection(Event)"),
        REPLICA.replace("members = cache", "members = other"),
        format!("{REPLICA}\nmodel = None"),
        format!("{REPLICA}\nfrom elsewhere import *"),
        format!("{REPLICA}\nhistory.add = unknown"),
        format!("{REPLICA}\ndef shadow(projects): pass"),
        format!("{REPLICA}\nsync.replica = fake"),
    ] {
        assert!(replica(&invalid, "file", &sibling).is_none(), "{invalid}");
    }
    for invalid in [
        sibling.replace("model =", "other ="),
        format!("{sibling}\nother = sync.model(people)"),
        format!("{sibling}\nother = sync.model(dynamic)"),
        format!("{sibling}\nmodel = None"),
        format!("{sibling}\n__all__ = ['Activity', 'Event', 'Person']"),
        format!("{sibling}\nPerson = Other"),
        format!("{sibling}\ninvalid syntax !!!"),
    ] {
        assert!(replica(REPLICA, "file", &invalid).is_none(), "{invalid}");
    }
    let mut files = std::collections::BTreeMap::from([("file.py".into(), sibling)]);
    for path in ["../replica_app.py", "other/replica_app.py", "file.py"] {
        assert!(
            hug_source::modeling::replica_from_workspace(Path::new(path), REPLICA, &files)
                .unwrap()
                .is_none()
        );
    }
    for collision in ["hug.py", "__init__.py", "file/__init__.py"] {
        files.insert(collision.into(), String::new());
        assert!(
            hug_source::modeling::replica_from_workspace(Path::new("app.py"), REPLICA, &files)
                .unwrap()
                .is_none()
        );
        files.remove(collision);
    }
}

#[test]
fn unique_text_is_declaration_evidence_only() {
    let source = r#"import hug
from typing import Annotated
from dataclasses import dataclass
raise RuntimeError("never import")
ActivityName = Annotated[str,
    hug.Unique(case_sensitive=False)]
@dataclass
class Activity:
    name: ActivityName
    nickname: Annotated[str, hug.Unique()] | None
    other: Annotated[str, hug.Unique(case_sensitive=True)]
    note: Annotated[str, hug.Unique(case_sensitive=secret())]
    number: Annotated[int, hug.Unique()]
    _private: ActivityName
"#;
    for text in [source.to_owned(), source.replace('\n', "\r\n")] {
        let description = model(&text);
        let fields = &description["records"][0]["fields"];
        assert_eq!(fields[0]["kind"], "str");
        assert_eq!(
            fields[0]["unique"],
            json!({"line":6,"alias":"ActivityName","case_sensitive":false})
        );
        assert_eq!(
            fields[1]["unique"],
            json!({"line":10,"case_sensitive":true})
        );
        assert_eq!(fields[1]["optional"], true);
        assert_eq!(
            fields[2]["unique"],
            json!({"line":11,"case_sensitive":true})
        );
        assert_eq!(fields[3]["kind"], "opaque");
        assert_eq!(fields[4]["kind"], "opaque");
        assert_eq!(fields.as_array().unwrap().len(), 5);
        assert!(!description.to_string().contains("secret"));
    }
    for extra in ["hug = fake", "Annotated = fake", "str = fake"] {
        let text = format!("{source}\n{extra}\n");
        assert!(!model(&text).to_string().contains("case_sensitive"));
    }
    assert!(
        model(&format!("{source}\nActivityName = str"))["records"][0]["fields"][0]
            .get("unique")
            .is_none()
    );
}
