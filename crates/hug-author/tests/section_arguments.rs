use hug_author::{
    insert_section, insert_section_with_args, set_section_argument, set_section_text, Target,
    Workspace,
};
use std::collections::BTreeMap;

fn app() -> Workspace {
    let source = include_str!("../../../docs/section-arguments.md")
        .split_once("```python\n")
        .unwrap()
        .1
        .split_once("```")
        .unwrap()
        .0;
    Workspace::from([("app.py".into(), source.into())])
}

fn args(title: &str, day: &str) -> BTreeMap<String, String> {
    BTreeMap::from([("title".into(), title.into()), ("day".into(), day.into())])
}

#[test]
fn declaration_order_and_one_literal_change_in_nested_linked_layout() {
    let mut files = app();
    let source = files["app.py"]
        .replace("@hug.page(\"/\")", "def save(item: str): pass\ndef items(): return []\n\n@hug.page(\"/\")")
        .replace("    return hug.column(hug.heading(\"Library\")", "    editor = hug.form(save)\n    return hug.column(hug.row(editor, hug.table(items, columns=['item'], refresh_on=editor.success))")
        .replace("day=\"Monday\"))", "day=\"Monday\"))  # keep 🧰")
        .replace('\n', "\r\n");
    files.insert("app.py".into(), source.clone());
    let added = insert_section_with_args(
        &files,
        "app.py",
        "home",
        &[0],
        1,
        "notice",
        &args("Tools 🧰", "Tuesday"),
        None,
    )
    .unwrap();
    let expected = source.replace(
        "editor, hug.table",
        "editor, notice(title=\"Tools 🧰\", day=\"Tuesday\"), hug.table",
    );
    assert_eq!(added.files["app.py"], expected);
    assert!(!added.review.join("").contains("Tuesday"));
    files.extend(added.files);
    let value = "Wed\n\"); secret() # \\ 🦀";
    let edit = set_section_argument(&files, "app.py", "home", &[0, 1], "day", value, None).unwrap();
    assert_eq!(
        edit.files["app.py"],
        expected.replace("\"Tuesday\"", r#""Wed\n\"); secret() # \\ 🦀""#)
    );
    assert!(!edit.review.join("").contains("secret"));
    assert_eq!(
        edit.pages[0].root.children[0].children[1].properties["arg.day"].value,
        value
    );
}

#[test]
fn shared_reminder_and_local_day_are_separate_changes() {
    let files = app();
    let edit =
        set_section_argument(&files, "app.py", "returns", &[1], "day", "Thursday", None).unwrap();
    assert_eq!(
        edit.files["app.py"],
        files["app.py"].replace("Friday", "Thursday")
    );
    for index in [0, 1] {
        assert!(set_section_text(&files, "app.py", "notice", &[index], "new").is_err());
    }
    let reminder = set_section_text(&files, "app.py", "notice", &[2], "Welcome!").unwrap();
    assert_eq!(
        reminder.files["app.py"],
        files["app.py"].replace("Bring your library card.", "Welcome!")
    );
}

#[test]
fn require_a_complete_set_of_safe_arguments() {
    let files = app();
    assert!(insert_section(&files, "app.py", "home", &[], 1, "notice", None).is_err());
    let mut extra = args("A", "B");
    extra.insert("extra".into(), "secret".into());
    for fields in [
        extra,
        BTreeMap::from([("day".into(), "secret".into())]),
        BTreeMap::from([("x".into(), "secret".into()), ("day".into(), "B".into())]),
        args("A", "\0"),
        args("A", &"é".repeat(32769)),
    ] {
        let result =
            insert_section_with_args(&files, "app.py", "home", &[], 0, "notice", &fields, None);
        assert!(!result.err().unwrap().join("").contains("secret"));
    }
    for (path, key, value) in [
        (&[0][..], "day", "new"),
        (&[2], "day", "new"),
        (&[1], "day", "Monday"),
        (&[1], "day", "\0"),
        (&[1], "other", "new"),
    ] {
        assert!(set_section_argument(&files, "app.py", "home", path, key, value, None).is_err());
    }
    let mut dynamic = files.clone();
    dynamic.insert(
        "app.py".into(),
        files["app.py"].replace("\"Monday\"", "compute()"),
    );
    assert!(set_section_argument(&dynamic, "app.py", "home", &[1], "day", "new", None).is_err());
}

#[test]
fn preserve_provider_and_only_accept_exact_match() {
    let mut files = app();
    let source = files["app.py"]
        .replace("import hug", "import hug\nfrom accounts import identify")
        .replace(
            "@hug.page(\"/\")\ndef home():",
            "@hug.page(\"/\", provide={'_actor': identify})\ndef home(*, _actor):",
        );
    files.insert("app.py".into(), source.clone());
    for path in ["accounts.py", "other.py"] {
        files.insert(
            path.into(),
            "def identify(request) -> str: return verify(request)".into(),
        );
    }
    let provider = |path: &str| Target {
        path: path.into(),
        name: "identify".into(),
    };
    for actor in [
        None,
        Some(provider("other.py")),
        Some(provider("accounts.py")),
    ] {
        let allowed = actor.as_ref().is_some_and(|p| p.path == "accounts.py");
        let added = insert_section_with_args(
            &files,
            "app.py",
            "home",
            &[],
            1,
            "notice",
            &args("Tools", "Sunday"),
            actor.as_ref(),
        );
        let changed = set_section_argument(
            &files,
            "app.py",
            "home",
            &[1],
            "day",
            "Sunday",
            actor.as_ref(),
        );
        assert_eq!(added.is_ok(), allowed);
        assert_eq!(changed.is_ok(), allowed);
        if allowed {
            assert_eq!(
                changed.unwrap().files["app.py"],
                source.replace("Monday", "Sunday")
            );
        }
    }
}

#[test]
fn heading_diagnostic_names_the_field_and_body_text_may_be_empty() {
    let files = app();
    for failure in [
        insert_section_with_args(
            &files,
            "app.py",
            "home",
            &[],
            1,
            "notice",
            &args("   ", "B"),
            None,
        ),
        set_section_argument(&files, "app.py", "home", &[1], "title", " ", None),
    ] {
        let message = failure.err().unwrap().join("");
        assert!(
            message.contains("title") && message.contains("heading"),
            "{message}"
        );
    }
    for accepted in ["", &"é".repeat(32768)] {
        set_section_argument(&files, "app.py", "home", &[1], "day", accepted, None).unwrap();
    }
}
