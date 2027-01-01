use hug_source::symbols_from_text;
use std::path::Path;

fn inspect(text: &str) -> hug_source::Symbol {
    symbols_from_text(Path::new("file.py"), text)
        .unwrap()
        .remove(0)
}

#[test]
fn one_alias_changes_inputs_results_and_eligible_examples() {
    let source = include_str!("../../../examples/invariants/file.py");
    let quote = inspect(source);
    assert_eq!(quote.examples.len(), 3, "{:?}", quote.warnings);
    assert_eq!(quote.fields[0].control, Some("number"));
    assert_eq!(quote.signature.matches("hug.Range(ge=0)").count(), 2);
    let tightened = inspect(&source.replace("ge=0", "gt=0"));
    assert_eq!(tightened.examples.len(), 2);
    assert!(tightened.warnings.iter().any(|w| w.contains("bounds")));
    assert_eq!(tightened.signature.matches("hug.Range(gt=0)").count(), 2);
}

#[test]
fn unsupported_shadowed_and_sensitive_metadata_are_never_disclosed() {
    for decl in [
        "float = object",
        "hug = other",
        "Annotated = other",
        "from extra import *",
        "exec(unknown)",
    ] {
        let text = format!("import hug\nfrom typing import Annotated\n{decl}\ndef calculate(weight: Annotated[float, hug.Range(ge=99887)]): ...");
        let symbol = inspect(&text);
        assert!(symbol.fields[0].bounds.is_none(), "{decl}");
        assert!(!symbol.signature.contains("99887"));
    }
    let symbol = inspect("import hug\nfrom typing import Annotated\ndef save(password: Annotated[str, hug.Length(min=99887)], count: Annotated[int, hug.Range(ge=secret(99887))]): ...");
    assert!(!serde_json::to_string(&symbol.fields)
        .unwrap()
        .contains("99887"));
}

#[test]
fn nullable_length_keeps_null_distinct_from_empty_text() {
    let symbol = inspect(
        r#"import hug
from typing import Annotated
@hug.example(note=None)
@hug.example(note="")
@hug.example(note="😺")
def write(note: Annotated[str, hug.Length(min=1, max=1)] | None): ...
"#,
    );
    assert_eq!(symbol.fields[0].control, Some("nullable_text"));
    assert_eq!(symbol.examples.len(), 2);
    assert_eq!(
        symbol
            .warnings
            .iter()
            .filter(|w| w.contains("bounds"))
            .count(),
        1
    );
}

#[test]
fn text_is_never_an_integer_default() {
    for (rule, default, reported) in [
        ("ge=0", "'hello'", true),
        ("le=0", "'-hello'", true),
        ("ge=0", "'99'", true),
        ("ge=0", "99", false),
        ("ge=0", "1180591620717411303424", false),
    ] {
        let source = format!(
            "from typing import Annotated\nimport hug\n@hug.get('/a')\n\
             def a(count: Annotated[int, hug.Range({rule})] = {default}) -> int:\n    return 1\n"
        );
        let found = hug_source::check_text(Path::new("file.py"), &source);
        assert_eq!(
            found.iter().any(|item| item.code == "HUG-BOUNDS-002"),
            reported,
            "{default}"
        );
    }
}
