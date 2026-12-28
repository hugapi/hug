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
fn explain_a_stale_input_only_after_the_companion_passes_review() {
    let function = target("def quote(mass:float): pass");
    let cases = example_catalog(&function, Some(SAMPLE));
    assert!(cases.issues[0].contains("unknown inputs [weight]"));
    assert!(cases.issues[0].contains("required inputs missing [mass]"));
    for invalid in [
        SAMPLE.replace("weight", "_weight"),
        SAMPLE.replace("weight", "access_token"),
        SAMPLE.replace("Parcel", "Bearer private"),
        SAMPLE.replace("weight", "weight\\nprivate"),
    ] {
        let issues = example_catalog(&function, Some(&invalid)).issues;
        assert_eq!(issues.len(), 1);
        for hidden in ["weight", "private", "token", "Parcel", "10"] {
            assert!(!issues[0].contains(hidden));
        }
    }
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

#[test]
fn integer_overflow_cannot_become_a_float_in_a_companion() {
    let function = target("def quote(weight:float): pass");
    for token in [
        "-9223372036854775809",
        "9223372036854775808",
        "18446744073709551616",
    ] {
        for text in [
            SAMPLE.replace("10", token),
            SAMPLE.replace(":0", &format!(":{token}")),
        ] {
            let catalog = example_catalog(&function, Some(&text));
            assert!(catalog.cases.is_empty() && !catalog.issues.is_empty());
        }
    }
    for token in [
        "-9223372036854775808",
        "9223372036854775807",
        "3e+200",
        "-1.3E-21",
    ] {
        let text = SAMPLE.replace("10", token);
        assert!(example_catalog(&function, Some(&text)).issues.is_empty());
    }
    // Digits inside strings, even after escaped quotes or slashes, are text.
    let quoted = br#"["\"18446744073709551616","\\",-1]"#;
    assert!(hug_source::example_integers_fit(quoted));
    assert!(!hug_source::example_integers_fit(
        br#"["\"18446744073709551616","\\",-9223372036854775809]"#
    ));
}

#[test]
fn public_documentation_origins_and_escaped_markup_preserve_privacy_guards() {
    fn accepted(input: &str, output: &str) -> bool {
        let function = target(&format!(
            "import hug\n@hug.example(text={input:?}).returns({output:?})\ndef show(text:str): pass"
        ));
        !function.examples.is_empty()
    }
    for origin in [
        "https://example.com/",
        "http://example.org",
        "https://EXAMPLE.NET",
    ] {
        assert!(accepted(origin, origin));
    }
    for markup in ["[blue]hello", "*italic*", "(note)"] {
        assert!(accepted(markup, &format!(r"\{markup}")));
    }
    for private in [
        "https://example.com/private",
        "https://example.com?token=secret",
        "https://example.org#private",
        "https://example.com:8443/",
        "https://example.com.other/",
        "https://user@example.com/",
        "https://example.com@host/",
        "https://localhost/",
        "file://example.net/",
        "read https://example.com/",
        r"C:\Users\name",
        r"\\server\share",
        r"\[private]\path",
        r"\[blue]hello",
    ] {
        assert!(!accepted(private, "ok"), "{private}");
        assert!(!accepted("ok", private), "{private}");
    }
    assert!(!accepted("data", r"\data"));
    assert!(!accepted("[dir]/file", r"\[dir]/file"));
    assert!(!accepted("[x]token=secret", r"\[x]token=secret"));
}
