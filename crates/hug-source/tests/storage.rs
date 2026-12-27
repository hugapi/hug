use hug_source::check_text;
use std::path::Path;

fn codes(source: &str) -> Vec<&'static str> {
    let source = format!("from __future__ import annotations\nfrom dataclasses import dataclass\nfrom typing import Annotated\nimport hug\n{source}");
    check_text(Path::new("file.py"), &source)
        .into_iter()
        .filter(|d| d.code.starts_with("HUG-STORE-"))
        .map(|d| {
            assert_eq!(d.severity, "unresolved");
            assert!(d.related.is_some());
            assert!(!d.correction.contains("canary"));
            d.code
        })
        .collect()
}

#[test]
fn reports_only_bound_graphs() {
    let code = r#"
@dataclass
class Part:
    tags: list[str]
@dataclass
class Work:
    parts: list[Part] | None
    counts: list[int]
    nested: list[list[str]]
    _private: list[int]
    api_key: list[int]
db = hug.store.memory()
rows = db.collection("canary", Work)
"#;
    assert_eq!(
        codes(code),
        ["HUG-STORE-001", "HUG-STORE-003", "HUG-STORE-003"]
    );
    for dynamic in [
        code.replace("hug.store.memory()", "other.memory()"),
        code.replace("list[", "Sequence["),
        code.replace("@dataclass\nclass Work", "@custom\n@dataclass\nclass Work"),
        format!("{code}\nhug = other"),
        format!("{code}\nlist = custom"),
        format!("{code}\ndb = unknown"),
    ] {
        assert_eq!(codes(&dynamic), Vec::<&str>::new(), "{dynamic}");
    }
}

#[test]
fn caps_depth_and_refuses_nested_links() {
    let code = r#"
@dataclass
class A:
    value: int
@dataclass
class B:
    a: A
@dataclass
class C:
    b: B
@dataclass
class D:
    c: C
@dataclass
class E:
    d: D | None
rows = hug.store.sqlite("canary").collection(name="canary",record=E)
"#;
    assert!(codes(&code.replace("record=E", "record=D")).is_empty());
    assert_eq!(codes(code), ["HUG-STORE-002"]);
    assert_eq!(codes(&code.replace("d: D", "d: E")), ["HUG-STORE-002"]);
    let linked = code.replace(
        "value: int",
        "value: Annotated[int, hug.Reference(rows, label=\"title\")]",
    );
    assert_eq!(
        codes(&linked.replace("record=E", "record=B")),
        ["HUG-STORE-004"]
    );
    assert!(codes(&linked.replace("record=E", "record=A")).is_empty());
}

#[test]
fn reports_public_stored_values_without_reading_data_or_importing() {
    let folder = tempfile::tempdir().unwrap();
    let file = folder.path().join("work.py");
    let source = r#"
from dataclasses import dataclass, field, InitVar
from datetime import datetime
from typing import ClassVar
import hug
raise AssertionError("inspection executed Python")

@dataclass
class Part:
    tags: ClassVar[list[int]] = []
    raw: InitVar[str]
    title: str
    _secret: int
    api_key: str
    created: datetime = field(init=False, default_factory=datetime.now)

@dataclass
class Work:
    parts: list[Part] | None
db = hug.store.sqlite("canary")
rows = db.collection("sensitive", Work)
other = db.collection("other", Work)
"#;
    std::fs::write(&file, source).unwrap();
    let (_, storage) = hug_source::inspect_data(folder.path(), Path::new("work.py")).unwrap();
    let fields = storage
        .iter()
        .map(|f| {
            (
                f.record.as_str(),
                f.name.as_str(),
                f.kind.as_str(),
                f.nullable,
                f.init_false,
            )
        })
        .collect::<Vec<_>>();
    assert_eq!(
        fields,
        [
            ("Work", "parts", "list[Part]", true, false),
            ("Part", "title", "str", false, false),
            ("Part", "created", "datetime", false, true),
        ]
    );
    assert_eq!(std::fs::read_dir(folder.path()).unwrap().count(), 1);
}
