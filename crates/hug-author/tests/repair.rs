use hug_author::{repair_field, Workspace};

const PAGE: &str = r#"import hug
from posts import send

@hug.page("/board")
def home():
    writer = hug.form(
        send,
        button="text",  # text remains a label
        focus_on_success = 'text',
        clear_on_success=(
            "subject",  # café ☕
            "text",     # clear text only
        ),
    )
    return hug.column(hug.heading("text"), writer)
"#;
const F: &str = "def send(subject: str, text: str): return text";

fn workspace(page: &str, action: &str) -> Workspace {
    Workspace::from([
        ("app.py".into(), page.into()),
        ("posts.py".into(), action.into()),
    ])
}

#[test]
fn imported_field_repair_preserves_other_literals_comments_and_line_endings() {
    let page = PAGE.replace('\n', "\r\n");
    let before = workspace(&page, F);
    let after = workspace(&page, &F.replace("text", "message"));
    let result = repair_field(
        &before, &after, "app.py", "home", "writer", "text", "message",
    )
    .unwrap();
    assert_eq!(result.files.len(), 1);
    let expected = page
        .replace("= 'text',", "= 'message',")
        .replace("\"text\",     # clear", "\"message\",     # clear");
    assert_eq!(result.files["app.py"], expected);
    assert_eq!(after["app.py"], page);
    assert_eq!(before["posts.py"], F);
    let form = &result.pages[0].root.children[1];
    assert_eq!(form.properties["focus_on_success"].value, "message");
    assert_eq!(
        form.properties["clear_on_success"].value,
        "subject, message"
    );
    assert_eq!(form.properties["button"].value, "text");
    assert!(result.review.join(" ").contains("focus_on_success"));
    let mut saved = after.clone();
    saved.extend(result.files);
    assert!(repair_field(&before, &saved, "app.py", "home", "writer", "text", "message").is_err());
    let next = workspace(&expected, &F.replace("text", "x"));
    let second = repair_field(&saved, &next, "app.py", "home", "writer", "message", "x").unwrap();
    assert_eq!(second.files["app.py"], expected.replace("message", "x"));
}

#[test]
fn local_action_shift_does_not_move_the_repair_into_other_code() {
    let source = include_str!("../../../examples/board/board.py");
    let edited = source
        .replace("text: Annotated", "message_body: Annotated")
        .replace("Post(email, text,", "Post(email, message_body,");
    let before = Workspace::from([("board.py".into(), source.into())]);
    let after = Workspace::from([("board.py".into(), edited.clone())]);
    let result = repair_field(
        &before,
        &after,
        "board.py",
        "home",
        "composer",
        "text",
        "message_body",
    )
    .unwrap();
    assert_eq!(
        result.files["board.py"],
        edited
            .replace(
                "clear_on_success=[\"text\"]",
                "clear_on_success=[\"message_body\"]"
            )
            .replace(
                "focus_on_success=\"text\"",
                "focus_on_success=\"message_body\""
            )
    );
    assert_eq!(result.pages[0].root.children[2].fields, ["created", "text"]);
}

#[test]
fn a_single_explicit_option_never_introduces_the_other() {
    for option in ["focus_on_success='text'", "clear_on_success=['text']"] {
        let page=format!("import hug\nfrom posts import send\n@hug.page('/')\ndef home():\n    writer = hug.form(send, {option})\n    return writer");
        let before = workspace(&page, F);
        let after = workspace(&page, "def send(subject:str, body:str=''): pass");
        let result =
            repair_field(&before, &after, "app.py", "home", "writer", "text", "body").unwrap();
        assert_eq!(result.files["app.py"], page.replace("'text'", "'body'"));
    }
}

#[test]
fn no_guessing_between_unchanged_missing_ambiguous_or_unresolved_names() {
    let before = workspace(PAGE, F);
    let changed = F.replace("text", "body");
    let after = workspace(PAGE, &changed);
    for (binding, old, new) in [
        ("send", "text", "body"),
        ("writer", "body", "text"),
        ("writer", "text", "subject"),
        ("writer", "text", "_private"),
        ("writer", "unknown", "body"),
        ("writer", "text", "text"),
    ] {
        assert!(repair_field(&before, &after, "app.py", "home", binding, old, new).is_err());
    }
    for source in [
        F,
        "def send(subject:str,text:str,body:str): pass",
        "def send(subject:str,body:Unknown): pass",
        "def send(subject:str,body:str,body:str): pass",
        "def send(body:str): pass",
        "def send(subject:str,body:str): pass\nif flag: send = other",
        "def send(subject:str,body:str): pass\n__all__=[]",
        "def send(subject:str,body:str): pass\nimport other as send",
    ] {
        assert!(
            repair_field(
                &before,
                &workspace(PAGE, source),
                "app.py",
                "home",
                "writer",
                "text",
                "body"
            )
            .is_err(),
            "{source}"
        );
    }
    let concurrent = workspace(&PAGE.replace("button=\"text\"", "button=\"new\""), &changed);
    assert!(repair_field(
        &before,
        &concurrent,
        "app.py",
        "home",
        "writer",
        "text",
        "body"
    )
    .is_err());
    for page in [
        PAGE.replace("= 'text'", r"= 't\x65xt'"),
        PAGE.replace("= 'text'", "= dynamic()"),
        PAGE.replace("writer)", "writer, writer)"),
        PAGE.replace("writer)", "writer, unknown())"),
        PAGE.replace(
            "page(\"/board\")",
            "page(\"/board\",provide={'_actor': guard})",
        ),
        PAGE.replace("send,\n", "send,\n        **settings,\n"),
    ] {
        assert!(
            repair_field(
                &workspace(&page, F),
                &workspace(&page, &changed),
                "app.py",
                "home",
                "writer",
                "text",
                "body"
            )
            .is_err(),
            "{page}"
        );
    }
}

#[test]
fn field_repair_beside_a_section_leaves_the_helper_and_call_unchanged() {
    let source = PAGE
        .replace(
            "@hug.page",
            "def notice(): return hug.text('text')\n\n@hug.page",
        )
        .replace("writer)", "writer, notice())");
    let before = workspace(&source, F);
    let after = workspace(&source, &F.replace("text", "message"));
    let result = repair_field(
        &before, &after, "app.py", "home", "writer", "text", "message",
    )
    .unwrap();
    assert!(result.files["app.py"].contains("def notice(): return hug.text('text')"));
    assert!(result.files["app.py"].contains("writer, notice())"));
    assert_eq!(result.pages[0].root.children[2].kind, "section");
}
