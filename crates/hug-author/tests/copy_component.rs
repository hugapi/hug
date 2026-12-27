use hug_author::{copy_component, set_section_argument, Target, Workspace};

const PAGE: &str = r#"import hug

def save(text: str): pass
def recent(): return []

@hug.page("/")
def home():
    editor = hug.form(save, button='editor.success')  # Keep 📦
    feed = hug.table(recent, columns=["text"], refresh_on=editor . success, refresh_every=30)
    return hug.row(
        hug.column(feed, editor),  # reader first
    )
"#;

fn app(source: &str) -> Workspace {
    Workspace::from([("app.py".into(), source.into())])
}

#[test]
fn linked_group_uses_fresh_bindings_and_remaps_only_references() {
    for event in ["refresh_on", "invalidate_on"] {
        let source = PAGE.replace("refresh_on", event).replace('\n', "\r\n");
        let files = app(&source);
        let copied = copy_component(&files, "app.py", "home", &[0], &[], 1, None).unwrap();
        assert_eq!(files["app.py"], source);
        let code = &copied.files["app.py"];
        assert!(!code.replace("\r\n", "").contains('\n'));
        assert_eq!(code.matches("# Keep 📦").count(), 1);
        assert_eq!(code.matches("# reader first").count(), 1);
        assert_eq!(code.matches("button='editor.success'").count(), 2);
        assert!(code.contains("hug.column(feed, editor),  # reader first"));
        assert!(code.contains("hug.column(feed_copy, editor_copy, key=\"column_copy\")"));
        assert!(code.find("editor_copy =").unwrap() < code.find("feed_copy =").unwrap());
        assert!(code.contains(&format!("{event}=editor_copy . success")));
        assert!(copied.review.join(" ").contains("30"));
        let groups = &copied.pages[0].root.children;
        assert_eq!(
            groups[0].children[0].properties[event].value,
            "editor.success"
        );
        assert_eq!(
            groups[1].children[0].properties[event].value,
            "editor_copy.success"
        );
        let again = copy_component(&copied.files, "app.py", "home", &[0], &[], 0, None).unwrap();
        let group = &again.pages[0].root.children[0];
        assert_eq!(group.properties["key"].value, "column_copy_2");
        assert_eq!(
            group.children[0].properties[event].value,
            "editor_copy_2.success"
        );
    }
}

#[test]
fn copying_one_implicit_control_pins_its_original_identity() {
    for (call, handler) in [
        ("hug.form(save)", "save"),
        ("hug.table(recent, columns=['text'])", "recent"),
    ] {
        let source = format!("import hug\ndef save(text: str): pass\ndef recent(): return []\n@hug.page('/')\ndef home():\n    return hug.row({call}, hug.column(hug.text('after')))\n");
        let edit = copy_component(&app(&source), "app.py", "home", &[0], &[1], 0, None).unwrap();
        assert!(edit
            .review
            .join(" ")
            .contains("Copy layer 0.0 to position 1 in the column at layer 0.1 on home."));
        let nodes = &edit.pages[0].root.children;
        assert_eq!(nodes[0].properties["key"].value, handler);
        assert_eq!(
            nodes[1].children[0].properties["key"].value,
            format!("{handler}_copy")
        );
        assert_eq!(nodes[1].children[1].properties["text"].value, "after");
        assert!(edit.review.join(" ").contains(handler));
    }
}

#[test]
fn section_copy_keeps_one_definition_and_separate_arguments() {
    let source = include_str!("../../../docs/section-arguments.md")
        .split_once("```python\n")
        .unwrap()
        .1
        .split_once("```")
        .unwrap()
        .0;
    let cloned = copy_component(&app(source), "app.py", "home", &[1], &[], 2, None).unwrap();
    let call = "notice(title=\"Loans\", day=\"Monday\")";
    assert_eq!(
        cloned.files["app.py"],
        source.replace(call, &format!("{call}, {call}"))
    );
    let changed =
        set_section_argument(&cloned.files, "app.py", "home", &[2], "day", "Sunday", None).unwrap();
    assert_eq!(
        changed.files["app.py"],
        source.replace(
            call,
            &format!("{call}, {}", call.replace("Monday", "Sunday"))
        )
    );
}

#[test]
fn reject_missing_or_wrong_provider_and_stale_or_opaque_placements() {
    let source = PAGE
        .replace(
            "def save(text: str)",
            "def member(request) -> str: return 'Ada'\ndef save(text: str, *, _actor: str)",
        )
        .replace("def recent()", "def recent(*, _actor: str)")
        .replace(
            "@hug.page(\"/\")\ndef home():",
            "@hug.page(\"/\", provide={'_actor': member})\ndef home(*, _actor):",
        );
    let files = app(&source);
    let actor = Target {
        path: "app.py".into(),
        name: "member".into(),
    };
    let wrong = Target {
        path: "other.py".into(),
        name: "member".into(),
    };
    let copy = |provider| copy_component(&files, "app.py", "home", &[0], &[], 1, provider);
    let review = copy(Some(&actor)).unwrap().review.join(" ");
    assert!(review.contains("Copy layer 0.0 to position 2 in the outer row on home."));
    assert!(review.contains("Keep member as the actor provider"));
    assert!(review.contains("additional read"));
    assert!(copy(None).is_err());
    assert!(copy(Some(&wrong)).is_err());
    assert_eq!(
        copy(Some(&actor)).unwrap().files["app.py"]
            .matches("provide={'_actor': member}")
            .count(),
        1
    );
    assert!(copy_component(&app(PAGE), "app.py", "home", &[3], &[], 1, None).is_err());
    assert!(copy_component(&app(PAGE), "app.py", "home", &[0], &[], 2, None).is_err());
    for code in [
        PAGE.replace("feed, editor", "feed, editor, custom()"),
        PAGE.replace(
            "    return hug.row(",
            "    if hidden(): return denied()\n    return hug.row(",
        ),
    ] {
        assert!(copy_component(&app(&code), "app.py", "home", &[0], &[], 1, None).is_err());
    }
}

#[test]
fn table_cannot_silently_keep_an_external_success_link() {
    for event in ["refresh_on", "invalidate_on"] {
        let files = app(&PAGE.replace("refresh_on", event));
        assert!(copy_component(&files, "app.py", "home", &[0, 0], &[], 1, None).is_err());
        let split = app(&PAGE
            .replace("refresh_on", event)
            .replace("hug.column(feed, editor)", "hug.column(feed), editor"));
        assert!(copy_component(&split, "app.py", "home", &[0], &[], 1, None).is_err());
    }
}

#[test]
fn cross_group_copy_pins_only_the_matching_destination_handler() {
    let source = r#"import hug
def save(text: str): pass
@hug.page("/")
def home():
    return hug.row(
        hug.column(hug.form(save), key="loans"),
        hug.column(hug.form(save), key="returns"),
    )
"#;
    let copied = copy_component(&app(source), "app.py", "home", &[0, 0], &[1], 1, None).unwrap();
    assert_eq!(
        copied.files["app.py"],
        source.replace(
            "hug.form(save), key=\"returns\"",
            "hug.form(save, key=\"save\"), hug.form(save, key=\"save_copy\"), key=\"returns\""
        )
    );
}

#[test]
fn leading_comment_stays_with_original_and_inner_comments_are_copied() {
    let source = r#"import hug
@hug.page("/")
def home():
    return hug.row(
        # Guard this caption
        hug.column(
            hug.text("Hi"),  # Keep this
        ),
        hug.column(
            hug.text("Welcome"),
        ),
    )
"#;
    let files = app(source);
    assert!(copy_component(&files, "app.py", "home", &[1], &[], 0, None).is_err());
    let copy = copy_component(&files, "app.py", "home", &[0], &[1], 1, None).unwrap();
    assert_eq!(
        copy.files["app.py"],
        source.replace(
            "            hug.text(\"Welcome\"),",
            "            hug.text(\"Welcome\"),\n            hug.column(\n                hug.text(\"Hi\"),  # Keep this\n            ),"
        )
    );
}

#[test]
fn fresh_local_does_not_hide_an_existing_helper() {
    let source = format!("{PAGE}\ndef editor_copy(): return hug.text('Title')\n");
    let copy = copy_component(&app(&source), "app.py", "home", &[0], &[], 1, None).unwrap();
    let text = &copy.files["app.py"];
    assert!(text.contains("editor_copy_2 = hug.form("));
    assert!(text.contains("refresh_on=editor_copy_2 . success"));
}

#[test]
fn peer_notices_are_visible_without_expanding_or_changing_the_audience() {
    use hug_author::{connect, set_table_options};
    let source = PAGE.replace("refresh_every=30", "notify_peers='audience_42'");
    let files = app(&source);
    let table = &[0, 0];
    let options = |every| {
        set_table_options(
            &files,
            "app.py",
            "home",
            table,
            &["text".into()],
            8,
            every,
            None,
        )
    };
    let change = options(None).unwrap();
    let description = &change.pages[0].root.children[0].children[0];
    assert_eq!(
        description.properties["notify_peers"].value,
        "Notify a named audience of changes only"
    );
    assert!(change.files["app.py"].contains("notify_peers='audience_42'"));
    assert!(!change.review.join(" ").contains("audience_42"));
    assert!(options(Some(5)).is_err());
    assert!(connect(&files, "app.py", "home", table, None).is_err());
    assert!(copy_component(&files, "app.py", "home", &[0], &[], 1, None).is_err());
}
