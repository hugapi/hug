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
