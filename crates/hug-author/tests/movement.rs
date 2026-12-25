use hug_author::{move_component, Target, Workspace};

const APP: &str = r#"import hug
from auth import member
from tasks import save, recent

@hug.page("/drafts", provide={"_actor": member})
def drafts(*, _actor):
    # Keep this comment with the definition.
    editor = hug.form(save)
    feed = hug.table(recent, columns=["title"], refresh_on=editor.success)
    return hug.column(
        hug.heading("Drafts 📦"),
        hug.row(editor, hug.text("Notes")),
        hug.column(hug.text("Recent"), feed),
    )

@hug.page("/")
def home():
    return hug.text("Home")"#;

fn app(text: &str) -> Workspace {
    Workspace::from([
        ("app.py".into(), text.into()),
        (
            "auth.py".into(),
            "def member(request) -> str: return identify(request)".into(),
        ),
        (
            "tasks.py".into(),
            "def save(title: str, *, _actor): pass\ndef recent(*, _actor: str): return []".into(),
        ),
    ])
}

fn provider() -> Target {
    Target {
        path: "auth.py".into(),
        name: "member".into(),
    }
}

#[test]
fn linked_guarded_form_moves_by_reference_and_can_move_back() {
    let source = APP.replace('\n', "\r\n");
    let mut files = app(&source);
    let before = files.clone();
    let proposal = move_component(
        &files,
        "app.py",
        "drafts",
        &[1, 0],
        &[2],
        1,
        Some(&provider()),
    )
    .unwrap();
    assert_eq!(
        proposal.review[0],
        "Move layer 0.1.0 to position 2 in the column at layer 0.2 on drafts."
    );
    assert_eq!(before, files);
    assert_eq!(proposal.files.len(), 1);
    assert_eq!(
        proposal.files["app.py"],
        source
            .replace("row(editor, ", "row(")
            .replace(", feed)", ", editor, feed)")
    );
    let controls = &proposal.pages[0].root.children[2].children;
    assert_eq!(controls[1].binding.as_deref(), Some("editor"));
    assert_eq!(controls[2].properties["refresh_on"].value, "editor.success");
    files.extend(proposal.files);
    let undo = move_component(
        &files,
        "app.py",
        "drafts",
        &[2, 1],
        &[1],
        0,
        Some(&provider()),
    )
    .unwrap();
    assert_eq!(undo.files["app.py"], source);
}

#[test]
fn source_and_destination_use_original_indices_even_when_a_group_shifts() {
    let files = app(APP);
    let plan =
        move_component(&files, "app.py", "drafts", &[0], &[2], 2, Some(&provider())).unwrap();
    let groups = &plan.pages[0].root.children;
    assert_eq!(groups.len(), 2);
    assert_eq!(groups[1].children[2].kind, "heading");
    assert_eq!(
        plan.files["app.py"],
        APP.replace("        hug.heading(\"Drafts 📦\"),\n", "")
            .replace(", feed)", ", feed, hug.heading(\"Drafts 📦\"))")
    );
}

#[test]
fn original_gap_semantics_for_all_reorders_in_one_row() {
    let labels = ["A", "B", "C", "D"];
    let render = |items: &[&str]| {
        format!(
            "import hug\n@hug.page('/')\ndef home(): return hug.row({})",
            items
                .iter()
                .map(|s| format!("hug.text('{s}')"))
                .collect::<Vec<_>>()
                .join(", ")
        )
    };
    let files = app(&render(&labels));
    for i in 0..labels.len() {
        for gap in 0..=labels.len() {
            let plan = move_component(&files, "app.py", "home", &[i], &[], gap, None);
            if gap == i || gap == i + 1 {
                assert!(plan.is_err());
            } else {
                let mut after = labels.to_vec();
                let label = after.remove(i);
                after.insert(gap - usize::from(i < gap), label);
                assert_eq!(plan.unwrap().files["app.py"], render(&after));
            }
        }
    }
}

#[test]
fn complete_groups_keep_internal_comments_and_change_indentation() {
    let source = r#"import hug
@hug.page("/")
def home():
    return hug.column(
        hug.row(
            hug.text("A"),  # inside group
            hug.text("B"),
        ),
        hug.column(
            hug.text("C"),  # stay with C
        ),
    )"#;
    let result = move_component(&app(source), "app.py", "home", &[0], &[1], 1, None).unwrap();
    assert_eq!(
        result.files["app.py"],
        r#"import hug
@hug.page("/")
def home():
    return hug.column(
        hug.column(
            hug.text("C"),  # stay with C
            hug.row(
                hug.text("A"),  # inside group
                hug.text("B"),
            ),
        ),
    )"#
    );
}

#[test]
fn refuse_unknown_authority_and_crossing_a_key_or_opaque_boundary() {
    let actor = provider();
    let files = app(APP);
    for supplied in [
        None,
        Some(&Target {
            path: "other.py".into(),
            name: "member".into(),
        }),
    ] {
        assert!(move_component(&files, "app.py", "drafts", &[1, 0], &[2], 1, supplied).is_err());
    }
    for (from, to) in [
        (
            "editor, hug.text(\"Notes\"))",
            "editor, hug.text(\"Notes\"), key='scope')",
        ),
        ("hug.heading(\"Drafts 📦\")", "custom()"),
        ("row(editor,", "row(editor, # attached\n            "),
        ("row(editor,", "row((editor),"),
        ("row(editor, hug.text(\"Notes\"))", "row(editor)"),
    ] {
        let changed = app(&APP.replace(from, to));
        assert!(
            move_component(&changed, "app.py", "drafts", &[1, 0], &[2], 1, Some(&actor)).is_err(),
            "{to}"
        );
    }
    for (node, parent, gap) in [
        (vec![], vec![], 0),
        (vec![2], vec![2], 0),
        (vec![2], vec![2, 1], 0),
        (vec![3], vec![], 0),
        (vec![1, 0], vec![2], usize::MAX),
        (vec![1], vec![0], 0),
    ] {
        assert!(move_component(
            &files,
            "app.py",
            "drafts",
            &node,
            &parent,
            gap,
            Some(&actor)
        )
        .is_err());
    }
}

#[test]
fn generated_guarded_board_moves_a_linked_form_and_table_between_sibling_groups() {
    use hug_author::{plan_with_actor, Component, Intent};

    let mut files = app(APP);
    files.remove("app.py");
    let action = |name: &str| Target {
        path: "tasks.py".into(),
        name: name.into(),
    };
    let writer = |binding: &str| Component::Form {
        target: action("save"),
        binding: binding.into(),
        button: None,
        clear_on_success: vec!["title".into()],
        focus_on_success: Some("title".into()),
    };
    let table = Component::Table {
        target: action("recent"),
        columns: vec!["title".into()],
        page_size: 10,
        refresh_on: Some("upper".into()),
        refresh_every: Some(30),
    };
    let intent = Intent::CreatePage {
        path: "app.py".into(),
        name: "drafts".into(),
        route: "/drafts".into(),
        root: Component::Column {
            children: vec![
                Component::Row {
                    children: vec![
                        writer("upper"),
                        Component::Text {
                            text: "Left".into(),
                        },
                    ],
                },
                Component::Column {
                    children: vec![table, writer("lower")],
                },
            ],
        },
    };
    let actor = provider();
    files.extend(plan_with_actor(&files, &intent, &actor).unwrap().files);
    let original = files["app.py"].clone();
    files.extend(
        move_component(&files, "app.py", "drafts", &[0, 0], &[1], 0, Some(&actor))
            .unwrap()
            .files,
    );
    let result =
        move_component(&files, "app.py", "drafts", &[1, 1], &[0], 1, Some(&actor)).unwrap();
    let groups = &result.pages[0].root.children;
    let moved = &groups[0].children[1];
    assert_eq!(moved.target.as_deref(), Some("recent"));
    assert_eq!(moved.properties["refresh_on"].value, "upper.success");
    assert_eq!(moved.properties["refresh_every"].value, "30");
    for (node, key) in groups[1].children.iter().zip(["upper", "lower"]) {
        assert_eq!(node.properties["key"].value, key);
        assert_eq!(node.binding.as_deref(), Some(key));
        assert_eq!(node.properties["focus_on_success"].value, "title");
    }
    assert_eq!(groups[1].children.len(), 2);
    assert_eq!(
        original.split_once("    return").unwrap().0,
        result.files["app.py"].split_once("    return").unwrap().0
    );
    files.extend(result.files);
    files.extend(
        move_component(&files, "app.py", "drafts", &[0, 1], &[1], 1, Some(&actor))
            .unwrap()
            .files,
    );
    files.extend(
        move_component(&files, "app.py", "drafts", &[1, 0], &[0], 0, Some(&actor))
            .unwrap()
            .files,
    );
    assert_eq!(files["app.py"], original);
}

#[test]
fn multiline_literals_and_inner_comments_move_as_original_utf8_bytes() {
    let source = r##"# 🟩
import hug
@hug.page("/")
def home():
    return hug.column(
        hug.row(
            hug.text("""Café
        # part of the text
        👩🏽‍💻"""), # retain this
            hug.text("B"),
        ),
        hug.column(
            hug.text("C"),
        ),
    )"##
    .replace('\n', "\r\n");
    let result = move_component(&app(&source), "app.py", "home", &[0], &[1], 0, None).unwrap();
    let inner = &source
        [source.find("hug.row(").unwrap()..source.find("),\r\n        hug.column(").unwrap() + 1];
    assert!(result.files["app.py"].contains(inner));
    assert!(!result.files["app.py"].replace("\r\n", "").contains('\n'));
    let moved = &result.pages[0].root.children[0].children[0];
    assert_eq!(
        &result.files["app.py"][moved.span.start..moved.span.end],
        inner
    );
}

#[test]
fn untrusted_byte_offsets_and_invalid_indices_are_refused() {
    let actor = provider();
    for text in [
        format!("\u{feff}{APP}"),
        format!("# coding: latin-1\n{APP}"),
        APP.replace('\n', "\r"),
    ] {
        assert!(move_component(
            &app(&text),
            "app.py",
            "drafts",
            &[1, 0],
            &[2],
            1,
            Some(&actor)
        )
        .is_err());
    }
    assert!(move_component(
        &app(APP),
        "app.py",
        "drafts",
        &[usize::MAX],
        &[1],
        0,
        Some(&actor)
    )
    .is_err());
}

#[test]
fn documented_board_move_matches_the_reviewed_python() {
    let guide = include_str!("../../../docs/movement.md");
    let mut examples = guide
        .split("```python\n")
        .skip(1)
        .map(|block| block.split_once("```").unwrap().0);
    let source = examples.next().unwrap();
    let expected = examples.next().unwrap();
    let files = Workspace::from([
        ("app.py".into(), source.into()),
        (
            "board.py".into(),
            include_str!("../../../examples/board/board.py").into(),
        ),
    ]);
    let proposal = move_component(&files, "app.py", "home", &[0, 0], &[1], 2, None).unwrap();
    let (before, _) = source.split_once("    return").unwrap();
    assert_eq!(proposal.files["app.py"], format!("{before}{expected}"));
}
