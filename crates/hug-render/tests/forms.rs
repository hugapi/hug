use hug_core::{Field, Kind, Plan};
use hug_render::{expired, form, form_at, FormState};
use serde_json::{json, Value};
use std::collections::BTreeMap;

fn field(name: &str, kind: Kind, default: Option<Value>) -> Field {
    Field {
        name: name.into(),
        kind,
        omit_if_missing: false,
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
        r#"<input type="text" inputmode="decimal" id="hug-field-weight" name="weight" aria-required="true""#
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
    assert!(page.contains(r#"type="text" inputmode="numeric""#));
    assert!(
        page.contains(r#"<select id="hug-field-priority" name="priority" aria-required="true">"#)
    );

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
fn stale_form_opens_a_new_document_without_resubmitting() {
    let page = hug_render::page_changed();
    assert!(page.contains("<title>Form out of date</title>"));
    assert!(page.contains("<main><header><h1>Form out of date</h1>"));
    assert!(page.contains(r#"<a class="recover" href="">Open this page again</a>"#));
    for forbidden in ["<form", "<script", "<input", "refresh", "autofocus"] {
        assert!(!page.contains(forbidden), "unexpected {forbidden}");
    }
}

#[test]
fn unavailable_page_is_a_static_notice_without_a_replay_action() {
    let page = hug_render::page_unavailable();
    assert!(page.contains(r#"<html lang="en">"#));
    assert!(page.contains("<title>Temporarily unavailable</title>"));
    assert!(page.contains("<main><header><h1>Temporarily unavailable</h1>"));
    assert!(page.contains("Try opening this page later."));
    assert!(page.contains("check the outcome before submitting again"));
    for forbidden in [
        "<form",
        "<script",
        "href=",
        "refresh",
        "session",
        "autofocus",
        "Nothing was submitted",
    ] {
        assert!(!page.contains(forbidden), "unexpected {forbidden}");
    }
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

#[test]
fn nested_records_share_ancestors_and_link_each_error_to_its_own_field() {
    let plan = Plan {
        name: "ship".into(),
        doc: String::new(),
        fields: vec![
            field("parcel.to.city", Kind::Text, None),
            field("parcel.to.postal_code", Kind::Text, None),
            field("parcel.total.amount", Kind::Float, None),
            field("parcel.price", Kind::Float, None),
            field("insured", Kind::Boolean, Some(json!(true))),
            field("return_address.city", Kind::Text, None),
        ],
    };
    let html = render(
        &plan,
        &[("parcel.to.city", "P<dx"), ("return_address.city", "SEA")],
        &[
            ("parcel.to.city", "parcel.to.city is required."),
            ("return_address.city", "Check spelling"),
        ],
        None,
    );
    let mut remaining = html.as_str();
    for marker in [
        r##"href="#hug-field-parcel.to.city">Parcel / To / City is required.</a>"##,
        r##"href="#hug-field-return_address.city">Return Address / City: Check spelling</a>"##,
        "<legend>Parcel</legend>",
        "<legend>To</legend>",
        r#"<label for="hug-field-parcel.to.city">City"#,
        r#"id="hug-field-parcel.to.city" name="parcel.to.city""#,
        r#"aria-describedby="hug-field-parcel.to.city-error""#,
        r#"value="P&lt;dx""#,
        r#"id="hug-field-parcel.to.city-error">City is required.</p>"#,
        r#"<label for="hug-field-parcel.to.postal_code">Postal Code"#,
        "</fieldset>",
        "<legend>Total</legend>",
        r#"name="parcel.total.amount""#,
        "</fieldset>",
        r#"name="parcel.price""#,
        "</fieldset>",
        r#"name="insured""#,
        "<legend>Return Address</legend>",
        r#"name="return_address.city""#,
        r#"value="SEA""#,
        "</fieldset>",
        "<button",
    ] {
        remaining = remaining
            .split_once(marker)
            .unwrap_or_else(|| panic!("missing {marker}"))
            .1;
    }
    assert_eq!(html.matches("<fieldset").count(), 4);
    assert_eq!(html.matches("</fieldset>").count(), 4);
    assert_eq!(html.matches(" autofocus").count(), 1);
}

#[test]
fn nested_headings_and_labels_escape_markup_and_keep_dotted_bindings() {
    let plan = Plan {
        name: "ship".into(),
        doc: String::new(),
        fields: vec![field("item.<script>.tags", Kind::Strings, None)],
    };
    let html = render(&plan, &[], &[], None);
    assert!(!html.contains("<script>"));
    assert!(html.contains("<legend>&lt;script&gt;</legend>"));
    assert!(html.contains("<legend>Tags</legend>"));
    assert!(html.contains(r#"name="item.&lt;script&gt;.tags""#));
    assert!(html.contains(r#"value="add:item.&lt;script&gt;.tags""#));
    assert!(html.contains("</fieldset></div></fieldset></fieldset>"));
}

#[test]
fn empty_nested_list_error_links_to_an_accessible_add_button() {
    let plan = Plan {
        name: "ship".into(),
        doc: String::new(),
        fields: vec![field("parcel.tags", Kind::Strings, None)],
    };
    let html = form(
        &plan,
        &FormState {
            edit: None,
            token: "session",
            values: &BTreeMap::from([("parcel.tags".into(), json!([]))]),
            errors: &BTreeMap::from([("parcel.tags".into(), "Check tags".into())]),
            codes: &BTreeMap::new(),
            result: None,
        },
    );
    assert!(html.contains(r##"href="#hug-field-parcel.tags">Parcel / Tags: Check tags</a>"##));
    assert!(html.contains(r#"id="hug-field-parcel.tags" aria-invalid="true" aria-describedby="hug-field-parcel.tags-error">Add Tags</button>"#));
    assert_eq!(html.matches(" autofocus").count(), 1);
}

#[test]
fn preview_uses_saved_settings_without_an_endpoint_or_enabled_actions() {
    let mut plan = shipping();
    plan.fields.push(field("tags", Kind::Strings, None));
    let settings = serde_json::from_value(json!({
        "button": "Get <quote>",
        "order": ["international", "weight", "tags"],
        "fields": {"weight": {"label":"Weight (kg)", "hint":"Include <packaging>."}}
    }))
    .unwrap();
    let values = BTreeMap::from([
        ("weight".into(), json!("10")),
        ("international".into(), json!("true")),
        ("tags".into(), json!(["chips", "<script>"])),
    ]);
    let html = hug_render::preview_form(&plan, &values, &settings);
    assert!(html.contains("Preview only."));
    assert!(!html.contains("<svg"));
    assert!(!html.contains(" · hug</title>"));
    assert!(html.find("</main>").unwrap() < html.find("Preview only.").unwrap());
    assert!(html.contains("No application code runs."));
    assert!(html.contains(r#"<pre id="hug-result">Example result</pre>"#));
    assert!(html.contains(r#"type="button" disabled>Get &lt;quote&gt;</button>"#));
    assert!(html.contains(r#"value="true" checked>International"#));
    assert!(html.contains(r#"value="10""#));
    assert!(html.contains(r#"value="&lt;script&gt;""#));
    assert!(html.find(">International").unwrap() < html.find(">Weight (kg)").unwrap());
    assert!(html.contains("Include &lt;packaging&gt;."));
    assert_eq!(html.matches("<button ").count(), 4);
    assert_eq!(html.matches(r#"<button type="button" disabled"#).count(), 4);
    for forbidden in [
        "<form",
        "action=",
        "_hug_csrf",
        "_hug_edit",
        "type=\"submit\"",
        "type=\"hidden\"",
        "<script",
        " src=",
        " href=",
    ] {
        assert!(!html.contains(forbidden), "unexpected {forbidden}");
    }
}

#[test]
fn inspection_tracks_each_saved_or_inferred_property_independently() {
    let names = ["parcel.weight".to_string(), "international".to_string()];
    let inferred = hug_render::describe_presentation(
        &names,
        "calculate_shipping",
        &Default::default(),
        "file.hug.toml",
    );
    assert_eq!(
        inferred["button"],
        json!({"value":"Calculate Shipping","source":"inferred"})
    );
    assert_eq!(
        inferred["order"],
        json!({"value":names,"source":"inferred"})
    );
    assert_eq!(
        inferred["fields"]["parcel.weight"]["label"]["value"],
        "Weight"
    );
    let settings = serde_json::from_value(json!({
        "button": "Get quote",
        "order": ["international","parcel.weight"],
        "fields": {
            "parcel.weight": {"label": "Weight (kg)"},
            "international": {"hint": "Outside the country."},
        }
    }))
    .unwrap();
    let report =
        hug_render::describe_presentation(&names, "calculate_shipping", &settings, "file.hug.toml");
    assert_eq!(
        report,
        json!({
            "button":{"value":"Get quote","source":"file.hug.toml"},
            "order":{"value":["international","parcel.weight"],"source":"file.hug.toml"},
            "fields":{
                "parcel.weight":{
                    "label":{"value":"Weight (kg)","source":"file.hug.toml"},
                    "hint":{"value":null,"source":"inferred"}
                },
                "international":{
                    "label":{"value":"International","source":"inferred"},
                    "hint":{"value":"Outside the country.","source":"file.hug.toml"}
                }
            }
        })
    );
}

#[test]
fn synthetic_answer_keeps_initial_control_defaults() {
    let mut plan = shipping();
    plan.fields[1].default = Some(json!(true));
    plan.fields.push(Field {
        nullable: true,
        ..field("note", Kind::Text, Some(Value::Null))
    });
    let html = hug_render::preview_form(&plan, &BTreeMap::new(), &Default::default());
    assert!(html.contains("checked>International"));
    assert!(html.contains("checked>Use null for Note"));
}

#[test]
fn explicit_empty_order_for_no_arguments_still_has_a_source() {
    let settings = serde_json::from_value(json!({"order": []})).unwrap();
    let report = hug_render::describe_presentation(&[], "status", &settings, "file.hug.toml");
    assert_eq!(
        report["order"],
        json!({"value":[],"source":"file.hug.toml"})
    );
}

#[test]
fn preserve_first_blank_row_through_html_parsing() {
    for value in ["\n    @@\n", "\r\n    @@\r\n", "\r    @@\r"] {
        let html = render(&shipping(), &[], &[], Some(value));
        assert!(html.contains(&format!("<pre id=\"hug-result\">\n{value}</pre>")));
    }
    let html = render(&shipping(), &[], &[], Some("    @@\n"));
    assert!(html.contains("<pre id=\"hug-result\">    @@\n</pre>"));
}
