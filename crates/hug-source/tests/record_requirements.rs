use hug_source::{adaptive, symbols_from_text};
use std::path::Path;

const MODULE: &str = r#"
from dataclasses import dataclass
import hug

def _alarm(minutes, alarm):
    raise RuntimeError("never evaluate")

@hug.require(_alarm, field="alarm", message="private-rehearsal-marker")
@dataclass(frozen=True, slots=True)
class Task:
    minutes: int
    alarm: bool = False

def save(task: Task):
    raise RuntimeError("never call")

raise RuntimeError("never import")
"#;

fn eligible(source: &str) -> bool {
    let symbols = symbols_from_text(Path::new("jobs.py"), source).unwrap();
    assert!(!serde_json::to_string(&symbols)
        .unwrap()
        .contains("private-rehearsal-marker"));
    adaptive::project(&symbols).entries[0].eligible
}

#[test]
fn dataclass_predicates_stay_opaque_while_preserving_input_controls() {
    assert!(eligible(MODULE));
    for rejected in [
        MODULE.replace("import hug", "import unrelated as hug"),
        MODULE.replace("hug.require", "other.require"),
        MODULE.replace("_alarm, field", "_alarm(), field"),
        MODULE.replace("field=\"alarm\"", "field=\"missing\""),
        MODULE.replace("field=\"alarm\"", "field=\"_private\""),
        MODULE.replace("message=\"private-rehearsal-marker\"", "message=compute()"),
        MODULE.replace("@dataclass", "@unknown\n@dataclass"),
        format!("{MODULE}\nhug = other"),
        format!("{MODULE}\n_alarm = other"),
    ] {
        assert!(!eligible(&rejected), "{rejected}");
    }
}
