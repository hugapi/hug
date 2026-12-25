use hug_author::{set_table_options, Target, Workspace};

const BOARD: &str = include_str!("../../../examples/board/board.py");
const ROOT: &str = r#"import hug
def recent(): return []
@hug.page("/")
def home():
    return hug.table(recent, columns=['created', 'text'])
"#;

fn app(source: &str) -> Workspace {
    Workspace::from([("app.py".into(), source.into())])
}

fn reversed() -> [String; 2] {
    ["text".into(), "created".into()]
}

#[test]
fn board_preserves_event_and_exact_source_across_reopen() {
    let code = BOARD
        .replace("page_size=20,", "page_size = (20),  # 🗓")
        .replace('\n', "\r\n");
    let files = app(&code);
    let edit =
        set_table_options(&files, "app.py", "home", &[2], &reversed(), 1, None, None).unwrap();
    assert_eq!(files["app.py"], code);
    assert_eq!(
        edit.files["app.py"],
        code.replace("\"created\", \"text\"", "\"text\", \"created\"")
            .replace("(20)", "(1)")
            .replace("            refresh_every=30,\r\n", "")
    );
    let table = &edit.pages[0].root.children[2];
    assert_eq!(table.fields, reversed());
    assert_eq!(table.properties["refresh_on"].value, "composer.success");
    assert!(!table.properties.contains_key("refresh_every"));
    assert_eq!(edit.review.len(), 3);
    assert!(!edit.review.join(" ").contains("_email"));
    let undo = set_table_options(
        &edit.files,
        "app.py",
        "home",
        &[2],
        &["created".into(), "text".into()],
        20,
        Some(30),
        None,
    )
    .unwrap();
    assert_eq!(undo.files, files);
}

#[test]
fn edits_one_keyed_binding_and_keeps_tokens_comments_and_other_placements() {
    let code = r#"import hug
def send(text: str): pass
def recent(): return []
@hug.page("/")
def home():
    send_form = hug.form(send)
    first = hug.table(
        recent, key='left',
        columns=(
            'cre\x61ted',  # keep
            "text",
        ),
        invalidate_on=send_form.success,
    )
    second = hug.table(recent, key='right', columns=['created', 'text'])
    return hug.row(send_form, hug.column(first, second))
"#;
    let proposal = set_table_options(
        &app(code),
        "app.py",
        "home",
        &[1, 0],
        &reversed(),
        100,
        Some(15),
        None,
    )
    .unwrap();
    assert_eq!(
        proposal.files["app.py"],
        code.replace(
            "'cre\\x61ted',  # keep\n            \"text\"",
            "\"text\",  # keep\n            'cre\\x61ted'"
        )
        .replace(
            "invalidate_on=send_form.success,",
            "invalidate_on=send_form.success,\n        page_size=100,\n        refresh_every=15,"
        )
    );
    let first = &proposal.pages[0].root.children[1].children[0];
    assert_eq!(first.binding.as_deref(), Some("first"));
    assert_eq!(first.properties["key"].value, "left");
    assert_eq!(first.properties["invalidate_on"].value, "send_form.success");
    let span = first.properties["refresh_every"].span;
    assert_eq!(&proposal.files["app.py"][span.start..span.end], "15");
}

#[test]
fn exact_actor_required_and_implicit_page_size_stays_implicit() {
    let input = ROOT
        .replace(
            "def recent()",
            "def member(request) -> str: return 'Ada'\ndef recent(*, _actor: str)",
        )
        .replace(
            "@hug.page(\"/\")\ndef home()",
            "@hug.page(\"/\", provide={'_actor': member})\ndef home(*, _actor)",
        );
    let files = app(&input);
    let edit = |actor| {
        set_table_options(
            &files,
            "app.py",
            "home",
            &[],
            &reversed(),
            20,
            Some(1),
            actor,
        )
    };
    let actor = Target {
        path: "app.py".into(),
        name: "member".into(),
    };
    assert!(edit(None).is_err());
    let wrong = Target {
        path: "other.py".into(),
        name: "member".into(),
    };
    assert!(edit(Some(&wrong)).is_err());
    let proposal = edit(Some(&actor)).unwrap();
    assert_eq!(
        proposal.files["app.py"],
        input.replace(
            "['created', 'text']",
            "['text', 'created'], refresh_every=1"
        )
    );
    let stop = set_table_options(
        &proposal.files,
        "app.py",
        "home",
        &[],
        &reversed(),
        20,
        None,
        Some(&actor),
    )
    .unwrap();
    assert_eq!(
        stop.files["app.py"],
        input.replace("['created', 'text']", "['text', 'created']")
    );
}

#[test]
fn stale_projections_unverified_columns_and_unsafe_edits_are_refused() {
    let original = ["created".into(), "text".into()];
    let edit = |code: &str, path: &[usize], cols: &[String], size, poll| {
        set_table_options(&app(code), "app.py", "home", path, cols, size, poll, None)
    };
    for columns in [
        "['title', 'text']",
        "['created', '_email']",
        "names",
        "['text', 'text']",
        "[]",
    ] {
        let code = ROOT.replace("['created', 'text']", columns);
        assert!(edit(&code, &[], &reversed(), 10, None).is_err());
    }
    for cols in [
        vec![],
        vec!["text".into()],
        vec!["text".into(), "text".into()],
        vec!["text".into(), "_email".into()],
    ] {
        assert!(edit(ROOT, &[], &cols, 10, None).is_err());
    }
    let implicit = ROOT.replace(", columns=['created', 'text']", "");
    assert!(edit(&implicit, &[], &[], 10, None).is_err());
    let blank = ROOT.replace("'created'", "' '");
    assert!(edit(&blank, &[], &[" ".into(), "text".into()], 10, None).is_err());
    assert!(edit(ROOT, &[], &original, 20, None).is_err());
    assert!(edit(ROOT, &[1], &reversed(), 10, None).is_err());
    assert!(edit(BOARD, &[1], &reversed(), 10, None).is_err());
    assert!(edit(ROOT, &[], &reversed(), 0, None).is_err());
    assert!(edit(ROOT, &[], &reversed(), 101, None).is_err());
    assert!(edit(ROOT, &[], &reversed(), 10, Some(0)).is_err());
    let nested = ROOT.replace(
        "recent, columns",
        "recent, refresh_every=(\n        9 # policy\n    ), columns",
    );
    assert!(edit(&nested, &[], &original, 20, None).is_err());
    let changed = edit(&nested, &[], &original, 20, Some(15)).unwrap();
    assert_eq!(
        changed.files["app.py"],
        nested.replace("9 # policy", "15 # policy")
    );
}
