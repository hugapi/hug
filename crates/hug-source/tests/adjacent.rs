use hug_source::{inspect_adjacent, read_examples, resolve};
use std::fs;

const SOURCE: &str = "import hug\n@hug.example(weight=10, international=True).returns(45.0)\ndef quote(weight, international=False): return weight\n";
const STUB: &str = "def quote(weight: float, international: bool = ...) -> float: ...";

#[test]
fn inspect_validates_examples_after_binding_and_leaves_discovery_alone() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path();
    fs::write(path.join("file.py"), SOURCE).unwrap();
    fs::write(path.join("file.pyi"), STUB).unwrap();
    let raw = || resolve(path, "file.py:quote").unwrap();
    let item = inspect_adjacent(raw());
    assert_eq!(item.fields[0].control, Some("number"));
    assert!(item.fields[0].reason.contains("adjacent"));
    assert_eq!(item.fields[1].default.as_deref(), Some("False"));
    assert_eq!(item.return_type.as_deref(), Some("float"));
    assert!(item.warnings.is_empty(), "{:?}", item.warnings);
    assert_eq!(read_examples(&item).unwrap().cases.len(), 1);
    assert!(raw().fields[0].control.is_none());
    fs::write(path.join("file.py"), SOURCE.replace("10", "'wrong'")).unwrap();
    let invalid = read_examples(&inspect_adjacent(raw())).unwrap();
    assert!(invalid.cases.is_empty());
    assert!(!invalid.issues.is_empty());
}

#[test]
fn ambiguous_shadowed_or_incompatible_hints_cannot_validate_an_example() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path();
    fs::write(path.join("file.py"), SOURCE).unwrap();
    for stub in [
        STUB.replace("weight", "mass"),
        STUB.replace("international", "*, international"),
        STUB.replace(" = ...", ""),
        STUB.replace("bool", "int"),
        format!("async {STUB}"),
        format!("{STUB}\n{STUB}"),
        format!("float = str\n{STUB}"),
        format!(
            "from .builtins import float as Mass\n{}",
            STUB.replace("float", "Mass")
        ),
        format!(
            "from foreign import float as Mass\n{}",
            STUB.replace("float", "Mass")
        ),
        format!(
            "from builtins import float as Mass\nMass = str\n{}",
            STUB.replace("float", "Mass")
        ),
        format!(
            "from builtins import float as Mass\nfloat = str\n{}",
            STUB.replace("float", "Mass")
        ),
        format!(
            "import other as t\n{}",
            STUB.replace("bool", "t.Optional[bool]")
        ),
        format!(
            "import typing as t\nt = other\n{}",
            STUB.replace("bool", "t.Optional[bool]")
        ),
        format!(
            "Mass = float\nMass = int\n{}",
            STUB.replace("float", "Mass")
        ),
        format!("Mass = get_type()\n{}", STUB.replace("float", "Mass")),
        STUB.replace("bool", "int | None"),
        STUB.replace("bool", "bool | str"),
        format!("@wrap\n{STUB}"),
    ] {
        fs::write(path.join("file.pyi"), &stub).unwrap();
        let item = inspect_adjacent(resolve(path, "file.py:quote").unwrap());
        assert!(item.fields[0].control.is_none(), "{stub}");
        assert!(item.examples.is_empty());
    }
}

#[test]
fn imported_aliases_and_nullable_flags_preserve_source_defaults() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path();
    let inspect = || inspect_adjacent(resolve(path, "file.py:quote").unwrap());
    for (declaration, default) in [
        ("Maybe[Flag]", "False"),
        ("None | Flag", "None"),
        ("Flag | None", "True"),
    ] {
        fs::write(
            path.join("file.py"),
            SOURCE.replace("=False", &format!("={default}")),
        )
        .unwrap();
        fs::write(path.join("file.pyi"), format!(
            "from builtins import float as Mass, bool as Flag\nfrom typing import Optional as Maybe\n{}",
            STUB.replace("float", "Mass").replace("bool", declaration)
        )).unwrap();
        let item = inspect();
        assert_eq!(item.fields[0].control, Some("number"));
        assert_eq!(item.fields[1].control, Some("nullable_checkbox"));
        assert_eq!(item.fields[1].default.as_deref(), Some(default));
        assert_eq!(item.return_type.as_deref(), Some("float"));
        assert!(item.warnings.is_empty(), "{:?}", item.warnings);
    }
}
