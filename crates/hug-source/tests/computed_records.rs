use hug_source::{adaptive, symbols_from_text};
use std::path::Path;

const SOURCE: &str = r#"
from dataclasses import dataclass, field
from datetime import datetime

@dataclass(slots=True)
class Batch:
    pieces: int
    unit: int
    total: int = field(init=False)
    ready: bool = field(init=False)
    description: str = field(init=False)
    created: datetime = field(init=False)

    def __post_init__(self) -> None:
        self.total = self.pieces * self.unit
        self.ready = self.total > 0
        self.description = f"Total {self.total}"
        self.created = datetime.now()

    @property
    def expensive(self) -> str:
        return probe("PRIVATE")

def record(batch: Batch):
    pass

def recent() -> list[Batch]:
    return []
"#;

#[test]
fn signed_inputs_and_output_only_fields_stay_distinct() {
    let symbols = symbols_from_text(Path::new("file.py"), SOURCE).unwrap();
    let names: Vec<_> = symbols[0].fields.iter().map(|f| f.name.as_str()).collect();
    assert_eq!(names, ["batch.pieces", "batch.unit"]);
    assert!(adaptive::project(&symbols).entries[0].eligible);
    let rows = symbols[1].display_rows().unwrap();
    assert_eq!(
        rows.output_only,
        ["total", "ready", "description", "created"]
    );
    let columns: Vec<_> = rows
        .columns
        .iter()
        .map(|field| (&*field.name, &*field.kind))
        .collect();
    assert_eq!(
        columns,
        [
            ("pieces", "int"),
            ("unit", "int"),
            ("total", "int"),
            ("ready", "bool"),
            ("description", "str"),
            ("created", "datetime")
        ]
    );
    assert!(!serde_json::to_string(rows).unwrap().contains("PRIVATE"));
}

#[test]
fn unsupported_code_or_ambiguous_assignments_do_not_leak_partial_evidence() {
    for (old, new) in [
        ("expensive(self)", "pieces(self)"),
        ("expensive(self)", "created(self)"),
        ("expensive(self)", "__getattribute__(self)"),
        ("@property", "@custom"),
        ("@property", "@property\n    @custom"),
        ("total: int", "total: bytes"),
        ("self.pieces * self.unit", "self._private"),
        ("self.pieces * self.unit", "self.expensive"),
        ("self.pieces * self.unit", "self.ready"),
        ("self.pieces * self.unit", "self.pieces * compute()"),
        ("self.pieces * self.unit", "self.pieces * rate"),
        ("self.total =", "self.pieces ="),
        ("self.total =", "self.ready ="),
        ("self.total =", "external.total ="),
        ("datetime.now()", "datetime.now(zone)"),
        ("{self.total}", "{self.total!r}"),
        ("def __post_init__(self)", "def __post_init__(self, value)"),
        ("slots=True", "frozen=True"),
    ] {
        let source = SOURCE.replace(old, new);
        let symbols = symbols_from_text(Path::new("file.py"), &source).unwrap();
        assert_eq!(symbols[0].fields[0].name, "batch", "{source}");
        assert!(symbols[1].display_rows().is_none(), "{source}");
    }
}
