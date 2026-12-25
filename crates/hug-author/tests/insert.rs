use hug_author::{insert_component, Component, Target, Workspace};

fn app(layout: &str) -> Workspace {
    Workspace::from([
        (
            "app.py".into(),
            format!(
                "# 🐨\nimport hug  # retain\n\n\n@hug.page('/')\ndef home():\n    return {layout}"
            ),
        ),
        (
            "quotes.py".into(),
            "def quote(weight: float): return weight\n".into(),
        ),
    ])
}
fn quote() -> Component {
    Component::Form {
        target: Target {
            path: "quotes.py".into(),
            name: "quote".into(),
        },
        binding: "calculator".into(),
        button: Some("Get quote".into()),
        clear_on_success: vec![],
        focus_on_success: None,
    }
}
fn apply(files: &Workspace, parent: &[usize], index: usize) -> Result<String, Vec<String>> {
    insert_component(files, "app.py", "home", parent, index, &quote(), None)
        .map(|mut p| p.files.remove("app.py").unwrap())
}

#[test]
fn preserves_utf8_crlf_no_final_newline_and_comments() {
    let mut files=app("hug.column(\n        hug.heading('Desk'), # keep\n        hug.row(hug.text('USD'), key='rates'),\n    )");
    let source = files["app.py"].replace('\n', "\r\n");
    files.insert("app.py".into(), source.clone());
    let proposed = apply(&files, &[1], 0).unwrap();
    assert_eq!(
        proposed,
        source
            .replace("# retain", "# retain\r\nfrom quotes import quote")
            .replace(
                "    return",
                "    calculator = hug.form(quote, button=\"Get quote\")\r\n    return"
            )
            .replace("hug.row(", "hug.row(calculator, ")
    );
    files.insert("app.py".into(), proposed);
    assert!(apply(&files, &[1], 0).is_err());
}

#[test]
fn append_keeps_trailing_comment_on_the_original_line() {
    let files = app("hug.column(\n        hug.text('USD'),  # currency\n    )");
    let proposed = apply(&files, &[], 1).unwrap();
    assert!(
        proposed.contains("hug.text('USD'),  # currency\n        calculator,\n    )"),
        "{proposed}"
    );
}

#[test]
fn wraps_a_lone_return_or_reference_without_copying_its_assignment() {
    let mut files = app("hug.heading('Welcome')");
    let result = apply(&files, &[], 1).unwrap();
    assert!(result.contains("hug.column(\n        hug.heading('Welcome'),\n        calculator,"));
    files.insert("app.py".into(),"import hug\ndef send(text:str): pass\n@hug.page('/')\ndef home():\n    message = hug.form(send)\n    return message".into());
    let result = apply(&files, &[], 0).unwrap();
    assert_eq!(result.matches("hug.form(send)").count(), 1);
    assert!(result.ends_with("calculator,\n        message,\n    )"));
}

#[test]
fn invalid_positions_ambiguity_and_unresolved_targets_stop_the_edit() {
    let files = app("hug.column(hug.text('A'))");
    for (parent, index) in [(&[][..], 2), (&[0], 0), (&[1], 0), (&[], usize::MAX)] {
        assert!(apply(&files, parent, index).is_err());
    }
    for layout in [
        "widget()",
        "hug.column(hug.text('A'), choose())",
        "hug.row(*others)",
    ] {
        assert!(apply(&app(layout), &[], 0).is_err());
    }
    for declaration in [
        "from other import quote",
        "from other import *",
        "quote = object()",
        "def quote(): pass",
    ] {
        let mut bad = files.clone();
        bad.get_mut("app.py")
            .unwrap()
            .push_str(&format!("\n{declaration}\n"));
        assert!(apply(&bad, &[], 0).is_err());
    }
}
