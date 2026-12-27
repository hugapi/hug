use hug_source::{check_text, symbols_from_text};
use std::path::Path;

const SOURCE: &str = r#"import hug
from typing import Literal
from dataclasses import dataclass
from datetime import date

@hug.required_if("state", equals="Done",field="note", message="internal explanation")
@hug.not_before("start",field="end",message="internal explanation")
@dataclass
class Item:
    state: Literal["Done","Open"]
    start: date
    end: date | None = None
    note: str = ""

def save(item:Item): pass
def submit(items:list[Item]): pass

@hug.required_if("enabled",field="number",message="internal explanation")
def mark(enabled:bool,number:int|None=None): pass

raise RuntimeError("no imports")
"#;

#[test]
fn target_path_and_evidence_are_local() {
    let path = Path::new("example.py");
    let symbols = symbols_from_text(path, SOURCE).unwrap();
    assert!(check_text(path, SOURCE).is_empty());
    assert!(!serde_json::to_string(&symbols)
        .unwrap()
        .contains("internal explanation"));
    let save = &symbols[0].fields;
    let end = save[2].requirement.as_ref().unwrap();
    assert_eq!(end.field, "item.start");
    assert_eq!(end.op, "not_before");
    let note = save[3].requirement.as_ref().unwrap();
    assert_eq!(note.field, "item.state");
    assert_eq!(note.op, "equals");
    assert_eq!(note.equals.as_deref(), Some("Done"));
    let row = &symbols[1].fields[0].item_fields;
    assert_eq!(row[2].requirement.as_ref().unwrap().field, "start");
    let number = symbols[2].fields[1].requirement.as_ref().unwrap();
    assert_eq!(number.field, "enabled");
    assert_eq!(number.op, "true");
    assert!(symbols[2].warnings.is_empty());
}

#[test]
fn stale_unknown_and_opaque_rules_are_not_interpreted() {
    let path = Path::new("example.py");
    for source in [
        SOURCE.replace("equals=\"Done\"", "equals=\"Closed\""),
        SOURCE.replace("field=\"end\"", "field=\"unknown\""),
        SOURCE.replace("enabled:bool", "enabled:int"),
        SOURCE.replace("field=\"number\"", "field=unknown()"),
        SOURCE.replace("enabled:bool", "enabled:bool|None"),
    ] {
        let issues = check_text(path, &source);
        assert!(
            issues
                .iter()
                .any(|i| i.code == "HUG-RULE-001" && i.severity == "unresolved"),
            "{source}"
        );
        assert!(!serde_json::to_string(&issues)
            .unwrap()
            .contains("internal explanation"));
    }
}
