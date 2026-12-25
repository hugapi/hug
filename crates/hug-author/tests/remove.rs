use hug_author::{connect, remove_component, Target, Workspace};

const BOARD: &str = include_str!("../../../examples/board/board.py");
const PAGE: &str = r#"import hug
from actions import save, recent
from auth import member

@hug.page("/drafts", provide={"_actor": member})
def home(*, _actor):
    editor = hug.form(save, button="Post 📦")
    posts = hug.table(recent, columns=["title"])
    return hug.column(
        hug.heading("Drafts"),
        hug.row(editor, posts),
    )

@hug.page("/")
def about(): return hug.text("Other")
"#;

fn app(source: &str) -> Workspace {
    Workspace::from([("app.py".into(), source.into())])
}

fn guarded() -> (Workspace, Target) {
    let mut files = app(PAGE);
    files.insert(
        "actions.py".into(),
        "def save(title: str, *, _actor: str): pass\ndef recent(*, _actor): return []".into(),
    );
    files.insert(
        "auth.py".into(),
        "def member(request) -> str: return verify(request)".into(),
    );
    (
        files,
        Target {
            path: "auth.py".into(),
            name: "member".into(),
        },
    )
}

#[test]
fn disconnect_before_removing_either_side_of_an_event() {
    let files = app(BOARD);
    for property in ["refresh_on", "invalidate_on"] {
        let current = app(&BOARD.replace("refresh_on", property));
        for index in [1, 2] {
            let err = remove_component(&current, "app.py", "home", &[index], None).unwrap_err();
            assert!(err[0].contains("Disconnect"));
        }
    }
    let detached = connect(&files, "app.py", "home", &[2], None).unwrap().files;
    let proposal = remove_component(&detached, "app.py", "home", &[1], None).unwrap();
    let before = &detached["app.py"];
    let definition =
        before.find("    composer =").unwrap()..before.find("    return hug.column").unwrap();
    let expected = before
        .replace(&before[definition], "")
        .replace("        composer,\n", "");
    assert_eq!(proposal.files["app.py"], expected);
    assert!(expected.contains("def create_post("));
    assert!(expected.contains("refresh_every=30"));
    let reduced = remove_component(&proposal.files, "app.py", "home", &[1], None).unwrap();
    assert_eq!(reduced.pages[0].root.children.len(), 1);
    assert!(!reduced.files["app.py"].contains("hug.table("));
    assert!(reduced.files["app.py"].contains("posts = store.sqlite"));
    assert_eq!(files["app.py"], BOARD);
}

#[test]
fn remove_only_one_detached_placement_of_a_repeated_action() {
    let source="import hug\ndef save(text: str): pass\ndef recent(): return []\n@hug.page('/')\ndef home():\n    upper = hug.form(save, key='upper')\n    lower = hug.form(save, key='lower')\n    return hug.column(upper, hug.table(recent, refresh_on=upper.success), lower)\n";
    let proposal = remove_component(&app(source), "app.py", "home", &[2], None).unwrap();
    assert_eq!(
        proposal.files["app.py"],
        source
            .replace("    lower = hug.form(save, key='lower')\n", "")
            .replace(", lower)", ")")
    );
    assert!(remove_component(&app(source), "app.py", "home", &[0], None).is_err());
}

#[test]
fn guarded_nested_form_and_table_retain_provider_and_other_bytes() {
    let (mut files, actor) = guarded();
    let source = PAGE.replace('\n', "\r\n");
    files.insert("app.py".into(), source.clone());
    for (index, statement, placement, survivor) in [
        (
            0,
            "    editor = hug.form(save, button=\"Post 📦\")\r\n",
            "editor, ",
            "table",
        ),
        (
            1,
            "    posts = hug.table(recent, columns=[\"title\"])\r\n",
            ", posts",
            "form",
        ),
    ] {
        let proposal =
            remove_component(&files, "app.py", "home", &[1, index], Some(&actor)).unwrap();
        assert_eq!(proposal.files.len(), 1);
        assert_eq!(
            proposal.files["app.py"],
            source.replace(statement, "").replace(placement, "")
        );
        assert_eq!(
            proposal.pages[0].root.children[1].children[0].kind,
            survivor
        );
    }
    let wrong = Target {
        path: "other.py".into(),
        ..actor.clone()
    };
    for supplied in [None, Some(&wrong)] {
        assert!(remove_component(&files, "app.py", "home", &[1, 0], supplied).is_err());
    }
    files.insert("auth.py".into(), "member = another".into());
    assert!(remove_component(&files, "app.py", "home", &[1, 0], Some(&actor)).is_err());
}

#[test]
fn first_middle_last_and_multiline_preserve_other_arguments() {
    let factory = "import hug\n@hug.page('/')\ndef home():\n    return hug.column(";
    for (args, index, expected) in [
        ("hug.text('a'), hug.text('b')", 0, "hug.text('b')"),
        (
            "hug.text('a'), hug.text('#'), hug.text('c')",
            1,
            "hug.text('a'), hug.text('c')",
        ),
        ("hug.text('a'), hug.text('b'),", 1, "hug.text('a'),"),
        (
            "hug.text('a'), hug.text('b'), key='zone'",
            1,
            "hug.text('a'), key='zone'",
        ),
        (
            "\n        hug.text('a'),\n        hug.text('b')\n    ",
            1,
            "\n        hug.text('a'),\n    ",
        ),
    ] {
        let files = app(&format!("{factory}{args})"));
        let proposal = remove_component(&files, "app.py", "home", &[index], None).unwrap();
        assert_eq!(proposal.files["app.py"], format!("{factory}{expected})"));
    }
}

#[test]
fn uncertain_comments_assignments_and_layouts_block_deletion() {
    let (_, actor) = guarded();
    for (from, to) in [
        ("    editor =", "    # note\n    editor ="),
        ("📦\")", "📦\") # note"),
        ("save, button", "save, # note\n        button"),
        ("editor, posts", "editor, # note\n            posts"),
        ("editor, posts", "(editor), posts"),
        ("editor, posts", "editor, posts, unsupported()"),
        ("    editor =", "    audit(); editor ="),
        ("editor, posts", "editor"),
        ("editor, posts", "editor, posts, editor"),
    ] {
        let (mut files, _) = guarded();
        files.insert("app.py".into(), PAGE.replace(from, to));
        assert!(
            remove_component(&files, "app.py", "home", &[1, 0], Some(&actor)).is_err(),
            "{to}"
        );
    }
    let (files, _) = guarded();
    for node in [vec![], vec![1], vec![2], vec![1, 2], vec![0, 0]] {
        assert!(remove_component(&files, "app.py", "home", &node, Some(&actor)).is_err());
    }
}
