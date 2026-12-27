use hug_source::check_text;
use std::path::Path;

const SOURCE: &str = r#"from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
FamilyMember: Literal["private-canary", "example"]
@dataclass
class Activity:
    author: FamilyMember
    recorded: datetime.now()
@dataclass
class Event:
    activity: Activity
    author: FamilyMember
    tag: MissingTag | None
_events: list[Events] = []
def activities() -> ListActivity:
    raise AssertionError
"#;

#[test]
fn mistakes_point_to_their_declaration_and_disappear_after_correction() {
    let file = Path::new("journal.py");
    let found = check_text(file, SOURCE);
    let spans: Vec<_> = found.iter().map(|d| (d.code, d.span.line)).collect();
    assert_eq!(
        spans,
        [
            ("HUG-RECORD-001", 4),
            ("HUG-RECORD-003", 8),
            ("HUG-RECORD-004", 13),
            ("HUG-RECORD-002", 14),
            ("HUG-RECORD-002", 15)
        ]
    );
    assert_eq!(found[0].related.as_ref().unwrap().line, 7);
    assert!(found
        .iter()
        .all(|d| d.severity == "unresolved" && d.evidence == "source"));
    let json = serde_json::to_string(&found).unwrap();
    for private in [
        "FamilyMember",
        "private-canary",
        "MissingTag",
        "_events",
        "ListActivity",
        "author",
    ] {
        assert!(!json.contains(private));
    }

    let corrected = SOURCE
        .replace("FamilyMember:", "FamilyMember =")
        .replace(
            "datetime.now()",
            "datetime = field(default_factory=datetime.now, init=False)",
        )
        .replace("MissingTag", "str")
        .replace("Events", "Event")
        .replace("ListActivity", "list[Activity]");
    assert!(check_text(file, &corrected).is_empty());
}

#[test]
fn do_not_guess_about_opaque_types_or_dynamic_bindings() {
    let file = Path::new("journal.py");
    for extra in [
        "from other import *",
        "globals().update(types)",
        "dataclass = custom",
    ] {
        assert!(
            check_text(file, &format!("{SOURCE}\n{extra}\n")).is_empty(),
            "{extra}"
        );
    }
    let source = r#"from dataclasses import dataclass
from typing import Literal
from extra import Remote
Choice: Literal["private-canary"]
Choice = str
@dataclass
class Event:
    _private: UnknownPrivate
    password: UnknownSecret
    recorded: 'Unresolved'
    text: Choice
    other: Remote
    status: ValueError
    future: Deferred
class Deferred: pass
"#;
    assert!(check_text(file, source).is_empty());
}

#[test]
fn distinguish_datetime_class_from_module_or_clock() {
    for (import, hint, expected) in [
        ("import datetime", "datetime", true),
        ("import datetime", "datetime.datetime", false),
        ("from datetime import datetime", "datetime", false),
        ("from datetime import datetime", "datetime.now", true),
        ("", "datetime", true),
        ("class datetime: pass", "datetime", false),
    ] {
        let result = check_text(Path::new("x.py"),&format!("from dataclasses import dataclass\n{import}\n@dataclass\nclass Entry:\n    added: {hint}\n"));
        assert_eq!(result.len(), usize::from(expected), "{import} {hint}");
        if expected {
            assert_eq!(result[0].code, "HUG-RECORD-003");
        }
    }
}

#[test]
fn report_bad_factories_defaults_and_choices_without_disclosing_values() {
    let source = r#"from dataclasses import dataclass, field
from datetime import datetime, UTC
from typing import Literal
Choice = Literal["private-canary", 1]
@dataclass
class Activity:
    title: Choice
    subtitle: Choice
    minutes: int = "private-canary"
    added: datetime = field(default_factory=datetime.now(), init=False)
    _private: int = "private-canary"
    password: int = "private-canary"
"#;
    let file = Path::new("activities.py");
    let found = check_text(file, source);
    assert_eq!(
        found
            .iter()
            .map(|d| (d.code, d.span.line))
            .collect::<Vec<_>>(),
        [
            ("HUG-RECORD-007", 4),
            ("HUG-RECORD-006", 9),
            ("HUG-RECORD-005", 10)
        ]
    );
    assert!(!serde_json::to_string(&found)
        .unwrap()
        .contains("private-canary"));
    let corrected = source
        .replace(", 1]", ", \"other\"]")
        .replace("minutes: int", "minutes: str")
        .replace("datetime.now()", "lambda: datetime.now(UTC)");
    assert!(check_text(file, &corrected).is_empty());
}
