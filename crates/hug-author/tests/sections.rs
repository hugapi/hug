use hug_author::{insert_section, Target, Workspace};
use hug_source::{pages_in_workspace, sections_in_workspace};
use std::path::Path;

const SOURCE: &str = r#"import hug


def banner():
    return hug.column(hug.heading("Orders 📦"), hug.text("Today"))


def note():
    return hug.text("Final sale")


def save(text: str): pass


def orders(): return []


@hug.page("/")
def home():
    editor = hug.form(save)
    return hug.column(
        hug.row(editor, hug.table(orders, columns=["text"], refresh_on=editor.success)),
        hug.text("End"),  # keep
    )


@hug.page("/info")
def info():
    return hug.column(note())
"#;

fn app(source: &str) -> Workspace {
    Workspace::from([("app.py".into(), source.into())])
}

#[test]
fn add_only_a_call_and_keep_original_display_references() {
    let source = SOURCE.replace('\n', "\r\n");
    let mut files = app(&source);
    let added = insert_section(&files, "app.py", "home", &[], 2, "banner", None).unwrap();
    let expected = source.replace("# keep\r\n", "# keep\r\n        banner(),\r\n");
    assert_eq!(files["app.py"], source);
    assert_eq!(added.files["app.py"], expected);
    files.extend(added.files);
    let again = insert_section(&files, "app.py", "home", &[], 0, "note", None).unwrap();
    let expected = expected.replace(
        "        hug.row(editor",
        "        note(),\r\n        hug.row(editor",
    );
    assert_eq!(again.files["app.py"], expected);
    files.extend(again.files);
    let added = insert_section(&files, "app.py", "home", &[1], 1, "note", None).unwrap();
    let updated = &added.files["app.py"];
    assert_eq!(
        updated,
        &expected.replace("hug.row(editor, ", "hug.row(editor, note(), ")
    );
    let path = Path::new("app.py");
    let sections = sections_in_workspace(path, updated, &files).unwrap();
    let calls = |name: &str| {
        let mut paths: Vec<_> = sections
            .iter()
            .find(|s| s.name == name)
            .unwrap()
            .uses
            .iter()
            .map(|u| {
                assert_eq!(&updated[u.call.start..u.call.end], format!("{name}()"));
                (u.page.as_str(), u.path.clone())
            })
            .collect();
        paths.sort();
        paths
    };
    assert_eq!(calls("banner"), vec![("home", vec![3])]);
    assert_eq!(
        calls("note"),
        vec![("home", vec![0]), ("home", vec![1, 1]), ("info", vec![0])]
    );
    let original = pages_in_workspace(path, updated, &files).unwrap();
    assert_eq!(original[0].root.children[0].kind, "opaque");
    assert_eq!(
        original[0].root.children[1].children[2].properties["refresh_on"].value,
        "editor.success"
    );
}

#[test]
fn only_the_resolved_guard_can_authorize_a_layout_edit() {
    let source = SOURCE
        .replace("import hug", "import hug\nfrom accounts import member")
        .replace("save(text: str)", "save(text: str, *, _actor: str)")
        .replace("orders():", "orders(*, _actor: str):")
        .replace(
            "@hug.page(\"/\")\ndef home():",
            "@hug.page(\"/\", provide={'_actor': member})\ndef home(*, _actor):",
        );
    let mut files = app(&source);
    for path in ["accounts.py", "other.py"] {
        files.insert(
            path.into(),
            "def member(request) -> str: return verify(request)".into(),
        );
    }
    let provider = |path: &str| Target {
        path: path.into(),
        name: "member".into(),
    };
    let edit = |files: &Workspace, actor: Option<&Target>| {
        insert_section(files, "app.py", "home", &[], 0, "banner", actor)
    };
    assert!(edit(&files, None).is_err());
    assert!(edit(&files, Some(&provider("other.py"))).is_err());
    let actor = provider("accounts.py");
    let result = edit(&files, Some(&actor)).unwrap();
    assert_eq!(
        result.files["app.py"],
        source.replace(
            "        hug.row(editor",
            "        banner(),\n        hug.row(editor"
        )
    );
    files.extend(result.files);
    assert!(edit(&files, None).is_err());
    let second = edit(&files, Some(&actor)).unwrap();
    assert_eq!(
        second.files["app.py"].matches("        banner(),").count(),
        2
    );
}

#[test]
fn reject_unknown_code_untrusted_helper_shapes_and_bad_positions() {
    let edit = |source: &str, section: &str| {
        insert_section(&app(source), "app.py", "home", &[], 0, section, None)
    };
    for name in [
        "home",
        "orders",
        "save",
        "missing",
        "banner()",
        "banner, save",
        "_private",
    ] {
        assert!(edit(SOURCE, name).is_err(), "{name}");
    }
    for source in [
        SOURCE.replace("def banner():", "def banner(value='x'):"),
        SOURCE.replace("def banner():", "@wrap\ndef banner():"),
        SOURCE.replace("def banner():", "async def banner():"),
        SOURCE.replace("hug.text(\"Today\")", "hug.form(save)"),
        SOURCE.replace("hug.text(\"Today\")", "hug.text(current_time())"),
        SOURCE.replace("hug.text(\"End\")", "arbitrary()"),
        SOURCE.replace("hug.text(\"End\")", "banner(unknown)"),
        SOURCE.replace(
            "        hug.row(editor",
            "        # belongs to this row\n        hug.row(editor",
        ),
        SOURCE.replace("def note():", "banner = other\n\ndef note():"),
        SOURCE.replace("def banner():", "def _private():"),
        SOURCE.replace('\n', "\r"),
    ] {
        assert!(edit(&source, "banner").is_err(), "{source}");
    }
    for (path, index) in [(&[][..], 3), (&[1], 0), (&[0, 0], 0), (&[3], usize::MAX)] {
        assert!(insert_section(&app(SOURCE), "app.py", "home", path, index, "note", None).is_err());
    }
}

#[test]
fn documented_checkout_insertion_matches_the_example() {
    let complete = include_str!("../../../docs/section-insertion.md")
        .split_once("```python\n")
        .unwrap()
        .1
        .split_once("```")
        .unwrap()
        .0;
    let original = complete.replace(
        "hug.heading(\"Checkout\"), shipping_note()",
        "hug.heading(\"Checkout\")",
    );
    let proposal = insert_section(
        &app(&original),
        "app.py",
        "checkout",
        &[],
        1,
        "shipping_note",
        None,
    )
    .unwrap();
    assert_eq!(proposal.files["app.py"], complete);
}

#[test]
fn adjacent_controls_remain_editable_without_inlining_a_shared_definition() {
    let mut files = app(SOURCE);
    files.extend(
        insert_section(&files, "app.py", "home", &[], 2, "note", None)
            .unwrap()
            .files,
    );
    let connected = hug_author::connect(&files, "app.py", "home", &[0, 1], None).unwrap();
    let text = &connected.files["app.py"];
    assert!(!text.contains("refresh_on="));
    assert_eq!(text.matches("note()").count(), 3);
    let copy = hug_author::duplicate_page(&files, "app.py", "home", "copy", "/copy").unwrap();
    assert_eq!(copy.files["app.py"].matches("note()").count(), 4);
    let unsafe_source = files["app.py"].replace("hug.text(\"Final sale\")", "hug.text(lookup())");
    files.insert("app.py".into(), unsafe_source);
    assert!(hug_author::connect(&files, "app.py", "home", &[0, 1], None).is_err());
}
