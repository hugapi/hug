use hug_source::{
    example_catalog,
    example_edits::{plan, rename_input, rename_inputs, repairable, Draft, Edit},
    symbols_from_text,
    ExampleExpectation::*,
    ExampleValue::*,
    Symbol,
};
use std::path::Path;

const CODE: &str = "import hug\n@hug.example(weight=10).named('Domestic').returns(12.5)\ndef quote(weight: float, international: bool = False): raise RuntimeError()";
const CASE: &str = r#"{"version":1,"cases":[{"id":"parcel","name":"Parcel","inputs":{"weight":2},"expectation":{"kind":"returns","value":2.5}}]}"#;
fn symbol(code: &str) -> Symbol {
    symbols_from_text(Path::new("absent.py"), code)
        .unwrap()
        .remove(0)
}
fn draft() -> Draft {
    Draft {
        name: Some("International".into()),
        inputs: [
            ("weight".into(), Int(10)),
            ("international".into(), Bool(true)),
        ]
        .into(),
        expectation: Returns(Int(45)),
    }
}
fn create() -> Edit {
    Edit::Create {
        id: "express".into(),
        draft: draft(),
    }
}
fn remove(id: &str) -> Edit {
    Edit::Remove { id: id.into() }
}

#[test]
fn preserve_identity_order_omissions_and_independent_expectation() {
    let t = symbol(CODE);
    let one = plan(&t, None, create()).unwrap().unwrap();
    assert_eq!(plan(&t, Some(&one), remove("express")), Ok(None));
    let two = plan(&t, Some(CASE), create()).unwrap().unwrap();
    let mut changed = draft();
    changed.name = None;
    changed.expectation = Returns(Null);
    let replacement = Edit::Replace {
        id: "express".into(),
        draft: changed,
    };
    let text = plan(&t, Some(&two), replacement.clone()).unwrap().unwrap();
    assert!(!text.ends_with('\n'));
    assert!(plan(&t, Some(&text), replacement).is_err());
    let c = example_catalog(&t, Some(&text));
    assert!(c.issues.is_empty());
    assert_eq!(c.cases.len(), 3);
    assert_eq!(c.cases[0].example.source, "decorator");
    assert_eq!(c.cases[1].id, "parcel");
    assert_eq!(c.cases[1].example.inputs.len(), 1);
    assert_eq!(c.cases[2].id, "express");
    assert_eq!(c.cases[2].example.name, None);
    assert_eq!(c.cases[2].example.expectation, Returns(Null));
    let last = plan(&t, Some(&two), remove("parcel")).unwrap().unwrap();
    assert_eq!(
        serde_json::from_str::<serde_json::Value>(&one).unwrap(),
        serde_json::from_str::<serde_json::Value>(&last).unwrap()
    );
}

#[test]
fn only_selected_safe_case_can_be_repaired_against_new_signature() {
    let t = symbol("def quote(mass: float): pass");
    let mut fixed = draft();
    fixed.inputs = [("mass".into(), Int(2))].into();
    fixed.expectation = Returns(Float(2.5));
    let repair = Edit::Replace {
        id: "parcel".into(),
        draft: fixed.clone(),
    };
    let repaired = plan(&t, Some(CASE), repair.clone()).unwrap().unwrap();
    assert!(example_catalog(&t, Some(&repaired)).issues.is_empty());
    assert!(plan(
        &t,
        Some(CASE),
        Edit::Create {
            id: "other".into(),
            draft: fixed
        }
    )
    .is_err());
    for bad in [
        "_actor",
        "password",
        "api_token",
        "../private",
        "/home/private",
    ] {
        assert!(plan(&t, Some(&CASE.replace("weight", bad)), repair.clone()).is_err());
    }
}

#[test]
fn do_not_shadow_python_or_allow_ambiguous_selectors() {
    let t = symbol(CODE);
    for id in ["decorator:2", "Absent", "Domestic"] {
        assert!(plan(&t, Some(CASE), remove(id)).is_err());
    }
    for id in ["Domestic", "parcel", "Parcel", ""] {
        assert!(plan(
            &t,
            Some(CASE),
            Edit::Create {
                id: id.into(),
                draft: draft()
            }
        )
        .is_err());
    }
    let mut dupe = draft();
    dupe.inputs.remove("international");
    assert!(plan(
        &t,
        None,
        Edit::Create {
            id: "x".into(),
            draft: dupe
        }
    )
    .is_err());
    for bad in [
        CASE.replace("Parcel", "Domestic"),
        CASE.replace("2}", "10}"),
    ] {
        assert!(plan(&t, Some(&bad), remove("parcel")).is_err());
    }
}

#[test]
fn reject_unsafe_existing_data_and_typed_nonfinite_values_without_echo() {
    let t = symbol(CODE);
    for existing in [
        CASE.replace("Parcel", "Bearer CANARY"),
        CASE.replace("2.5", r#""/home/CANARY""#),
        CASE.replace(r#""weight":2"#, r#""weight":1,"weight":2"#),
        CASE.replace("version\":1", "version\":2"),
        " ".repeat(65537),
    ] {
        let error = plan(&t, Some(&existing), remove("parcel")).unwrap_err();
        assert!(!error.contains("CANARY"));
    }
    for expected in [
        Returns(Float(f64::NAN)),
        Returns(Float(f64::INFINITY)),
        Returns(Text("token=CANARY".into())),
        Raises("unsafe()".into()),
    ] {
        let mut d = draft();
        d.expectation = expected;
        let error = plan(
            &t,
            None,
            Edit::Create {
                id: "trial".into(),
                draft: d,
            },
        )
        .unwrap_err();
        assert!(!error.contains("CANARY"));
    }
    let mut d = draft();
    d.inputs.insert("weight".into(), Float(f64::NEG_INFINITY));
    assert!(plan(
        &t,
        None,
        Edit::Create {
            id: "trial".into(),
            draft: d
        }
    )
    .is_err());
}

#[test]
fn guard_and_unsupported_python_evidence_stay_closed() {
    for code in [
        CODE.replace("def quote", "@hug.get('/')\ndef quote"),
        CODE.replace("weight: float", "weight: float, _actor"),
        CODE.replace("weight=10", "old_name=10"),
    ] {
        assert!(plan(&symbol(&code), None, create()).is_err());
    }
}

#[test]
fn drafts_preserve_input_only_and_exception_cases_without_overwriting_an_id() {
    let t = symbol(CODE);
    let text = r#"{"inputs":{"weight":3},"expectation":{"kind":"input"}}"#;
    for invalid in [
        text.replace("3}", "3,\"weight\":2}"),
        text.replace("\"inputs\"", "\"id\":\"new\",\"inputs\""),
    ] {
        assert!(serde_json::from_str::<Draft>(&invalid).is_err());
    }
    let mut d: Draft = serde_json::from_str(text).unwrap();
    let create = Edit::Create {
        id: "draft".into(),
        draft: d.clone(),
    };
    let input = plan(&t, None, create).unwrap().unwrap();
    assert_eq!(
        example_catalog(&t, Some(&input)).cases[1]
            .example
            .expectation,
        Unspecified
    );
    d.expectation = Raises("ValueError".into());
    let negative = plan(
        &t,
        Some(&input),
        Edit::Replace {
            id: "draft".into(),
            draft: d,
        },
    )
    .unwrap()
    .unwrap();
    assert_eq!(
        example_catalog(&t, Some(&negative)).cases[1]
            .example
            .expectation,
        Raises("ValueError".into())
    );
}

#[test]
fn rename_only_missing_inputs_and_keep_cases_and_metadata_intact() {
    let t = symbol("def quote(mass: float, scale: float = 1.0): pass");
    let cases = CASE.replace(
        "]}",
        r#",{"id":"other","inputs":{"mass":3},"expectation":{"kind":"input"}}]}"#,
    );
    let r = repairable(&t, &cases).unwrap();
    assert_eq!(r.id, "parcel");
    assert_eq!(r.previous, ["weight"]);
    assert_eq!(r.missing, ["mass"]);
    for (id, old, new) in [
        ("Parcel", "weight", "mass"),
        ("parcel", "other", "mass"),
        ("parcel", "weight", "scale"),
        ("other", "weight", "mass"),
    ] {
        assert!(rename_input(&t, &cases, id, old, new).is_err());
    }
    let result = rename_input(&t, &cases, "parcel", "weight", "mass").unwrap();
    assert_eq!(
        serde_json::from_str::<serde_json::Value>(&result).unwrap(),
        serde_json::from_str::<serde_json::Value>(&cases.replace("weight", "mass")).unwrap()
    );
    assert!(repairable(&t, &result).is_none());
    let collision = cases.replace("mass\":3", "mass\":2");
    assert!(rename_input(&t, &collision, "parcel", "weight", "mass").is_err());
}

#[test]
fn require_explicit_complete_type_compatible_mapping_with_no_overwrites() {
    let t = symbol("def quote(zone: str, *, mass: float, count: int, units: str='kg'): pass");
    let cases = CASE.replace("\"weight\":2", r#""area":"UK","weight":2,"count":3"#);
    let r = repairable(&t, &cases).unwrap();
    assert_eq!(r.previous, ["area", "weight"]);
    assert_eq!(r.missing, ["zone", "mass"]);
    assert!(rename_input(&t, &cases, &r.id, "area", "zone").is_err());
    for (a, b) in [
        ("mass", "zone"),
        ("zone", "zone"),
        ("zone", "count"),
        ("units", "mass"),
    ] {
        let changes = [("area".into(), a.into()), ("weight".into(), b.into())].into();
        assert!(rename_inputs(&t, &cases, &r.id, &changes).is_err());
    }
    let changes = [
        ("area".into(), "zone".into()),
        ("weight".into(), "mass".into()),
    ]
    .into();
    let result = rename_inputs(&t, &cases, &r.id, &changes).unwrap();
    let cat = example_catalog(&t, Some(&result));
    assert!(cat.issues.is_empty());
    assert_eq!(
        cat.cases[0].example.inputs,
        [
            ("zone".into(), Text("UK".into())),
            ("mass".into(), Int(2)),
            ("count".into(), Int(3))
        ]
        .into()
    );
    assert!(repairable(&t, &cases.replace("\"count\":3", "\"count\":false")).is_none());
}

#[test]
fn never_disclose_names_for_unsafe_ambiguous_or_non_rename_repairs() {
    for params in [
        "mass: str",
        "mass: int, /",
        "mass: int = 1",
        "secret: int",
        "mass: int, _actor: str",
        "weight: int, mass: int",
    ] {
        let t = symbol(&format!("def quote({params}): pass"));
        assert!(repairable(&t, CASE).is_none(), "{params}");
    }
    let t = symbol("def quote(mass: int): pass");
    for raw in [
        CASE.replace("weight", "api_key"),
        CASE.replace("weight", "_hidden"),
        CASE.replace("Parcel", "Bearer CANARY"),
        CASE.replace("2.5", r#""/home/CANARY""#),
        CASE.replace(
            "]}",
            r#",{"id":"other","inputs":{"count":3},"expectation":{"kind":"input"}}]}"#,
        ),
        CASE.replace("2}", r#"2,"weight":2}"#),
        " ".repeat(65537),
    ] {
        assert!(repairable(&t, &raw).is_none());
        assert!(!rename_input(&t, &raw, "parcel", "weight", "mass")
            .unwrap_err()
            .contains("CANARY"));
    }
    let python =
        symbol("import hug\n@hug.example(mass=4).named('Parcel')\ndef quote(mass: int): pass");
    assert!(repairable(&python, CASE).is_none());
}
