use hug_source::{symbols_from_text, Symbol};
use std::path::Path;

const APP: &str = r#"from dataclasses import dataclass
from enum import Enum

class Station(Enum):
    """Public choices."""
    BENCH = "bench"
    LATHE = "lathe"
    TURNING = LATHE
    SPINDLE = "lathe"

Place = Station

@dataclass
class Task:
    station: Place = Station.TURNING
    spare: Station | None = None

def record(task: Task): pass
def choose(*, station: Station = Place.SPINDLE): pass
def recent() -> list[Task]: pass

raise RuntimeError("never execute")
"#;

fn inspect(source: &str) -> Vec<Symbol> {
    symbols_from_text(Path::new("workshop.py"), source).unwrap()
}

#[test]
fn members_are_canonical_with_declared_defaults() {
    for module in [
        APP.to_owned(),
        APP.replace("class Station(Enum)", "class Station(str, Enum)"),
        APP.replace("from enum import Enum", "import enum as e")
            .replace("class Station(Enum)", "class Station(e.StrEnum)"),
        APP.replace("from enum import Enum", "from enum import StrEnum as Enum"),
    ] {
        let tools = inspect(&module);
        assert_eq!(tools.len(), 3);
        let record = &tools[0];
        assert_eq!(hug_source::adaptive::exclusion(record), None);
        assert_eq!(hug_source::adaptive::exclusion(&tools[1]), None);
        assert_eq!(record.fields.len(), 2);
        let first = &record.fields[0];
        assert_eq!(first.name, "task.station");
        assert_eq!(first.choices, ["bench", "lathe"]);
        assert_eq!(first.default_choice, Some(1));
        assert_eq!(first.default.as_deref(), Some("Station.TURNING"));
        assert_eq!(first.annotation.as_deref(), Some("Place"));
        assert_eq!(first.control, Some("select"));
        let second = &record.fields[1];
        assert_eq!(second.control, Some("nullable_select"));
        assert_eq!(second.default_choice, None);
        let direct = &tools[1].fields[0];
        assert_eq!(direct.default_choice, Some(1));
        assert!(!direct.table_filter());
        assert!(tools[1].signature.contains("Place.SPINDLE"));
        assert!(tools[2].output_fields.is_none());
    }
}

#[test]
fn unsupported_enums_or_defaults_stay_opaque() {
    for source in [
        APP.replace("from enum import", "from elsewhere import"),
        APP.replace("class Station", "@wrap\nclass Station"),
        APP.replace("BENCH = \"bench\"", "BENCH = factory()"),
        APP.replace("BENCH = \"bench\"", "BENCH = 1"),
        APP.replace("BENCH = \"bench\"", "BENCH = 'one\\ntwo'"),
        APP.replace("BENCH =", "_BENCH ="),
        APP.replace("BENCH =", "SECRET ="),
        APP.replace("BENCH =", "LATHE ="),
        APP.replace("TURNING = LATHE", "TURNING = unknown"),
        APP.replace("Station.TURNING", "'bench'"),
        APP.replace("Station.TURNING", "Station.UNKNOWN"),
        APP.replace("Station.TURNING", "other.LATHE"),
        APP.replace("Place = Station", "Place = unknown"),
        format!("{APP}\nStation = other"),
        format!("{APP}\n__all__ = ['record','Task','Place','choose','recent']"),
    ] {
        let tools = inspect(&source);
        assert_eq!(tools[0].fields.len(), 1, "{source}");
        assert_eq!(tools[0].fields[0].control, None, "{source}");
        assert!(tools[0].fields[0].choices.is_empty());
    }
}

#[test]
fn a_secret_consumer_does_not_publish_enum_choices_or_defaults() {
    let source = APP.split("@dataclass").next().unwrap().to_owned()
        + "def quote(token: Station = Station.TURNING): pass";
    let tools = inspect(&source);
    let serialized = serde_json::to_string(&tools).unwrap();
    assert!(!serialized.contains("bench"));
    assert!(!serialized.contains("TURNING"));
    assert_eq!(tools[0].fields[0].control, None);
    assert_eq!(tools[0].fields[0].default_choice, None);
}
