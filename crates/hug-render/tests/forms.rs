use hug_core::{Field, Kind, Plan};
use hug_render::{expired, form, form_at, FormState};
use serde_json::{json, Value};
use std::collections::BTreeMap;

fn field(name: &str, kind: Kind, default: Option<Value>) -> Field {
    Field {
        name: name.into(),
        kind,
        keyword_only: false,
        nullable: false,
        default,
    }
}

fn shipping() -> Plan {
    Plan {
        name: "calculate_shipping".into(),
        doc: "Calculate the cost of shipping a package.\n\nOther details".into(),
        fields: vec![
            field("weight", Kind::Float, None),
            field("international", Kind::Boolean, Some(json!(false))),
        ],
    }
}

fn render(
    plan: &Plan,
    values: &[(&str, &str)],
    errors: &[(&str, &str)],
    result: Option<&str>,
) -> String {
    let map = |values: &[(&str, &str)]| -> BTreeMap<String, String> {
        values
            .iter()
            .map(|&(name, value)| (name.into(), value.into()))
            .collect()
    };
    form(
        plan,
        &FormState {
            edit: None,
            token: "private<&token",
            values: &map(values)
                .into_iter()
                .map(|(k, v)| (k, v.into()))
                .collect(),
            errors: &map(errors),
            codes: &BTreeMap::new(),
            result,
        },
    )
}

#[test]
fn shipping_has_labeled_native_controls_without_scripts() {
    let page = render(&shipping(), &[], &[], None);
    assert!(page.contains("<h1>Calculate Shipping</h1>"));
    assert!(page.contains("<p>Calculate the cost of shipping a package.</p>"));
    assert!(!page.contains("Other details"));
    assert!(page.contains(r#"<form method="post" action="/"#));
    assert!(
        page.contains(r#"<input type="hidden" name="_hug_csrf" value="private&lt;&amp;token">"#)
    );
    assert!(page.contains(r#"<label for="hug-field-weight">Weight"#));
    assert!(page.contains(
        r#"<input type="number" step="any" id="hug-field-weight" name="weight" required"#
    ));
    assert!(page.contains(r#"<input type="checkbox" id="hug-field-international" name="international" value="true">International"#));
    assert!(page.contains(r#"<button type="submit">Calculate Shipping</button>"#));
    assert!(!page.contains("<script"));
    assert!(!page.contains("aria-invalid="));
    assert!(!page.contains("<pre"));
    assert!(!page.contains("autofocus"));
}

#[test]
fn invalid_weight_retains_input_and_focuses_linked_summary_without_stale_result() {
    let page = render(
        &shipping(),
        &[("weight", "not a number"), ("international", "true")],
        &[("weight", "Enter a number")],
        Some("STALE"),
    );
    assert!(page.contains(r#"tabindex="-1" autofocus"#));
    assert!(page.contains(r##"href="#hug-field-weight""##));
    assert!(page.contains(r#"aria-invalid="true" aria-describedby="hug-field-weight-error""#));
    assert!(page.contains(r#"id="hug-field-weight-error">Enter a number"#));
    assert!(page.contains(r#"type="text" inputmode="decimal""#));
    assert!(page.contains(r#"value="not a number""#));
    assert!(page.contains("checked>International"));
    assert!(!page.contains("STALE"));
    assert_eq!(page.matches("autofocus").count(), 1);
}

#[test]
fn quote_all_untrusted_content_including_default_values_and_choices() {
    let payload = r#"🐨"><script>&'危"#;
    let escaped = "🐨&quot;&gt;&lt;script&gt;&amp;&#39;危";
    let plan = Plan {
        name: payload.into(),
        doc: payload.into(),
        fields: vec![
            field("value", Kind::Text, Some(json!(payload))),
            field(
                "choice",
                Kind::Choices(vec![payload.into()]),
                Some(json!(payload)),
            ),
        ],
    };
    let page = render(&plan, &[], &[], None);
    assert!(!page.contains("<script>"));
    assert!(page.contains(&format!(r#"value="{escaped}" selected>{escaped}</option>"#)));
    let page = render(
        &plan,
        &[("value", payload)],
        &[("value", payload), ("global", payload)],
        None,
    );
    assert!(!page.contains("<script>"));
    assert!(page.contains(&format!(r#"value="{escaped}""#)));
    let page = render(&plan, &[], &[], Some(payload));
    assert!(!page.contains("<script>"));
    assert!(page.contains(&format!(r#"<pre id="hug-result">{escaped}</pre>"#)));
}

#[test]
fn preserve_false_zero_and_empty_input_instead_of_reapplying_defaults() {
    let plan = Plan {
        name: "notify".into(),
        doc: String::new(),
        fields: vec![
            field("notify", Kind::Boolean, Some(json!(true))),
            field("count", Kind::Integer, Some(json!(4))),
            field("note", Kind::Text, Some(json!("Default"))),
            field("priority", Kind::Boolean, None),
        ],
    };
    let page = render(&plan, &[], &[], None);
    assert!(page.contains(r#"value="true" checked>Notify"#));
    assert!(page.contains(r#"type="number" step="1""#));
    assert!(page.contains(r#"<select id="hug-field-priority" name="priority" required>"#));

    let page = render(
        &plan,
        &[("count", "0"), ("note", ""), ("priority", "false")],
        &[],
        Some("0"),
    );
    assert!(!page.contains(" checked>"));
    assert!(page.contains(r#"name="count" value="0""#));
    assert!(page.contains(r#"name="note" value="""#));
    assert!(page.contains(r#"<option value="false" selected>No</option>"#));
    assert!(page.contains(r#"<pre id="hug-result">0</pre>"#));
    assert!(page.contains(r#"aria-labelledby="hug-result-title" aria-live="polite""#));
    assert!(!page.contains("autofocus"));
    assert!(page.find("<pre").unwrap() < page.find("<form").unwrap());
}

#[test]
fn explicit_required_selection_and_choice_defaults() {
    let plan = Plan {
        name: "deliver".into(),
        doc: String::new(),
        fields: vec![
            field("priority", Kind::Boolean, None),
            field(
                "speed",
                Kind::Choices(vec!["standard".into(), "express".into()]),
                Some(json!("standard")),
            ),
        ],
    };
    let page = render(&plan, &[], &[], None);
    assert!(page.contains(r#"<option value="" disabled selected>Choose an option</option>"#));
    assert!(page.contains(r#"<option value="standard" selected>standard</option>"#));

    let page = render(
        &plan,
        &[("priority", "false"), ("speed", "express")],
        &[],
        Some("45.0"),
    );
    assert!(page.contains(r#"<option value="express" selected>express</option>"#));
    assert!(page.contains(r#"<option value="false" selected>No</option>"#));
    assert!(!page.contains("disabled selected"));
}

#[test]
fn binding_errors_include_a_single_readable_name() {
    let page = render(
        &shipping(),
        &[],
        &[("weight", "weight must be a finite number.")],
        None,
    );
    assert!(page.contains(">Weight must be a finite number.</a>"));
    assert!(page.contains(">Weight must be a finite number.</p>"));
}

#[test]
fn registered_form_and_recovery_return_to_the_same_escaped_route() {
    let state = FormState {
        edit: None,
        token: "session-token",
        values: &BTreeMap::new(),
        errors: &BTreeMap::new(),
        codes: &BTreeMap::new(),
        result: None,
    };
    assert_eq!(form_at(&shipping(), &state, "/"), form(&shipping(), &state));
    let action = r#"/tools/shipping/"<&'"#;
    let page = form_at(&shipping(), &state, action);
    assert!(page.contains(
        r#"<form method="post" action="/tools/shipping/&quot;&lt;&amp;&#39;" novalidate>"#
    ));
    let recovery = expired(action);
    assert!(
        recovery.contains(r#"href="/tools/shipping/&quot;&lt;&amp;&#39;">Open a fresh form</a>"#)
    );
    assert!(!recovery.contains("session-token"));
    assert!(!recovery.contains("<form"));
    assert!(!recovery.contains("autofocus"));
}

#[test]
fn invalid_route_never_creates_a_form_or_recovery_destination() {
    let state = FormState {
        edit: None,
        token: "session-token",
        values: &BTreeMap::new(),
        errors: &BTreeMap::new(),
        codes: &BTreeMap::new(),
        result: None,
    };
    for action in [
        "",
        "https://example.org",
        "//example.org",
        "/\\example.org",
        "/\n/example.org",
    ] {
        let page = form_at(&shipping(), &state, action);
        assert!(!page.contains("<form"));
        assert!(!page.contains("session-token"));
        assert!(!expired(action).contains("href="));
    }
}
