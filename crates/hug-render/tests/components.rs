use hug_core::{Field, Kind, Plan};
use hug_render::{components::*, FormState};
use serde_json::{json, Value};
use std::collections::BTreeMap;

fn board(kind: Kind) -> Plan {
    Plan {
        name: "create_post".into(),
        doc: String::new(),
        fields: [("email", Kind::Email), ("text", kind), ("note", Kind::Text)]
            .into_iter()
            .map(|(name, kind)| Field {
                name: name.into(),
                kind,
                omit_if_missing: false,
                keyword_only: false,
                nullable: name == "note",
                default: (name == "note").then_some(Value::Null),
            })
            .collect(),
    }
}

fn composer<'a>(plan: &'a Plan, key: &'a str, success: bool) -> FormOptions<'a> {
    FormOptions {
        plan,
        key,
        button: Some("Send <now>"),
        action: "/board?cursor.posts=x&cursor.other=y",
        focus: Some("text"),
        success,
        destructive: false,
    }
}

#[test]
fn page_escapes_text_and_nonces_and_contains_the_trusted_body() {
    let body = group(
        "row",
        &(heading("Board & notes") + &text("<script>boom</script>")),
    );
    let html = page("A < B", "/board", "never outside form", &body, "nonce\"X");
    assert!(!html.contains("never outside form"));
    assert!(!html.contains("<script>boom"));
    assert!(html.contains(r#"<div class="row"><h1>Board &amp; notes</h1><p>&lt;script&gt;boom&lt;/script&gt;</p></div>"#));
    assert!(html.contains(r#"<script nonce="nonce&quot;X">"#));
    assert!(html.contains(r#"<style nonce="nonce&quot;X">"#));
}

#[test]
fn adaptive_results_keep_scoped_labels_and_escapes() {
    let plan = board(Kind::Text);
    let settings = serde_json::from_value(json!({
        "result_label": "Note <preview>",
        "result_hint": "Keep tabs & spaces.",
        "wrap_result": false
    }))
    .unwrap();
    for (key, prefix) in [("a", "hug61"), ("b", "hug62")] {
        let state = FormState {
            edit: None,
            token: "example",
            values: &BTreeMap::new(),
            errors: &BTreeMap::new(),
            codes: &BTreeMap::new(),
            result: Some("\n001\t<script>"),
        };
        let html = form_with_settings(Some(&settings), composer(&plan, key, true), &state);
        assert!(html.contains(&format!(
            r#"<h2 id="{prefix}-result-title">Note &lt;preview&gt;</h2><p>Keep tabs &amp; spaces.</p>"#
        )));
        assert!(html.contains(&format!(
            r#"<pre id="{prefix}-result" class="unwrapped" tabindex="0" role="group" aria-labelledby="{prefix}-result-title">"#
        )));
        assert!(html.contains(">\n\n001\t&lt;script&gt;</pre>"));
        let pending = form_with_settings(Some(&settings), composer(&plan, key, false), &state);
        assert!(!pending.contains("Keep tabs"));
        assert!(!pending.contains("<pre"));
    }
}

#[test]
fn two_composers_keep_separate_controls_errors_and_success_effects() {
    let plan = board(Kind::NonEmpty);
    let initial = FormState {
        edit: None,
        token: "<&",
        values: &BTreeMap::new(),
        errors: &BTreeMap::new(),
        codes: &BTreeMap::new(),
        result: None,
    };
    let saved = form(
        composer(&plan, "a", true),
        &FormState {
            values: &BTreeMap::from([("email".into(), "a@b.org".into())]),
            ..initial
        },
    );
    let invalid = form(
        composer(&plan, "b", false),
        &FormState {
            errors: &BTreeMap::from([("text".into(), "Check text".into())]),
            ..initial
        },
    );
    assert!(saved.contains(r#"name="_hug_csrf" value="&lt;&amp;""#));
    assert!(saved.contains(r#"name="_hug_form" value="a""#));
    assert!(saved.contains(r#"action="/board?cursor.posts=x&amp;cursor.other=y""#));
    assert!(saved.contains(r#"id="hug61-field-text" name="text" autofocus"#));
    assert!(saved.contains(r#"data-check="nonempty""#));
    assert!(saved.contains(r#"type="email""#));
    assert!(saved.contains("a@b.org"));
    assert!(saved.contains("Saved."));
    assert!(!saved.contains("aria-invalid"));
    assert!(!saved.contains("hug62-field-text"));
    assert!(invalid.contains(r##"href="#hug62-field-text""##));
    assert!(invalid.contains(r#"aria-describedby="hug62-field-text-error""#));
    assert_eq!(invalid.matches("autofocus").count(), 1);
    assert!(!invalid.contains("Saved."));
    assert!(!invalid.contains("hug61-field-text"));
    let quote = form(
        composer(&plan, "c", true),
        &FormState {
            result: Some("<42>"),
            ..initial
        },
    );
    assert!(quote.contains("<pre>&lt;42&gt;</pre>"));
    assert!(!quote.contains("Saved."));
}

#[test]
fn multiline_text_and_explicit_null_preserve_distinct_empty_values() {
    let plan = board(Kind::NonEmptyTextArea(5));
    let mut values = BTreeMap::new();
    let render = |values: &hug_core::Inputs| {
        form(
            composer(&plan, "a", false),
            &FormState {
                edit: None,
                token: "t",
                values,
                errors: &BTreeMap::new(),
                codes: &BTreeMap::new(),
                result: None,
            },
        )
    };
    let null = r#"name="_hug_null.note" value="true" checked"#;
    assert!(render(&values).contains(null));
    values.insert("note".into(), String::new().into());
    values.insert("text".into(), "\n</textarea>".into());
    let posted = render(&values);
    assert!(!posted.contains(null));
    assert!(posted.contains(r#"<textarea rows="5""#));
    assert!(posted.contains("data-check=\"nonempty\">\n\n&lt;/textarea&gt;</textarea>"));
    values.insert("_hug_null.note".into(), "true".into());
    assert!(render(&values).contains(null));
    let plain = form(
        composer(&board(Kind::TextArea(4)), "a", false),
        &FormState {
            edit: None,
            token: "t",
            values: &values,
            errors: &BTreeMap::new(),
            codes: &BTreeMap::new(),
            result: None,
        },
    );
    assert!(!plain.contains(r#"data-check="nonempty""#));
}

#[test]
fn public_columns_only_with_independent_cursor_links_and_read_retry() {
    let columns = ["text".into()];
    let rows = [json!({"text":"<hello>", "email":"canary", "_private":"canary"})];
    let options = TableOptions {
        key: "recent_posts",
        columns: &columns,
        rows: &rows,
        next_url: Some("/?cursor.recent_posts=z&cursor.other=w"),
        newest_url: "/?cursor.other=w",
        refresh_url: "/?cursor.recent_posts=y&cursor.other=w",
        refresh_every: Some(30),
        failed: false,
        refresh_on: Some("composer"),
        invalidate_on: None,
    };
    let good = table(TableOptions { ..options });
    assert!(good.contains(r#"<th scope="col">Text</th>"#));
    assert!(good.contains("<td>&lt;hello&gt;</td>"));
    assert!(!good.contains("canary"));
    assert!(good.contains(r#"href="/?cursor.recent_posts=z&amp;cursor.other=w">Older"#));
    assert!(good.contains(r#"data-seconds="30""#));
    assert!(good.contains(r#"data-refresh-on="composer""#));
    assert!(!good.contains("<form"));
    for name in ["_private", "unknown"] {
        let invalid = table(TableOptions {
            columns: &[name.into()],
            ..options
        });
        assert!(!invalid.contains("canary"));
        assert!(invalid.contains("data-failed"));
    }
    let failed = table(TableOptions {
        failed: true,
        ..options
    });
    assert!(failed.contains(">Retry</a>"));
    assert!(!failed.contains("<table>"));
    let empty = table(TableOptions {
        rows: &[],
        refresh_every: None,
        ..options
    });
    assert!(empty.contains("No entries yet."));
    assert!(!empty.contains("data-seconds"));
}

#[test]
fn nested_focus_uses_the_full_path_and_form_key() {
    let mut plan = board(Kind::Text);
    plan.fields[0].name = "buyer.email".into();
    plan.fields[1].name = "seller.email".into();
    let mut options = composer(&plan, "a", true);
    options.focus = Some("seller.email");
    let html = form(
        options,
        &FormState {
            edit: None,
            token: "session",
            values: &BTreeMap::new(),
            errors: &BTreeMap::new(),
            codes: &BTreeMap::new(),
            result: None,
        },
    );
    assert!(html.contains(r#"<label for="hug61-field-buyer.email">Email"#));
    assert!(html.contains(r#"id="hug61-field-seller.email" name="seller.email" autofocus"#));
    assert_eq!(html.matches(" autofocus").count(), 1);
}

#[test]
fn section_levels_use_native_headings_and_escape_the_label() {
    assert_eq!(heading("Inbox"), section_heading("Inbox", 1));
    for level in 1..=6 {
        assert_eq!(
            section_heading("<Inbox>", level),
            format!("<h{level}>&lt;Inbox&gt;</h{level}>")
        );
    }
    assert_eq!(section_heading("A", 0), "<h1>A</h1>");
    assert_eq!(section_heading("B", 255), "<h6>B</h6>");
}

#[test]
fn destructive_cues_only_appear_by_request_and_describe_the_correct_submit_button() {
    let mut plan = board(Kind::Text);
    plan.name = "delete_post".into();
    let state = FormState {
        edit: None,
        token: "t",
        values: &BTreeMap::new(),
        errors: &BTreeMap::new(),
        codes: &BTreeMap::new(),
        result: None,
    };
    let ordinary = form(
        FormOptions {
            button: None,
            ..composer(&plan, "a", false)
        },
        &state,
    );
    assert!(!ordinary.contains("Destructive action"));
    assert!(ordinary.contains(r#"<button type="submit">Delete Post</button>"#));
    for (key, prefix) in [("a", "hug61"), ("a.b", "hug612e62")] {
        let html = form(
            FormOptions {
                destructive: true,
                button: Some("Remove <post>"),
                ..composer(&plan, key, false)
            },
            &state,
        );
        assert!(html.contains(&format!(
            r#"<p id="{prefix}-warning">Destructive action</p>"#
        )));
        assert!(html.contains(&format!(r#"<button type="submit" aria-describedby="{prefix}-warning">Remove &lt;post&gt;</button>"#)));
        assert_eq!(html.matches("type=\"submit\"").count(), 1);
        assert!(!html.contains("confirm"));
        assert!(!html.contains("onclick"));
    }
}
