use hug_author::{
    change_route, copy_component, duplicate_page, extract_section, insert_section_with_args,
    move_component, parameterize_section, remove_page, review_section_media, set_section_argument,
    set_section_text, Proposal, Target, Workspace,
};
use std::collections::BTreeMap;

const APP: &str = r#"import hug
hug.assets('/gallery', directory='unread-directory')

def identify(request) -> str: raise PermissionError

@hug.page('/loans', provide={'_actor': identify})
def loans(*, _actor):
    return hug.column(hug.text('Guarded'))

def menu(*, title: str):
    return hug.row(
        hug.heading(title, level=2),
        hug.column(
            hug.text('Loan desk'),
            hug.link('Reserve', '/lo\x61ns'),  # keep this spelling
            hug.image('/gallery/desk.png', alt='Return slot'),
            hug.image('/gallery/star.png', alt=''),
        ),
    )

@hug.page('/')
def home():
    return hug.column(
        hug.text('Welcome'),
        menu(title='Today'),
    )
"#;

fn app(code: &str) -> Workspace {
    Workspace::from([("app.py".into(), code.into())])
}

fn reviewed(review: &[String]) {
    let text = review.join("\n");
    for expected in [
        "/loans",
        "guarded",
        "grants no access",
        "Reserve",
        "/gallery/desk.png",
        "Return slot",
        "decorative",
        "does not protect the asset mount /gallery",
    ] {
        assert!(text.contains(expected), "{expected}: {text}");
    }
    assert!(!text.contains("unread-directory"));
}

fn place(files: &Workspace, page: &str, actor: Option<&Target>) -> Result<Proposal, Vec<String>> {
    insert_section_with_args(
        files,
        "app.py",
        page,
        &[],
        0,
        "menu",
        &BTreeMap::from([("title".into(), "Tomorrow".into())]),
        actor,
    )
}

#[test]
fn extraction_keeps_escaped_spelling_and_source_comments() {
    let source = APP.split("def menu").next().unwrap().to_owned()
        + r#"@hug.page('/')
def home():
    return hug.column(
        hug.row(
            hug.link('Reserve', '/lo\x61ns'),  # keep
            hug.image('/gallery/desk.png', alt='Return slot'),
            hug.image('/gallery/star.png', alt=''),
        ),  # here
    )
"#;
    let original = source.replace('\n', "\r\n");
    let files = app(&original);
    let change = extract_section(&files, "app.py", "home", &[0], "menu", None).unwrap();
    reviewed(&change.review);
    let text = &change.files["app.py"];
    assert!(text.contains("menu(),  # here\r\n"));
    assert!(text.contains("hug.link('Reserve', '/lo\\x61ns'),  # keep\r\n"));
    assert_eq!(files["app.py"], original);
    for broken in [
        original.replace("/loans", "/renamed"),
        original.replace("'/gallery',", "'/missing',"),
    ] {
        assert!(extract_section(&app(&broken), "app.py", "home", &[0], "menu", None).is_err());
    }
}

#[test]
fn every_use_reviews_media_without_copying_helper_or_reading_files() {
    let original = APP.replace('\n', "\r\n");
    let files = app(&original);
    let added = place(&files, "home", None).unwrap();
    reviewed(&added.review);
    assert_eq!(
        added.files["app.py"],
        original.replace(
            "        hug.text('Welcome')",
            "        menu(title=\"Tomorrow\"),\r\n        hug.text('Welcome')"
        )
    );
    reviewed(&review_section_media(&files, "app.py", "menu").unwrap());
    for edit in [
        change_route(&files, "app.py", "home", "/home"),
        copy_component(&files, "app.py", "home", &[1], &[], 0, None),
        move_component(&files, "app.py", "home", &[1], &[], 0, None),
        duplicate_page(&files, "app.py", "home", "other", "/other"),
        set_section_argument(&files, "app.py", "home", &[1], "title", "Later", None),
        set_section_text(&files, "app.py", "menu", &[1, 0], "Check out"),
        parameterize_section(&files, "app.py", "menu", &[1, 0], "caption"),
    ] {
        let proposal = edit.unwrap();
        reviewed(&proposal.review);
        assert_eq!(proposal.files["app.py"].matches("def menu(").count(), 1);
        assert!(proposal.files["app.py"].contains("# keep this spelling\r\n"));
    }
    assert!(place(&files, "loans", None).is_err());
    let actor = Target {
        path: "app.py".into(),
        name: "identify".into(),
    };
    reviewed(&place(&files, "loans", Some(&actor)).unwrap().review);
    assert!(change_route(&files, "app.py", "loans", "/archive").is_err());
    assert!(remove_page(&files, "app.py", "loans").is_err());
}

#[test]
fn opaque_guards_missing_mounts_and_sibling_destinations_cannot_transfer() {
    for code in [
        APP.replace("identify}", "make_provider()}"),
        APP.replace("/loans", "/archived"),
        APP.replace("'/gallery',", "'/other',"),
        APP.replace("'unread-directory'", "folder"),
        APP.replace("'Reserve'", "label()"),
        APP.replace("alt='Return slot'", "alt=label()"),
        format!("{APP}\n@hug.get('/{{name}}')\ndef dynamic(name:str): return name\n"),
    ] {
        let mut files = app(&code);
        files.insert("other.py".into(), "import hug\nhug.assets('/gallery', directory='public')\n@hug.page('/loans')\ndef elsewhere(): return hug.text('Other')".into());
        assert!(
            review_section_media(&files, "app.py", "menu").is_err(),
            "{code}"
        );
        assert!(place(&files, "home", None).is_err(), "{code}");
        assert!(
            copy_component(&files, "app.py", "home", &[1], &[], 0, None).is_err(),
            "{code}"
        );
        assert!(
            duplicate_page(&files, "app.py", "home", "other", "/other").is_err(),
            "{code}"
        );
        assert!(
            set_section_argument(&files, "app.py", "home", &[1], "title", "Tomorrow", None)
                .is_err(),
            "{code}"
        );
        assert!(
            set_section_text(&files, "app.py", "menu", &[1, 0], "Later").is_err(),
            "{code}"
        );
    }
}
