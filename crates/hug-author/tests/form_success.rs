use hug_author::{set_form_success, Target, Workspace};

const BOARD: &str = include_str!("../../../examples/board/board.py");
fn app(text: &str) -> Workspace {
    Workspace::from([("app.py".into(), text.into())])
}

#[test]
fn board_reorders_resets_without_touching_table_or_comments() {
    let before = BOARD
        .replace(
            "focus_on_success=\"text\",",
            "focus_on_success='text',  # keep 📦",
        )
        .replace('\n', "\r\n");
    let proposal = set_form_success(
        &app(&before),
        "app.py",
        "home",
        &[1],
        &["email".into(), "text".into()],
        Some("text"),
        None,
    )
    .unwrap();
    assert_eq!(
        proposal.files["app.py"],
        before.replace("[\"text\"]", "[\"email\", \"text\"]")
    );
    assert_eq!(proposal.review.len(), 1);
    assert!(proposal.review[0].contains("email"));
    let node = &proposal.pages[0].root.children[1];
    assert_eq!(node.properties["clear_on_success"].value, "email, text");
    let after = set_form_success(
        &proposal.files,
        "app.py",
        "home",
        &[1],
        &[],
        Some("email"),
        None,
    )
    .unwrap();
    assert_eq!(
        after.files["app.py"],
        before
            .replace("        clear_on_success=[\"text\"],\r\n", "")
            .replace("'text'", "\"email\"")
    );
}

#[test]
fn same_handler_different_placement_round_trip() {
    let before = r#"import hug
def save(title: str): pass
@hug.page("/")
def home():
    left = hug.form(save, key="first")
    right = hug.form(save, key="second")
    return hug.row(left, right)
"#;
    let add = set_form_success(
        &app(before),
        "app.py",
        "home",
        &[1],
        &["title".into()],
        Some("title"),
        None,
    )
    .unwrap();
    assert_eq!(
        add.files["app.py"],
        before.replace(
            "key=\"second\"",
            "key=\"second\", clear_on_success=[\"title\"], focus_on_success=\"title\""
        )
    );
    let remove = set_form_success(&add.files, "app.py", "home", &[1], &[], None, None).unwrap();
    assert_eq!(remove.files["app.py"], before);
}

#[test]
fn selected_provider_required_for_a_guarded_root() {
    let before="import hug\ndef identify(request) -> str: return verify(request)\ndef save(text: str, *, _actor: str): pass\n@hug.page('/', provide={'_actor': identify})\ndef home(*, _actor): return hug.form(save)\n";
    let files = app(before);
    let actor = Target {
        path: "app.py".into(),
        name: "identify".into(),
    };
    let edit = |provider: Option<&Target>| {
        set_form_success(&files, "app.py", "home", &[], &[], Some("text"), provider)
    };
    assert!(edit(None).is_err());
    assert!(edit(Some(&Target {
        path: "app.py".into(),
        name: "save".into()
    }))
    .is_err());
    assert_eq!(
        edit(Some(&actor)).unwrap().files["app.py"],
        before.replace(
            "hug.form(save)",
            "hug.form(save, focus_on_success=\"text\")"
        )
    );
}

#[test]
fn refuse_invalid_requests_and_comment_loss() {
    let files = app(BOARD);
    for (clear, focus) in [
        (vec!["email".into(), "email".into()], None),
        (vec!["_actor".into()], None),
        (vec![], Some("unknown")),
        (vec!["text".into()], Some("text")),
    ] {
        assert!(set_form_success(&files, "app.py", "home", &[1], &clear, focus, None).is_err());
    }
    for node in [[2], [3]] {
        assert!(set_form_success(&files, "app.py", "home", &node, &[], None, None).is_err());
    }
    for source in [
        BOARD.replace(
            "[\"text\"]",
            "[\n            'text', # explanation\n        ]",
        ),
        BOARD.replace("[\"text\"]", "fields()"),
    ] {
        assert!(set_form_success(
            &app(&source),
            "app.py",
            "home",
            &[1],
            &["email".into()],
            None,
            None
        )
        .is_err());
    }
}
