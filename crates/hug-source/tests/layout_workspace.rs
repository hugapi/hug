use hug_source::{pages_from_text, pages_in_workspace, LayoutNode};
use std::{collections::BTreeMap, path::Path};

const APP: &str = r#"import hug
from board import create_post, recent_posts

@hug.page("/")
def home():
    composer = hug.form(create_post, clear_on_success=["text"], focus_on_success="text")
    return hug.column(
        hug.heading("Café 🧾"),
        composer,
        hug.table(recent_posts, columns=["created", "text"], refresh_on=composer.success),
    )
"#;
const BOARD: &str = r#"raise RuntimeError("must not run")
def create_post(email: str, text: str, _private: str = "hidden"): pass
def recent_posts(cursor=None, limit=20): pass
"#;

fn read(app: &str, board: &str) -> LayoutNode {
    let files = BTreeMap::from([("board.py".into(), board.into())]);
    pages_in_workspace(Path::new("app.py"), app, &files)
        .unwrap()
        .remove(0)
        .root
}

#[test]
fn spans_address_current_draft_and_fields_follow_supplied_snapshot() {
    let draft = APP.replace('\n', "\r\n");
    let path = Path::new("site/app.py");
    let mut files = BTreeMap::from([
        ("site/app.py".into(), "bad python".to_owned()),
        ("board.py".into(), "other root".to_owned()),
        ("site/board.py".into(), BOARD.to_owned()),
    ]);
    let page = pages_in_workspace(path, &draft, &files).unwrap().remove(0);
    let [heading, form, table] = page.root.children.as_slice() else {
        panic!("{page:?}")
    };
    assert_eq!(heading.properties["text"].value, "Café 🧾");
    assert_eq!(form.fields, ["email", "text"]);
    assert_eq!(form.target.as_deref(), Some("create_post"));
    assert_eq!(table.fields, ["created", "text"]);
    assert_eq!(table.target.as_deref(), Some("recent_posts"));
    let reference = form.reference.unwrap();
    assert_eq!(&draft[reference.start..reference.end], "composer");
    let refresh = &table.properties["refresh_on"];
    assert_eq!(
        &draft[refresh.span.start..refresh.span.end],
        "composer.success"
    );
    assert!(!serde_json::to_string(&page).unwrap().contains("hidden"));
    files.insert("site/board.py".into(), BOARD.replace("text", "message"));
    assert_eq!(
        pages_in_workspace(path, &draft, &files).unwrap()[0]
            .root
            .kind,
        "opaque"
    );
    assert_eq!(
        pages_from_text(path, &draft).unwrap()[0].root.kind,
        "opaque"
    );
}

#[test]
fn unknown_private_rebound_and_dynamic_symbols_stay_opaque() {
    for board in [
        "".to_owned(),
        "not valid syntax!".into(),
        format!("{BOARD}\n__all__ = ['recent_posts']"),
        format!("{BOARD}\ncreate_post = custom"),
        format!("{BOARD}\nif flag: create_post = custom"),
        format!("{BOARD}\nexec(dynamic)"),
        format!("{BOARD}\nalias = create_post\nalias.__code__ = other"),
        format!("{BOARD}\nbuiltins.setattr(create_post, 'attr', other)"),
        format!("{BOARD}\ndef create_post(text): pass"),
        format!("# coding: latin1\n{BOARD}"),
        BOARD.replace("def create_post", "@wrap\ndef create_post"),
        BOARD.replace("def create_post", "def _create_post"),
        "from deeper import create_post, recent_posts".into(),
    ] {
        assert_eq!(read(APP, &board).kind, "opaque", "{board}");
    }
    for app in [
        APP.replace("from board", "from .board"),
        APP.replace("from board", "from package.board"),
        APP.replace("import create_post,", "import second as create_post,"),
        APP.replace("import create_post,", "import create_post as create_post,"),
        format!("{APP}\ncreate_post = custom"),
        format!("{APP}\ncreate_post.__code__ = other"),
        format!("{APP}\nfrom other import create_post"),
        format!("{APP}\nfrom other import *"),
        APP.replace("focus_on_success=\"text\"", "focus_on_success=\"_private\""),
    ] {
        assert_eq!(read(&app, BOARD).kind, "opaque", "{app}");
    }
}

#[test]
fn table_needs_its_own_public_definition_and_explicit_columns() {
    let app = "import hug\nfrom board import recent_posts\n@hug.page('/')\ndef home(): return hug.table(recent_posts, columns=['text'])";
    assert_eq!(read(app, BOARD).fields, ["text"]);
    for board in [
        BOARD.replace("def recent_posts", "@wrapper\ndef recent_posts"),
        format!("{BOARD}\n__all__ = ['create_post']"),
    ] {
        assert_eq!(read(app, &board).kind, "opaque");
    }
    for marker in ["board/__init__.py", "__init__.py"] {
        let files = BTreeMap::from([
            ("board.py".into(), BOARD.into()),
            (marker.into(), String::new()),
        ]);
        assert_eq!(
            pages_in_workspace(Path::new("app.py"), app, &files).unwrap()[0]
                .root
                .kind,
            "opaque"
        );
    }
}
