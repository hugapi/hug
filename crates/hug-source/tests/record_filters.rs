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
