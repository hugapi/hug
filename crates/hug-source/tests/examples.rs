use hug_source::{resolve, ExampleExpectation, ExampleValue, Symbol};
use serde_json::json;
use std::fs;

fn inspect(source: &str) -> Symbol {
    let project = tempfile::tempdir().unwrap();
    fs::write(project.path().join("sample.py"), source).unwrap();
    resolve(project.path(), "sample.py:quote").unwrap()
}

#[test]
fn shipping_examples_preserve_order_and_distinguish_input_only_from_returning_none() {
    let result = inspect(
        r#"import hug
raise RuntimeError("never import this module")
@hug.example(weight=10, international=True).named(" International ").returns(45)
@hug.example(weight=-1).raises(ValueError).named("Rejected")
@hug.example(weight=2.5)
@hug.example(weight=0).returns(None)
def quote(weight:float, international:bool=False):
    """Compute a quote.
    >>> quote(10)
    12.5
    >>> quote(+3, international=True)
    13.5
    """
    raise AssertionError
"#,
    );
    let cases = &result.examples;
    assert_eq!(cases.len(), 6, "{:?}", result.warnings);
    assert_eq!(
        serde_json::to_value(&cases[0]).unwrap(),
        json!({
            "source":"decorator","line":3,"name":"International",
            "inputs":{"weight":10,"international":true},
            "expectation":{"kind":"returns","value":45}
        })
    );
    assert_eq!(
        cases[1].expectation,
        ExampleExpectation::Raises("ValueError".into())
    );
    assert_eq!(cases[1].inputs["weight"], ExampleValue::Int(-1));
    assert_eq!(
        serde_json::to_value(&cases[2].expectation).unwrap(),
        json!({"kind":"input"})
    );
    assert_eq!(
        serde_json::to_value(&cases[3].expectation).unwrap(),
        json!({"kind":"returns","value":null})
    );
    assert_eq!(cases[4].source, "doctest");
    assert_eq!(cases[4].line, 9);
    assert_eq!(cases[4].inputs.len(), 1);
    assert_eq!(
        cases[4].expectation,
        ExampleExpectation::Returns(ExampleValue::Float(12.5))
    );
    assert_eq!(cases[5].inputs["international"], ExampleValue::Bool(true));
}

#[test]
fn malformed_or_stale_decorators_do_not_echo_labels_values_or_unknown_keys() {
    for example in [
        "(old_field='never-print')",
        "(weight='never-print')",
        "(weight=True)",
        "(weight=1, international=1)",
        "(weight=1e999)",
        "(weight=2**5)",
        "(weight=1+1j)",
        "(weight=2).returns(2).raises(ValueError)",
        "(weight=2).raises(failure())",
        "(weight=1).named('never-print').named('again')",
        "(weight=prepare('never-print'))",
        "(weight=2).returns(f'never-print{1}')",
        "(weight=2).named('   ')",
        "(weight=1).other('never-print')",
        "(weight=2).returns(9223372036854775808)",
        "(weight=-9223372036854775809)",
        "(**{'weight': 2})",
        "(1)",
        "()",
    ] {
        let symbol=inspect(&format!("import hug\n@hug.example{example}\ndef quote(weight:float, *,international:bool=False): pass"));
        assert!(symbol.examples.is_empty(), "{example}");
        let notes = symbol.warnings.join(" ");
        assert!(notes.contains("line 2"), "{example}: {notes}");
        assert!(!notes.contains("never-print") && !notes.contains("old_field"));
    }
}

#[test]
fn public_scalars_follow_the_signature_and_never_fill_in_defaults() {
    let result = inspect(
        r#"import hug
from typing import Literal
@hug.example(size=-9223372036854775808, label=None)
@hug.example(size=9223372036854775807, label="café", unit="lb")
@hug.example(size=4,unit="lost")
@hug.example(size=4.0)
@hug.example(size=False)
@hug.example(size=None)
def quote(size:int, *, label:str | None="not copied", unit:Literal["kg","lb"]="kg"): pass"#,
    );
    assert_eq!(result.examples.len(), 2, "{:?}", result.warnings);
    assert_eq!(
        result.examples[0].inputs["size"],
        ExampleValue::Int(i64::MIN)
    );
    assert_eq!(result.examples[0].inputs["label"], ExampleValue::Null);
    assert_eq!(
        result.examples[1].inputs["size"],
        ExampleValue::Int(i64::MAX)
    );
    assert!(!result.examples[0].inputs.contains_key("unit"));
    assert!(!result.warnings.join("").contains("lost"));
}

#[test]
fn refuse_redacted_signatures_even_when_sensitive_parameters_are_omitted() {
    for suffix in [
        "_actor=None",
        "key:str='never-print'",
        "password:str='never-print'",
        "file:Annotated[bytes,hug.File(max_bytes=20)]",
        "file:bytes=b''",
    ] {
        let symbol = inspect(&format!(
            r#"import hug
from typing import Annotated
@hug.example(weight=2).named("never-print")
def quote(weight:int, *, {suffix}):
    """Try it.
    >>> quote(4)
    'never-print'
    """
"#
        ));
        assert!(symbol.examples.is_empty(), "{suffix}");
        let warnings = symbol.warnings.join(" ");
        assert!(
            warnings.contains("line 3") && warnings.contains("line 6"),
            "{warnings}"
        );
        assert!(!warnings.contains("never-print") && !warnings.contains("_actor"));
    }
}

#[test]
fn doctest_reader_only_recognizes_complete_direct_calls_and_scalar_output() {
    let result = inspect(
        r#"def quote(weight:int, /, *, international:bool=False):
    """Try it.
    >>> other(10)
    11
    >>> quote(10,
    ... international=True)
    45
    >>> quote(source("never-print"))
    0
    >>> quote(3)
    surprise()
    >>> quote(4)
    5
    more output
    >>> quote(2, True)
    10
    >>> quote(weight=1)
    2
    >>> quote(5, international=True)
    "ok"
    """
"#,
    );
    assert_eq!(result.examples.len(), 1);
    assert_eq!(result.examples[0].line, 19);
    assert_eq!(result.examples[0].inputs["weight"], ExampleValue::Int(5));
    assert!(!result.warnings.join("").contains("never-print"));
}

#[test]
fn reject_ambiguous_decorator_origins_and_duplicate_labels_or_inputs() {
    for origin in ["", "import hug\nhug = other\n", "from other import hug\n"] {
        let symbol = inspect(&format!(
            "{origin}@hug.example(weight=2)\ndef quote(weight:int): pass"
        ));
        assert!(symbol.examples.is_empty());
    }
    let result = inspect(
        r#"import hug
@hug.example(weight=1).named("first")
@hug.example(weight=1).named("second")
@hug.example(weight=2).named(" first ")
@hug.example(weight=1.0)
def quote(weight:float): pass"#,
    );
    assert_eq!(result.examples.len(), 2);
    assert_eq!(
        result.examples[1].inputs["weight"],
        ExampleValue::Float(1.0)
    );
}

#[test]
fn enforce_utf8_byte_limits_and_printable_label_length() {
    for (chars, label, count) in [(2048, 80, 1), (2049, 1, 0), (1, 81, 0)] {
        let result = inspect(&format!(
            "import hug\n@hug.example(text='{}').named('{}')\ndef quote(text:str): pass",
            "é".repeat(chars),
            "é".repeat(label)
        ));
        assert_eq!(result.examples.len(), count);
    }
}

#[test]
fn doctest_only_summary_does_not_leak_rejected_input_in_public_metadata() {
    let symbol = inspect(
        r#"def quote(weight:int):
    """>>> quote(stale='never-print')
    3
    """
"#,
    );
    assert!(symbol.examples.is_empty());
    assert!(symbol
        .warnings
        .iter()
        .any(|warning| warning.contains("line 2")));
    assert!(!serde_json::to_string(&symbol)
        .unwrap()
        .contains("never-print"));
}

#[test]
fn expectation_json_round_trips_false_zero_empty_text_and_explicit_null() {
    for encoded in [
        json!({"kind":"input"}),
        json!({"kind":"returns","value":null}),
        json!({"kind":"returns","value":false}),
        json!({"kind":"returns","value":0}),
        json!({"kind":"returns","value":""}),
        json!({"kind":"raises","value":"ValueError"}),
    ] {
        let expected: ExampleExpectation = serde_json::from_value(encoded.clone()).unwrap();
        assert_eq!(serde_json::to_value(expected).unwrap(), encoded);
    }
    for bad in [
        json!({"kind":"returns","value":true,"other":"private"}),
        json!({"kind":"returns"}),
        json!({"kind":"raises","value":null}),
        json!({"kind":"returns","value":[]} ),
        json!({"kind":"returns","value":u64::MAX}),
        json!({"kind":"returns","value":"é".repeat(2049)}),
        json!({"kind":"unexpected"}),
    ] {
        assert!(
            serde_json::from_value::<ExampleExpectation>(bad.clone()).is_err(),
            "{bad}"
        );
    }
}

#[test]
fn editor_and_check_report_bad_examples_at_source_and_drop_them_after_repair() {
    use hug_source::{analyze_editor, check_text};
    use std::path::Path;
    let stale = r#"import hug
@hug.example(old_key="do-not-return")
@hug.example(weight=private_value())
def quote(weight:int):
    """A quote.
    >>> quote(stale='do-not-return')
    4
    """
"#;
    let check = |text: &str| check_text(Path::new("sample.py"), text);
    for errors in [check(stale), analyze_editor(stale).diagnostics] {
        let positions: Vec<_> = errors
            .iter()
            .map(|d| {
                (
                    d.code,
                    d.severity,
                    d.span.line,
                    d.span.column,
                    d.related.as_ref().unwrap().line,
                )
            })
            .collect();
        assert_eq!(
            positions,
            vec![
                ("HUG-EXAMPLE-001", "error", 2, 1, 4),
                ("HUG-EXAMPLE-002", "unresolved", 3, 1, 4),
                ("HUG-EXAMPLE-001", "error", 6, 5, 4)
            ]
        );
        let report = serde_json::to_string(&errors).unwrap();
        for marker in ["do-not-return", "old_key", "private_value", "stale"] {
            assert!(!report.contains(marker))
        }
    }
    let fixed = stale
        .replace("old_key=\"do-not-return\"", "weight=1")
        .replace("private_value()", "2")
        .replace("stale='do-not-return'", "3");
    assert!(check(&fixed).is_empty());
    assert!(analyze_editor(&fixed).diagnostics.is_empty());
}

#[test]
fn a_conflicting_doctest_does_not_replace_the_earlier_assertion() {
    let result = inspect(
        r#"import hug
@hug.example(weight=1).returns(2)
def quote(weight:int):
    """Compute.
    >>> quote(1)
    'never-print'
    """
"#,
    );
    assert_eq!(result.examples.len(), 1);
    assert_eq!(
        result.examples[0].expectation,
        ExampleExpectation::Returns(ExampleValue::Int(2))
    );
    assert!(result.warnings.iter().any(|s| s.contains("line 5")));
    assert!(!result.warnings.join("").contains("never-print"));
}

#[test]
fn typed_examples_resolve_only_trusted_members_and_fixed_literals() {
    let header = "import hug\nfrom datetime import date\nfrom decimal import Decimal as D, Decimal\nfrom enum import Enum\nclass Mode(Enum):\n    ADD = 'add'\n    PLUS = ADD\nAlias = Mode\nraise AssertionError('no import')\n";
    let declaration = "@hug.example(mode=Alias.PLUS, x=Decimal('1.20'), d=date.fromisoformat('2024-02-29')).returns(Decimal('1.20'))\ndef quote(mode: Mode, x: Decimal, d: date): pass\n";
    let valid = inspect(&format!("{header}{declaration}"));
    let case = &valid.examples[0];
    assert_eq!(case.typed["mode"], "enum");
    assert_eq!(case.typed["d"], "date");
    assert_eq!(case.inputs["mode"], ExampleValue::Text("add".into()));
    assert_eq!(case.inputs["x"], ExampleValue::Text("1.20".into()));
    assert_eq!(case.typed_return, Some("decimal"));
    for invalid in [
        declaration.replace("Alias.PLUS", "Mode.UNKNOWN"),
        declaration.replace("Alias.PLUS", "getattr(Mode, 'ADD')"),
        declaration.replace("Alias.PLUS", "Mode('add')"),
        declaration.replace("2024", "2023"),
        declaration.replace("Decimal('1.20')", "D('1.20')"),
        declaration.replace("Decimal('1.20')", "Decimal(1.20)"),
        declaration.replace("1.20", "Infinity"),
        format!("{declaration}Decimal = other\n"),
        format!("{declaration}Mode = other\n"),
        format!("{declaration}date = other\n"),
        format!("{declaration}hug = other\n"),
        declaration
            .replace("x: Decimal", "password: Decimal")
            .replace("x=", "password="),
    ] {
        assert!(
            inspect(&format!("{header}{invalid}")).examples.is_empty(),
            "{invalid}"
        );
    }
}

#[test]
fn decimal_scale_and_enum_return_are_distinct_from_wire_strings() {
    let result = inspect(
        r#"import hug
from decimal import Decimal
from enum import Enum
class Mode(Enum):
    ADD = "add"
@hug.example(x=Decimal(10)).returns(Mode.ADD)
@hug.example(x=Decimal("010.00")).returns(Mode.ADD)
@hug.example(x=Decimal("10.0")).returns(Mode.ADD)
@hug.example(x=None).raises(hug.InputError)
def quote(x: Decimal | None) -> Mode: pass
"#,
    );
    assert!(result.warnings.is_empty(), "{:?}", result.warnings);
    assert_eq!(result.examples.len(), 4);
    for (case, expected) in result.examples.iter().zip(["10", "10.00", "10.0"]) {
        assert_eq!(case.inputs["x"], ExampleValue::Text(expected.into()));
        assert_eq!(case.typed_return, Some("enum"));
        assert_eq!(
            case.expectation,
            ExampleExpectation::Returns(ExampleValue::Text("add".into()))
        );
    }
}

#[test]
fn correction_details_never_promote_private_values_or_arbitrary_expressions() {
    for detail in [
        "field='unknown'",
        "message=secret()",
        "message='/private/token'",
        "message='password=hidden'",
        "message='a\\nb'",
    ] {
        let result = inspect(&format!("import hug\n@hug.example(x='10 / 0').raises(hug.InputError, {detail})\ndef quote(x:str): pass\n"));
        assert!(result.examples.is_empty());
        assert!(!result.warnings.join("").contains("hidden"));
    }
}

#[test]
fn public_division_and_input_error_keep_the_file_guard() {
    let symbol = inspect(
        r#"import hug
@hug.example(expression="(12 + 8) * 3 / 4").returns(15)
@hug.example(expression="10 / 0").raises(hug.InputError)
@hug.example(expression="10 /etc/private").returns(0)
@hug.example(expression="/123").returns(0)
@hug.example(expression="3 / 2").named("3 / 2").returns(1)
def quote(expression:str): pass
"#,
    );
    assert_eq!(symbol.examples.len(), 2, "{:?}", symbol.warnings);
    assert_eq!(
        symbol.examples[1].expectation,
        ExampleExpectation::Raises("InputError".into())
    );
}

#[test]
fn only_an_unshadowed_ui_import_registers_a_component_page() {
    for (import, expected) in [
        ("from hug import ui", true),
        ("import ui", false),
        ("from hug import ui\nui = other", false),
    ] {
        let symbol = inspect(&format!(
            "{import}\n@ui.page('/', state=dict)\ndef quote(model): pass"
        ));
        assert_eq!(symbol.authored_surfaces.contains(&"page"), expected);
    }
}

#[test]
fn component_pages_are_inert_in_studio() {
    for (import, owner) in [("import hug", "hug.ui"), ("from hug import ui", "ui")] {
        let source = format!("{import}\n@{owner}.page('/', state=dict)\ndef quote(model):\n    raise RuntimeError('no discovery calls')\n");
        let symbol = inspect(&source);
        assert!(symbol.authored_surfaces.contains(&"page"));
        let pages = hug_source::pages_from_text(std::path::Path::new("app.py"), &source).unwrap();
        assert_eq!(pages[0].route.as_deref(), Some("/"));
        assert!(pages[0].route_span.is_none());
        assert_eq!(pages[0].root.kind, "opaque");
    }
}
