use hug_author::{extract_section, insert_section, Target, Workspace};
use hug_source::section_catalog;
use std::path::Path;

const CODE: &str = r#"import hug

def save(text: str): pass
def recent(): return []

@hug.page("/")
def home():
    editor = hug.form(save)
    return (hug.column(
        editor,
        hug.row(
            hug.heading("Pickup", level=2),  # 📦
            hug.column(hug.text('Bring a card.')),
        ),  # next to editor
        hug.table(recent, columns=["text"], refresh_on=editor.success),
    ))  # end of page


@hug.page("/loans")
def loans():
    return hug.column(hug.heading("Loans"))
"#;

fn app(code: &str) -> Workspace {
    Workspace::from([("app.py".into(), code.into())])
}

#[test]
fn move_only_display_bytes_and_reuse_on_another_page() {
    let files = app(&CODE.replace('\n', "\r\n"));
    let edit = extract_section(&files, "app.py", "home", &[1], "pickup", None).unwrap();
    let expected = CODE
        .replace(
            r#"hug.row(
            hug.heading("Pickup", level=2),  # 📦
            hug.column(hug.text('Bring a card.')),
        )"#,
            "pickup()",
        )
        .replace(
            "# end of page",
            r#"# end of page


def pickup():
    return hug.row(
        hug.heading("Pickup", level=2),  # 📦
        hug.column(hug.text('Bring a card.')),
    )"#,
        )
        .replace('\n', "\r\n");
    assert_eq!(edit.files["app.py"], expected);
    assert_eq!(edit.pages.len(), 2);
    let children = &edit.pages[0].root.children;
    assert_eq!(children[1].properties["section"].value, "pickup");
    assert_eq!(children[2].properties["refresh_on"].value, "editor.success");
    assert!(!edit.review.join("").contains("Bring a card"));
    let added = insert_section(&edit.files, "app.py", "loans", &[], 1, "pickup", None).unwrap();
    let sections = section_catalog(Path::new("app.py"), &added.files["app.py"], &added.files)
        .unwrap()
        .sections;
    let helper = sections.iter().find(|s| s.name == "pickup").unwrap();
    assert_eq!(helper.uses.len(), 2);
    assert_eq!(helper.uses[1].page, "loans");
}

#[test]
fn preserve_multiline_text_and_absent_final_newline() {
    let source = r#"import hug
@hug.page('/')
def home():
    return hug.column(
        hug.row(
            hug.text('''first
        indented
last'''),
        ),
    )"#;
    let edited = extract_section(&app(source), "app.py", "home", &[0], "note", None).unwrap();
    assert!(edited.files["app.py"]
        .ends_with("hug.text('''first\n        indented\nlast'''),\n        )"));
}

#[test]
fn refuse_name_capture_unverified_display_and_bad_paths() {
    for name in ["hug", "editor", "save", "loans", "class", "_private", "x()"] {
        assert!(
            extract_section(&app(CODE), "app.py", "home", &[1], name, None).is_err(),
            "{name}"
        );
    }
    for path in [&[][..], &[0], &[1, 0], &[1, 99], &[2]] {
        assert!(extract_section(&app(CODE), "app.py", "home", path, "pickup", None).is_err());
    }
    for code in [
        format!("{CODE}\nｐickup = 1"),
        format!("{CODE}\ndef f(): return pickup()"),
        format!("{CODE}\nfrom external import pickup"),
        format!("{CODE}\n__all__ = ['save', 'recent', 'home', 'loans']"),
        CODE.replace(
            "        ),  # next",
            "            key='x',\n        ),  # next",
        ),
        CODE.replace("hug.row(", "hug.row(hug.form(send),")
            .replace("def recent()", "def send(): pass\ndef recent()"),
        CODE.replace("hug.row(", "hug.row(hug.table(history),")
            .replace("def recent()", "def history(): return []\ndef recent()"),
        CODE.replace("hug.row(", "hug.row(*widgets,"),
        CODE.replace("'Bring a card.'", "secret()"),
    ] {
        assert!(
            extract_section(&app(&code), "app.py", "home", &[1], "pickup", None).is_err(),
            "{code}"
        );
    }
}

#[test]
fn refuse_even_a_matching_actor_on_a_guarded_page() {
    let code = r#"import hug
def identify(request) -> str: return account(request)
@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    return hug.column(hug.row(hug.text("private-canary")))
"#;
    let actor = Target {
        path: "app.py".into(),
        name: "identify".into(),
    };
    for provider in [None, Some(&actor)] {
        let error = extract_section(&app(code), "app.py", "home", &[0], "note", provider)
            .unwrap_err()
            .join("");
        assert!(error.contains("protected content"));
        assert!(!error.contains("private-canary"));
    }
}

#[test]
fn documented_extraction_produces_the_exact_python_shown() {
    let mut examples = include_str!("../../../docs/extract-section.md")
        .split("```python\n")
        .skip(1)
        .map(|s| s.split_once("```").unwrap().0);
    let source = examples.next().unwrap();
    let edit = extract_section(&app(source), "app.py", "home", &[1], "pickup", None).unwrap();
    assert_eq!(edit.files["app.py"], examples.next().unwrap());
}
