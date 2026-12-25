use hug_author::stubs::{generate, generate_with_choices, Field, Kind};
use serde_json::{json, Value};
use std::{collections::BTreeMap, path::Path};

fn field(name: &str, default: Option<Value>) -> Field {
    Field {
        name: name.into(),
        kind: Kind::Text,
        nullable: true,
        default,
    }
}

#[test]
fn quoted_choices_round_trip_as_source_facts_without_leaking_into_errors() {
    let label = "Café 📦 \"quoted\" \\ end";
    let choices = BTreeMap::from([
        ("tool".into(), vec![label.into(), "Brush".into()]),
        ("size".into(), vec!["Small".into()]),
    ]);
    let draft = generate_with_choices(
        "lend",
        &[
            field("tool", Some(json!(label))),
            field("size", Some(Value::Null)),
        ],
        Some(Kind::Text),
        &choices,
    )
    .unwrap();
    assert_eq!(
        draft.source.matches("from typing import Literal").count(),
        1
    );
    assert_eq!(
        &draft.source[draft.body.start..draft.body.end],
        "raise NotImplementedError"
    );
    let symbols = hug_source::symbols_from_text(Path::new("lend.py"), &draft.source).unwrap();
    let fields = &symbols[0].fields;
    assert_eq!(fields[0].choices, [label, "Brush"]);
    assert_eq!(fields[1].choices, ["Small"]);
    assert_eq!(fields[0].control, Some("nullable_select"));
    assert_eq!(fields[1].default.as_deref(), Some("None"));
    assert_eq!(symbols[0].return_type.as_deref(), Some("str"));
}

#[test]
fn rejects_unsafe_inconsistent_or_unmatched_options() {
    for (name, options, kind, default) in [
        ("tool", vec![], Kind::Text, None),
        (
            "tool",
            vec!["private-canary", "private-canary"],
            Kind::Text,
            None,
        ),
        ("tool", vec!["\n"], Kind::Text, None),
        ("tool", vec!["private-canary\u{202e}"], Kind::Text, None),
        ("tool", vec!["   "], Kind::Text, None),
        ("tool", vec!["private-canary"], Kind::Integer, None),
        (
            "tool",
            vec!["private-canary"],
            Kind::Text,
            Some(json!("unknown-canary")),
        ),
        ("missing", vec!["private-canary"], Kind::Text, None),
        ("access_key", vec!["private-canary"], Kind::Text, None),
        ("password", vec!["private-canary"], Kind::Text, None),
    ] {
        let mut input = field(if name == "missing" { "tool" } else { name }, default);
        input.kind = kind;
        let choices = BTreeMap::from([(
            name.into(),
            options.into_iter().map(str::to_owned).collect(),
        )]);
        let errors = generate_with_choices("lend", &[input], None, &choices).unwrap_err();
        assert!(!errors.contains("canary"), "{errors}");
    }
    assert!(generate_with_choices(
        "Literal",
        &[field("tool", None)],
        None,
        &BTreeMap::from([("tool".into(), vec!["safe".into()])])
    )
    .is_err());
}

#[test]
fn generic_keys_remain_usable_without_copying_hidden_defaults() {
    let draft = generate(
        "lookup",
        &[field("key", None), field("record_key", Some(Value::Null))],
    )
    .unwrap();
    assert!(!draft.source.contains("import"));
    for name in ["key", "KEY", "record_key", "api_key", "password"] {
        let err = generate("lookup", &[field(name, Some(json!("private-canary")))]).unwrap_err();
        assert!(!err.contains("private-canary"));
    }
    assert!(generate("lookup", &[field("hockey", Some(json!("public")))]).is_ok());
}
