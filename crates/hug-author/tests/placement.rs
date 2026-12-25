//! A placement is a child path in the current layout, not a source line.
use hug_author::{insert_component, remove_component, Component, Target, Workspace};
use hug_source::LayoutNode;

const SOURCE: &str = r##"# coding: utf-8
import hug
from helpers import quote, recent

@hug.page("/", title="履歴")
def home():
    # Keep this quote
    editor = hug.form(quote, button="Évaluer")
    return hug.column(
        hug.heading("📦"),
        hug.row(editor, hug.text("# — £"), key="left"),
        hug.column(hug.table(recent, columns=["title"], refresh_on=editor.success), hug.text("Fin")),
        key="root",
    )"##;

fn app(source: &str) -> Workspace {
    Workspace::from([
        ("app.py".into(), source.into()),
        (
            "helpers.py".into(),
            "def quote(weight: float): pass\ndef recent(): return []".into(),
        ),
        ("notes.py".into(), "def note(label: str): pass".into()),
    ])
}

fn text() -> Component {
    Component::Text {
        text: "N°3 😄 \"#\"\n\r\t".into(),
    }
}

fn form() -> Component {
    Component::Form {
        target: Target {
            path: "notes.py".into(),
            name: "note".into(),
        },
        binding: "memo".into(),
        button: None,
        clear_on_success: vec![],
        focus_on_success: None,
    }
}

fn at<'a>(root: &'a LayoutNode, path: &[usize]) -> &'a LayoutNode {
    path.iter().fold(root, |node, &index| &node.children[index])
}

#[test]
fn nested_round_trips_do_not_change_the_event_or_neighboring_groups() {
    for eol in ["\n", "\r\n"] {
        let original = SOURCE.replace('\n', eol);
        for (path, children) in [(&[][..], 3), (&[1][..], 2), (&[2][..], 2)] {
            for gap in 0..=children {
                let files = app(&original);
                let change =
                    insert_component(&files, "app.py", "home", path, gap, &text(), None).unwrap();
                let mut selected = path.to_vec();
                selected.push(gap);
                let inserted = at(&change.pages[0].root, &selected);
                assert_eq!(inserted.kind, "text");
                let Component::Text { text } = text() else {
                    unreachable!()
                };
                assert_eq!(inserted.properties["text"].value, text);
                let mut draft = files;
                draft.extend(change.files);
                let undo = remove_component(&draft, "app.py", "home", &selected, None).unwrap();
                assert_eq!(undo.files["app.py"], original, "{path:?} at {gap}");
                assert_eq!(
                    at(&undo.pages[0].root, &[2, 0]).properties["refresh_on"].value,
                    "editor.success"
                );
            }
        }
    }
}

#[test]
fn each_edit_uses_offsets_from_the_previous_result() {
    let mut files = app(&SOURCE.replace('\n', "\r\n"));
    files.extend(
        insert_component(&files, "app.py", "home", &[1], 1, &form(), None)
            .unwrap()
            .files,
    );
    files.extend(
        insert_component(&files, "app.py", "home", &[], 1, &text(), None)
            .unwrap()
            .files,
    );
    files.extend(
        remove_component(&files, "app.py", "home", &[2, 1], None)
            .unwrap()
            .files,
    );
    files.extend(
        remove_component(&files, "app.py", "home", &[1], None)
            .unwrap()
            .files,
    );
    assert_eq!(
        files["app.py"],
        SOURCE
            .replace("quote, recent", "quote, recent\nfrom notes import note")
            .replace('\n', "\r\n")
    );
}

#[test]
fn decline_unsupported_encodings_before_using_byte_offsets() {
    for source in [
        format!("\u{feff}{SOURCE}"),
        SOURCE.replace("utf-8", "latin-1"),
        SOURCE.replace('\n', "\r"),
        SOURCE.replace("    return", "\r    return"),
    ] {
        let files = app(&source);
        assert!(insert_component(&files, "app.py", "home", &[], 0, &text(), None).is_err());
        assert!(remove_component(&files, "app.py", "home", &[0], None).is_err());
    }
}

fn nested(depth: usize) -> String {
    format!("import hug\n@hug.page('/')\ndef home():\n    return {}hug.row(hug.text('A'), hug.text('B')){}", "hug.column(".repeat(depth),")".repeat(depth))
}

#[test]
fn depth_limits_fail_closed_on_unknown_layouts() {
    let supported = app(&nested(28));
    let parent = vec![0; 28];
    let change = insert_component(&supported, "app.py", "home", &parent, 1, &text(), None).unwrap();
    assert_eq!(at(&change.pages[0].root, &parent).children.len(), 3);
    let mut path = parent.clone();
    path.push(1);
    let undo = remove_component(&change.files, "app.py", "home", &path, None).unwrap();
    assert_eq!(undo.files["app.py"], supported["app.py"]);
    let too_deep = app(&nested(36));
    assert!(insert_component(&too_deep, "app.py", "home", &[], 0, &text(), None).is_err());
    assert!(remove_component(&too_deep, "app.py", "home", &[0], None).is_err());
}

#[test]
fn ambiguous_comment_ownership_and_parenthesized_children_are_refused() {
    for (chunk, part, index) in [
        ("return hug.text('Old') # about old", text(), 0),
        (
            "# describe return\n    return hug.column(hug.text('A'))",
            form(),
            0,
        ),
        (
            "return hug.column(\n        # describe A\n\n        hug.text('A')\n    )",
            text(),
            0,
        ),
        (
            "return hug.column(\r        hug.text('A'), # describes A\r    )",
            text(),
            1,
        ),
        ("return hug.column((hug.text('A')))", text(), 1),
    ] {
        let source = format!("import hug\n@hug.page('/')\ndef home():\n    {chunk}");
        let result = insert_component(&app(&source), "app.py", "home", &[], index, &part, None);
        assert!(result.is_err(), "{chunk:?}");
    }
}

#[test]
fn insertion_budget_applies_to_the_added_tree() {
    let files = app(&nested(0));
    let group = |count| Component::Row {
        children: vec![text(); count],
    };
    assert!(insert_component(&files, "app.py", "home", &[], 0, &group(511), None).is_ok());
    assert!(insert_component(&files, "app.py", "home", &[], 0, &group(512), None).is_err());
}

#[test]
fn nested_component_goes_in_the_requested_gap_even_after_imports_shift() {
    let group = Component::Column {
        children: vec![
            text(),
            Component::Row {
                children: vec![form(), text()],
            },
        ],
    };
    let files = app(SOURCE);
    let draft = insert_component(&files, "app.py", "home", &[2], 1, &group, None).unwrap();
    let root = &draft.pages[0].root;
    assert_eq!(
        at(root, &[2, 0]).properties["refresh_on"].value,
        "editor.success"
    );
    let nested = at(root, &[2, 1, 1, 0]);
    assert_eq!(nested.binding.as_deref(), Some("memo"));
    assert_eq!(nested.target.as_deref(), Some("note"));
    assert_eq!(at(root, &[2, 2]).properties["text"].value, "Fin");
    let mut next = files;
    next.extend(draft.files);
    let result = remove_component(&next, "app.py", "home", &[2, 1, 1, 0], None).unwrap();
    let root = &result.pages[0].root;
    assert_eq!(at(root, &[2, 1, 1, 0]).kind, "text");
    assert_eq!(
        at(root, &[2, 0]).properties["refresh_on"].value,
        "editor.success"
    );
    assert!(result.files["app.py"].contains("# Keep this quote\n    editor ="));
}
