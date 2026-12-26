use hug_source::{example_catalog, symbols_from_text, Symbol};
use std::path::Path;

fn target(code: &str) -> Symbol {
    symbols_from_text(Path::new("file.py"), code)
        .unwrap()
        .remove(0)
}
const SAMPLE: &str = r#"{"version":1,"cases":[{"id":"parcel","name":"Parcel","inputs":{"weight":10},"expectation":{"kind":"returns","value":0}}]}"#;

#[test]
fn companions_match_the_current_signature_without_shadowing_python() {
    let function = target("def quote(weight:float): pass");
    let valid = example_catalog(&function, Some(SAMPLE));
    assert!(valid.issues.is_empty(), "{:?}", valid.issues);
    assert_eq!(valid.cases[0].id, "parcel");
    for invalid in [
        SAMPLE.replace("weight", "old"),
        SAMPLE.replace("10", r#"10,"weight":11"#),
        SAMPLE.replace("10", "true"),
        SAMPLE.replace("version", "schema"),
        SAMPLE.replace("returns", "unknown"),
        SAMPLE.replace("Parcel", "/home/name/secret"),
        SAMPLE.replace("Parcel", "Bearer example"),
    ] {
        let c = example_catalog(&function, Some(&invalid));
        assert!(c.cases.is_empty() && !c.issues.is_empty(), "{invalid}");
    }
    let decorated =
        target("import hug\n@hug.example(weight=10).returns(12.5)\ndef quote(weight:float): pass");
    let c = example_catalog(&decorated, Some(SAMPLE));
    assert_eq!(c.cases.len(), 1);
    assert!(!c.issues.is_empty());
    assert_eq!(c.cases[0].example.source, "decorator");
}
#[test]
fn reject_hidden_fields_and_sensitive_literals() {
    for code in [
        "def quote(weight:float,_actor=None): pass",
        "def quote(weight:float, password:str=''): pass",
        "import hug\n@hug.ui('/')\ndef quote(weight:float): pass",
    ] {
        let c = example_catalog(&target(code), Some(SAMPLE));
        assert!(c.cases.is_empty() && !c.issues.is_empty());
    }
    for value in ["Bearer SENSITIVE", "/home/SENSITIVE", "token=SENSITIVE"] {
        let function = target(&format!(
            "import hug\n@hug.example(weight=10).returns('{value}')\ndef quote(weight:float): pass"
        ));
        assert!(function.examples.is_empty());
        assert!(!serde_json::to_string(&function)
            .unwrap()
            .contains("SENSITIVE"));
    }
}
