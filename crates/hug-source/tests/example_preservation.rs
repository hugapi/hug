//! Source ranges matter because a proposed companion is reviewed as a file diff.
use hug_source::{
    example_catalog,
    example_edits::{plan, rename_input, rename_inputs, Draft, Edit},
    symbols_from_text, ExampleExpectation, ExampleValue, Symbol,
};
use std::path::Path;

// The strings include UTF-8 and apparent JSON delimiters. Neither is a boundary.
const FIRST: &str = r#"{ "name" : null, "inputs":{"text":"Café \"}, {\" ]"},"id":"first","expectation":{"kind":"input"} }"#;
const MIDDLE: &str = concat!(
    r#"{"id":"mid","#,
    "\r\n    ",
    r#""inputs":{"text":"a ] } \" b"},"expectation":{"kind":"returns","value":"done"}}"#
);
const LAST: &str = r#"{ "id":"last","inputs": { "text":"\u2603" }, "expectation": {"kind":"input"}, "name":null }"#;
const OPEN: &str = " \t{\r\n \"cases\" : [\r\n\t";
const CLOSE: &str = "\r\n ], \"version\" : 1\r\n}\t\r\n";

fn target() -> Symbol {
    symbols_from_text(
        Path::new("absent.py"),
        "def echo(text: str): raise RuntimeError()",
    )
    .unwrap()
    .remove(0)
}

fn draft() -> Draft {
    Draft {
        name: Some("New".into()),
        inputs: [("text".into(), ExampleValue::Text("say \"hello\"".into()))].into(),
        expectation: ExampleExpectation::Unspecified,
    }
}

fn check(target: &Symbol, text: &str, ids: &[&str]) {
    assert!(!text.replace("\r\n", "").contains(['\n', '\r']));
    let catalog = example_catalog(target, Some(text));
    assert!(catalog.issues.is_empty(), "{:?}", catalog.issues);
    assert_eq!(
        catalog
            .cases
            .iter()
            .map(|c| c.id.as_str())
            .collect::<Vec<_>>(),
        ids
    );
}

#[test]
fn replace_and_repair_leave_every_byte_outside_the_selected_object() {
    let target = target();
    let before = format!("{OPEN}{FIRST} ,\r\n  ");
    let after = format!("\t,\r\n {LAST}{CLOSE}");
    let source = format!("{before}{MIDDLE}{after}");
    let replace = Edit::Replace {
        id: "mid".into(),
        draft: draft(),
    };
    let replaced = plan(&target, Some(&source), replace).unwrap().unwrap();
    let stale = format!(
        "{before}{}{after}",
        MIDDLE.replace("\"text\"", "\"message\"")
    );
    let repaired = rename_input(&target, &stale, "mid", "message", "text").unwrap();
    for candidate in [&replaced, &repaired] {
        check(&target, candidate, &["first", "mid", "last"]);
        assert!(candidate.starts_with(&before) && candidate.ends_with(&after));
    }
    let changed = &example_catalog(&target, Some(&replaced)).cases[1].example;
    assert_eq!(changed.inputs, draft().inputs);
    assert_eq!(changed.name, draft().name);
    assert_eq!(
        serde_json::from_str::<serde_json::Value>(&repaired).unwrap(),
        serde_json::from_str::<serde_json::Value>(&source).unwrap()
    );
}

#[test]
fn removal_keeps_the_other_entries_and_the_separator_between_them() {
    let target = target();
    let left = format!("{FIRST} ,\r\n  {MIDDLE}");
    let right = format!("{MIDDLE},\t{LAST}");
    let source = format!("{OPEN}{left},\t{LAST}{CLOSE}");
    for (id, remaining, ids) in [
        ("first", &right, ["mid", "last"]),
        ("last", &left, ["first", "mid"]),
    ] {
        let remove = Edit::Remove { id: id.into() };
        let result = plan(&target, Some(&source), remove).unwrap().unwrap();
        check(&target, &result, &ids);
        assert!(result.contains(remaining));
        assert!(
            result.starts_with(" \t{\r\n \"cases\" : [")
                && result.ends_with("], \"version\" : 1\r\n}\t\r\n")
        );
    }
}

#[test]
fn append_to_empty_or_populated_arrays_with_escaped_key_preserves_the_envelope() {
    let target = target();
    for (entries, ids) in [("", vec!["new"]), (FIRST, vec!["first", "new"])] {
        let open = OPEN.replace("cases", r#"ca\u0073es"#);
        let source = format!("{open}{entries}{CLOSE}");
        let create = Edit::Create {
            id: "new".into(),
            draft: draft(),
        };
        let result = plan(&target, Some(&source), create).unwrap().unwrap();
        check(&target, &result, &ids);
        assert!(result.starts_with(" \t{\r\n \"ca\\u0073es\" : ["));
        assert!(result.contains(entries));
        assert!(result.ends_with("], \"version\" : 1\r\n}\t\r\n"));
    }
}

#[test]
fn creating_an_entry_cannot_reclaim_space_by_rewriting_the_rest_of_the_file() {
    let target = target();
    let mut source = format!(r#"{{"version":1,"cases":[{FIRST}]}}"#);
    source.push_str(&" ".repeat(65536 - source.len()));
    check(&target, &source, &["first"]);
    let create = Edit::Create {
        id: "new".into(),
        draft: draft(),
    };
    assert!(plan(&target, Some(&source), create).is_err());
}

#[test]
fn repair_changes_one_escaped_input_key_without_touching_its_namesakes() {
    let target = target();
    // The case id, display name, string value and result are not input keys.
    let source = r#"{"version": 1, "cases": [{"id": "mass", "name": "mass", "inputs": {"ma\u0073s": "mass"}, "expectation": {"kind": "returns", "value": "mass"}}]}"#;
    let result = rename_input(&target, source, "mass", "mass", "text").unwrap();
    assert_eq!(result, source.replace(r#"ma\u0073s"#, "text"));
}

#[test]
fn repair_preserves_input_order_escaped_values_and_spacing_across_multiple_keys() {
    let target = symbols_from_text(
        Path::new("absent.py"),
        "def quote(weight: float, boxes: int, note: str): pass",
    )
    .unwrap()
    .remove(0);
    // Wire order differs from the mapping order. Values must keep their
    // authored spellings, including exponent, escaped text and a null label.
    let entry = r#"{"id": "parcel", "name": null, "in\u0070uts" : {"mass": 0.00e1, "note": "\"mass\": 0, \"count\": 2", "count" : 2}, "expectation": {"kind": "returns", "value": 3.00}}"#;
    let source = format!("{OPEN}{entry}{CLOSE}");
    let mapping = [
        ("count".into(), "boxes".into()),
        ("mass".into(), "weight".into()),
    ]
    .into();
    let result = rename_inputs(&target, &source, "parcel", &mapping).unwrap();
    let expected = source
        .replace(r#""mass""#, r#""weight""#)
        .replace(r#""count""#, r#""boxes""#);
    assert_eq!(result, expected);
    check(&target, &result, &["parcel"]);
}

#[test]
fn a_large_indent_cannot_be_expanded_across_the_new_case() {
    let before = format!(
        "{{\"version\":1,\"cases\":[\n{}{}]}}",
        " ".repeat(20000),
        FIRST.replacen('{', "{\n", 1)
    );
    check(&target(), &before.replace('\n', "\r\n"), &["first"]);
    let edit = Edit::Create {
        id: "new".into(),
        draft: draft(),
    };
    let error = plan(&target(), Some(&before), edit).unwrap_err();
    assert!(error.contains("64 KiB"));
}
