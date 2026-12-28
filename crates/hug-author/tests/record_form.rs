use hug_author::{plan, Workspace};
use serde_json::json;

const MODULE: &str = r#"from dataclasses import dataclass, field
from datetime import datetime
raise RuntimeError("authoring must never import")

@dataclass
class Activity:
    title: str
    author: str = "Guest"
    timestamp: datetime = field(default_factory=datetime.now, init=False)
    _internal: str = field(default="hidden", init=False)

_items: list[Activity] = []

def create_activity(activity: Activity):
    _items.append(activity)

def activities() -> list[Activity]:
    return _items
"#;

fn propose(module: &str) -> Result<hug_author::Proposal, Vec<String>> {
    let files = Workspace::from([("activities.py".into(), module.into())]);
    let intent = serde_json::from_value(json!({
        "kind":"create_page", "name":"home", "path":"app.py", "route":"/",
        "root":{"kind":"column","children":[
            {"kind":"form", "binding":"create", "clear_on_success":[],
                "target":{"path":"activities.py","name":"create_activity"}},
            {"kind":"table", "columns":["title","author"], "page_size":10,
                "target":{"path":"activities.py","name":"activities"},
                "refresh_on":"create"}
        ]}
    }))
    .unwrap();
    plan(&files, &intent)
}

#[test]
fn one_record_argument_becomes_a_form_with_public_leaves() {
    let proposal = propose(MODULE).unwrap();
    let output = &proposal.files["app.py"];
    assert_eq!(proposal.files.len(), 1);
    assert!(output.contains("hug.form(create_activity)"));
    assert!(output.contains("refresh_on=create.success"));
    let review = proposal.review.join(" ");
    assert!(review.contains("[activity.title, activity.author]"));
    assert!(!review.contains("hidden") && !review.contains("timestamp"));
    let form = &proposal.pages[0].root.children[0];
    let names: Vec<_> = form.form_fields().iter().map(|f| f.name.as_str()).collect();
    assert_eq!(names, ["activity.title", "activity.author"]);
}

#[test]
fn unsupported_record_bindings_still_require_python_review() {
    for (old, new) in [
        ("activity: Activity", "activity: Activity = None"),
        ("activity: Activity", "activity: Activity, _actor=None"),
        ("activity: Activity", "activity: other.Activity"),
        (
            "activity: Activity",
            "activity: Activity, extra: int = 'oops'",
        ),
        ("title: str", "title: object"),
        ("author: str = \"Guest\"", "author: str = 5"),
        ("author: str = \"Guest\"", "author: str = compute()"),
        ("def create_activity", "@decorator\ndef create_activity"),
    ] {
        assert!(propose(&MODULE.replace(old, new)).is_err(), "{new}");
    }
}

#[test]
fn nested_and_repeated_records_require_separate_review() {
    for nested in ["Owner", "list[Owner]"] {
        let module = MODULE
            .replace(
                "@dataclass\nclass Activity",
                "@dataclass\nclass Owner:\n    name: str\n\n@dataclass\nclass Activity",
            )
            .replace("title: str", &format!("title: {nested}"));
        assert!(propose(&module).is_err(), "{nested}");
    }
}
