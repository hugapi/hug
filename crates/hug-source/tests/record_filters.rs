use hug_source::symbols_from_text;
use std::path::Path;

#[test]
fn only_declared_public_choice_filters_may_drive_an_automatic_reader() {
    for (parameters, valid) in [
        ("", true),
        ("*, station: Literal['A', 'B']='B'", true),
        ("station: Literal['A', 'B']='B'", false),
        ("*, station: Literal['A', 'B']='C'", false),
        ("*, station: Literal['A', 'B']=unknown()", false),
        ("*, password: Literal['A','B']='A'", false),
        ("*, _actor: Literal['A','B']='A'", false),
        ("*, cursor: Literal['A','B']='A'", false),
        ("*, station: str='A'", false),
        ("**extras", false),
    ] {
        let source = format!(
            r#"from dataclasses import dataclass
from typing import Literal
import hug
raise RuntimeError("imported")
@dataclass
class Job:
    title: str
def save(job: Job): pass
def recent({parameters}) -> list[Job]: return []
hug.refresh(recent, after=save)
"#
        );
        let items = symbols_from_text(Path::new("app.py"), &source).unwrap();
        let rows = items
            .iter()
            .find(|s| s.name == "recent")
            .unwrap()
            .display_rows()
            .unwrap();
        assert_eq!(rows.after == ["save"], valid, "{parameters}");
    }
}

#[test]
fn defaulted_private_parameters_are_visible_only_as_internal_facts() {
    let source = "def recent(*, _actor='private-canary'): pass\n";
    let items = symbols_from_text(Path::new("app.py"), source).unwrap();
    let item = &items[0];
    assert!(item.has_private_input);
    assert!(!item.requires_private_input);
    assert!(hug_source::adaptive::exclusion(item).is_some());
    let wire = serde_json::to_string(item).unwrap();
    for secret in ["_actor", "private-canary", "has_private_input"] {
        assert!(!wire.contains(secret));
    }
}

#[test]
fn passive_candidates_need_a_direct_list_and_a_matching_record() {
    let source = include_str!("fixtures/activities.py");
    for (old, new, expected) in [
        ("", "", true),
        (
            "return _activities",
            "'Summary'\n    return _activities",
            true,
        ),
        ("return _activities", "return list(_activities)", false),
        (
            "return _activities",
            "other()\n    return _activities",
            false,
        ),
        (
            "_activities: list[Activity] = []",
            "_activities = make()",
            false,
        ),
        ("def activities", "@wrapped\ndef activities", false),
        ("activity: Activity", "activity: str", false),
        (
            "activity: Activity",
            "activity: Activity, _actor=None",
            false,
        ),
        ("def activities", "_activities = []\ndef activities", false),
    ] {
        let text = source.replace(old, new);
        let items = symbols_from_text(Path::new("activities.py"), &text).unwrap();
        let item = items.iter().find(|s| s.name == "activities").unwrap();
        let rows = item.display_rows().unwrap();
        assert!(rows.after.is_empty());
        assert_eq!(rows.passive_after == ["create_activity"], expected, "{new}");
        assert!(!serde_json::to_string(rows)
            .unwrap()
            .contains("passive_after"));
    }
    let explicit =
        format!("import hug\n{source}\nhug.refresh(activities, after=create_activity)\n");
    let items = symbols_from_text(Path::new("activities.py"), &explicit).unwrap();
    let rows = items
        .iter()
        .find(|s| s.name == "activities")
        .unwrap()
        .display_rows()
        .unwrap();
    assert_eq!(rows.after, ["create_activity"]);
    assert!(rows.passive_after.is_empty());
}

const PAGED: &str = r#"from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
import hug
raise RuntimeError("imported")
@dataclass
class Task:
    title: str
    _internal: str = "private-canary"
    created: datetime = field(default_factory=datetime.now, init=False)
def record(task: Task): pass
def recent(cursor=None, limit=20, *, station: Literal['All','Bench']='All') -> hug.Page[Task]:
    return tasks.recent(cursor, limit)
hug.refresh(recent, after=record)
"#;

#[test]
fn explicitly_paged_reader_keeps_transport_out_of_adaptive_fields() {
    use hug_source::adaptive::{exclusion, visual};
    let file = Path::new("app.py");
    for (args, size) in [
        ("cursor=None, limit=20, *", 20),
        ("*, cursor=None, limit=1", 1),
        ("*, limit=100, cursor=None", 100),
    ] {
        let source = PAGED.replace("cursor=None, limit=20, *", args);
        let symbols = symbols_from_text(file, &source).unwrap();
        let reader = &symbols[1];
        let rows = reader.display_rows().unwrap();
        assert_eq!(rows.page_size, Some(size));
        assert_eq!(rows.after, ["record"]);
        assert_eq!(rows.output_only, ["created"]);
        assert!(rows.passive_after.is_empty());
        assert!(!serde_json::to_string(rows)
            .unwrap()
            .contains("private-canary"));
        assert_eq!(reader.fields.len(), 3);
        assert_eq!(
            reader
                .adaptive_fields()
                .map(|f| f.name.as_str())
                .collect::<Vec<_>>(),
            ["station"]
        );
        assert_eq!(exclusion(reader), None);
        assert!(!reader.example_eligible);
        let shape = visual::describe(&symbols, "", "app.py").unwrap();
        assert_eq!(shape.results["app.py:recent"].columns, ["title", "created"]);
        assert!(!hug_source::check_text(file, &source)
            .iter()
            .any(|d| d.code == "HUG-REFRESH-001"));
    }
}

#[test]
fn malformed_paging_is_diagnosed_without_a_read_edge() {
    for (old, new) in [
        ("limit=20", "limit=0"),
        ("limit=20", "limit=101"),
        ("limit=20", "limit=20.0"),
        ("limit=20", "limit=page_size()"),
        ("limit=20", "limit:int=20"),
        ("cursor=None", "cursor='1'"),
        ("cursor=None", "cursor: str | None=None"),
        ("cursor=None, ", ""),
        ("limit=20, ", ""),
        ("cursor=None", "cursor=None, /"),
        ("*, station", "station"),
        ("station: Literal", "_actor: Literal"),
        ("station: Literal", "password: Literal"),
        ("limit=20", "limit=20, extra=0"),
        ("def recent", "@wrapper\ndef recent"),
        ("after=record", "after=recent"),
        ("after=record", "after=missing"),
    ] {
        let source = PAGED.replace(old, new);
        let file = Path::new("app.py");
        let symbols = symbols_from_text(file, &source).unwrap();
        assert!(symbols[1].display_rows().is_none(), "{new}");
        assert!(
            hug_source::check_text(file, &source)
                .iter()
                .any(|d| d.code == "HUG-REFRESH-001"),
            "{new}"
        );
    }
}

#[test]
fn no_implicit_paged_reader_for_unlinked_or_ambiguous_returns() {
    for source in [
        PAGED.replace("hug.refresh(recent, after=record)", ""),
        PAGED.replace("hug.Page", "other.Page"),
        format!("{PAGED}\nhug = fake"),
        format!("{PAGED}\nTask = fake"),
    ] {
        let symbols = symbols_from_text(Path::new("app.py"), &source).unwrap();
        let reader = &symbols[1];
        assert!(reader.display_rows().is_none());
        assert_eq!(reader.adaptive_fields().count(), 3);
        assert!(hug_source::adaptive::exclusion(reader).is_some());
    }
}

#[test]
fn page_links_are_unique_and_internal_inputs_cannot_be_edited() {
    use hug_source::adaptive::visual::{plan, Design};
    use serde_json::json;
    let file = Path::new("app.py");
    let duplicate = format!("{PAGED}\nhug.refresh(recent, after=record)");
    assert!(symbols_from_text(file, &duplicate).unwrap()[1]
        .display_rows()
        .is_none());
    let symbols = symbols_from_text(file, PAGED).unwrap();
    let check = |value| {
        let design = serde_json::from_value::<Design>(value).unwrap();
        plan(&symbols, "", "app.py", &design)
    };
    assert!(check(json!({"members":["app.py:recent"]})).is_err());
    assert!(check(json!({"members":["app.py:record"]})).is_ok());
    assert!(check(json!({"members":["app.py:recent","app.py:record"]})).is_ok());
    for name in ["cursor", "limit"] {
        assert!(check(json!({"blocks":[{"id":"table","kind":"tool","target":"app.py:recent","inputs":{(name):{"narrow":{"label":"Change"}}}}]})).is_err());
        assert!(check(json!({"forms":{"app.py:recent":{"focus_on_success":name}}})).is_err());
    }
}

#[test]
fn documented_readers_preserve_table_refresh() {
    for (signature, size) in [
        ("() -> Annotated[list[Task], 'Recent tasks.']", None),
        (
            "(cursor=None, limit=20) -> Annotated[hug.Page[Annotated[Task, 'Entry']], 'Recent tasks.']",
            Some(20),
        ),
    ] {
        let source = PAGED.replace("from typing import Literal", "from typing import Annotated, Literal")
            .replace("(cursor=None, limit=20, *, station: Literal['All','Bench']='All') -> hug.Page[Task]",signature);
        let items = symbols_from_text(Path::new("app.py"), &source).unwrap();
        let reader = &items[1];
        assert_eq!(reader.return_description.as_deref(), Some("Recent tasks."));
        let rows = reader.display_rows().unwrap();
        assert_eq!(rows.page_size, size);
        assert_eq!(rows.after, ["record"]);
    }

    let source = format!(
        "from typing import Annotated\n{}",
        include_str!("fixtures/activities.py")
    )
    .replace(
        "activity: Activity",
        "activity: Annotated[Activity, 'New activity']",
    )
    .replace(
        "-> list[Activity]",
        "-> Annotated[list[Activity], 'Activities']",
    );
    let items = symbols_from_text(Path::new("activities.py"), &source).unwrap();
    assert_eq!(
        items[1].display_rows().unwrap().passive_after,
        ["create_activity"]
    );
}
