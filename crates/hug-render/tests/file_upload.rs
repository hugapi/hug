use hug_core::{Field, Kind, Plan};
use hug_render::{form, preview_form, FormState, Presentation};

fn plan(kind: Kind) -> Plan {
    Plan {
        name: "inspect".into(),
        doc: String::new(),
        fields: vec![Field {
            name: "picture".into(),
            kind,
            omit_if_missing: false,
            keyword_only: false,
            nullable: false,
            default: None,
        }],
    }
}

#[test]
fn multipart_only_for_files_and_never_repopulate_the_picker() {
    let state = FormState {
        edit: None,
        token: "token",
        values: &[("picture".into(), "private-name.png".into())].into(),
        errors: &[("picture".into(), "Choose a file.".into())].into(),
        codes: &Default::default(),
        result: None,
    };
    assert!(!form(&plan(Kind::Text), &state).contains("multipart/form-data"));
    let page = form(
        &plan(Kind::File {
            max_bytes: 512,
            accept: None,
        }),
        &state,
    );
    assert!(page.contains(r#"enctype="multipart/form-data""#));
    assert!(
        page.contains(r#"aria-describedby="hug-field-picture-error hug-field-picture-file-info""#)
    );
    assert!(page.contains("Up to 512 bytes."));
    assert!(page.contains("Select the file again"));
    let input = page
        .split_once(r#"<input type="file""#)
        .unwrap()
        .1
        .split_once('>')
        .unwrap()
        .0;
    assert!(input.contains(r#"name="picture""#));
    assert!(input.contains(r#" aria-required="true""#));
    assert!(!input.contains("value="));
    assert!(!input.contains("accept="));
    assert!(!page.contains("private-name"));
}

#[test]
fn preview_has_no_picker_action_and_escapes_the_picker_hint() {
    let page = preview_form(
        &plan(Kind::File {
            max_bytes: 12,
            accept: Some("a/b\"><script>".into()),
        }),
        &[("picture".into(), "private-name.png".into())].into(),
        &Presentation::default(),
    );
    assert!(page.contains(r#"type="file" id="hug-field-picture" disabled"#));
    assert!(page.contains("The picker suggests a/b"));
    for forbidden in [
        "private-name",
        "<script>",
        "<form",
        "multipart/form-data",
        r#"name="picture""#,
    ] {
        assert!(!page.contains(forbidden));
    }
}
