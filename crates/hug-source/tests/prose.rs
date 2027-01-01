use hug_source::{inspect_adjacent, resolve, symbols_from_text, Symbol};
use std::{fs, path::Path};

fn inspect(source: &str) -> Symbol {
    symbols_from_text(Path::new("app.py"), source)
        .unwrap()
        .remove(0)
}

#[test]
fn public_prose_preserves_rules_and_names() {
    let source = r#"
from typing import Annotated, Literal
import hug
raise RuntimeError("no import")
Weight = Annotated[float, "Poids (kg) ⚖", hug.Range(gt=0)]
def quote(weight: Weight, tags: Annotated[list[str], "Labels"] | None = None,
          choice: Literal["standard", "express"] = "standard",
          _user: Annotated[str, "hidden"] = "private") -> Annotated[float, "Coût €"]:
    """Quote.

    Args:
        weight: fallback
        tags: optional
    Returns:
        fallback
    """
"#;
    let s = inspect(source);
    assert_eq!(s.return_type.as_deref(), Some("float"));
    assert_eq!(s.return_description.as_deref(), Some("Coût €"));
    assert_eq!(s.fields[0].description.as_deref(), Some("Poids (kg) ⚖"));
    assert!(s.fields[0].bounds.is_some());
    assert_eq!(s.fields[1].description.as_deref(), Some("Labels"));
    assert_eq!(s.fields[1].control, Some("nullable_repeatable_text"));
    assert!(s.fields[2].description.is_none());
    assert!(!serde_json::to_string(&s).unwrap().contains("hidden"));
}

#[test]
fn nested_inputs_and_outputs_share_only_public_descriptions() {
    let source = r#"
from dataclasses import dataclass
from typing import Annotated
Code = Annotated[str, "Postal code"]
@dataclass
class Address:
    code: Code
@dataclass
class Package:
    address: Address
def echo(package: Package) -> Annotated[list[Package], "Parcels"]: pass
"#;
    for result in ["Package", "list[Package]"] {
        let s = inspect(&source.replace("list[Package]", result));
        assert_eq!(s.return_description.as_deref(), Some("Parcels"));
        assert_eq!(s.fields[0].name, "package.address.code");
        assert_eq!(s.fields[0].description.as_deref(), Some("Postal code"));
        let outputs = s.output_fields.unwrap();
        let child = &outputs[0].fields.as_ref().unwrap()[0];
        assert_eq!(child.description.as_deref(), Some("Postal code"));
    }
}

#[test]
fn never_guess_metadata() {
    for annotation in [
        "Annotated[str, 'a', 'b']",
        "Annotated[int, '', 'Second']",
        "Annotated[int, '  ', 'Second']",
        "Annotated[Annotated[int, 'First'], '']",
        "Annotated[str, compute()]",
        "other.Annotated[str, 'a']",
        "'description'",
    ] {
        let s = inspect(&format!(
            "from typing import Annotated\ndef f(x: {annotation}) -> {annotation}: pass"
        ));
        assert!(s.fields[0].description.is_none());
        assert!(s.return_description.is_none());
    }
    let s = inspect(
        "from typing import Annotated\nAnnotated = other\ndef f(x: Annotated[str, 'a']): pass",
    );
    assert!(s.fields[0].description.is_none());
}

#[test]
fn stubs_fill_only_missing_types_after_source_docs() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path();
    fs::write(
        path.join("file.py"),
        "def quote(weight, units):\n    '''Quote.\n\n    Args:\n        weight: source\n    '''\n",
    )
    .unwrap();
    let stub = "from typing import Annotated\ndef quote(weight: Annotated[float, 'stub'], units: Annotated[int, 'count']) -> Annotated[float, 'price']: ...";
    fs::write(path.join("file.pyi"), stub).unwrap();
    let read = || inspect_adjacent(resolve(path, "file.py:quote").unwrap());
    let s = read();
    assert_eq!(s.fields[0].description.as_deref(), Some("source"));
    assert_eq!(s.fields[1].description.as_deref(), Some("count"));
    assert_eq!(s.return_description.as_deref(), Some("price"));
    fs::write(path.join("file.pyi"), stub.replace("units", "unknown")).unwrap();
    assert!(read().return_description.is_none());
}

#[test]
fn documented_records_use_the_same_expansion_budget() {
    let fields = (0..300)
        .map(|i| format!("    f{i}: int\n"))
        .collect::<String>();
    for ty in ["Record", "Annotated[Record, 'Details']", "Details"] {
        let source = format!("from dataclasses import dataclass\nfrom typing import Annotated\n@dataclass\nclass Record:\n{fields}Details = Annotated[Record, 'Details']\ndef save(a: {ty}, b: {ty}): pass");
        let result = inspect(&source);
        assert_eq!(result.fields.len(), 2, "{ty}");
        assert_eq!(result.fields[0].name, "a");
    }
}

#[test]
fn documented_choices_share_the_module_expansion_budget() {
    let value = "a".repeat(65536);
    for definition in [
        format!("Choices = Literal['{value}']"),
        format!("class Choices(Enum):\n    FIRST = '{value}'"),
    ] {
        for ty in [
            "Choices",
            "Annotated[Choices, 'Pick']",
            "Annotated[Choices, 'Pick'] | None",
            "Annotated[Choices | None, 'Pick']",
            "Documented",
        ] {
            let prefix = format!("from typing import Annotated, Literal\nfrom enum import Enum\n{definition}\nDocumented = Annotated[Choices, 'Pick']\n");
            let single = inspect(&format!("{prefix}def choose(x: {ty}): pass"));
            assert_eq!(single.fields[0].choices.len(), 1, "{ty}");
            let params = (0..65)
                .map(|i| format!("x{i}: {ty}"))
                .collect::<Vec<_>>()
                .join(", ");
            let over = inspect(&format!("{prefix}def choose({params}): pass"));
            assert!(
                over.fields.iter().all(|field| field.choices.is_empty()),
                "{ty}"
            );
        }
    }
}
