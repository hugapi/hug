use hug_author::{repair_form_section, Proposal, Workspace};
use hug_source::control_section_catalog;
use std::path::Path;

const APP: &str = r#"import hug
from library import request_book

def identify(request) -> str: raise PermissionError
def staff(request) -> str: raise PermissionError

def request_card(*, title: str):
    """Designer: isbn stays here."""
    return hug.column(
        hug.heading(title, level=2),
        hug.form(request_book, key="request", button="isbn",
                 clear_on_success=('isbn', "note"),  # isbn 🐨
                 focus_on_success="isbn"),
    )

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(request_card(title="isbn"), key="loans")

@hug.page("/returns", provide={"_actor": staff})
def returns(*, _actor):
    return hug.row(request_card(title="Renew"))

@hug.page("/")
def unrelated(): return hug.heading("isbn")
"#;
const ACTION: &str =
    "def request_book(barcode: str, note: str, *, _actor: str) -> str: raise AssertionError";

fn workspace(app: &str, writer: &str) -> Workspace {
    Workspace::from([
        ("app.py".into(), app.into()),
        ("library.py".into(), writer.into()),
    ])
}

fn proposal(files: &Workspace) -> Result<Proposal, Vec<String>> {
    repair_form_section(files, "app.py", "request_card", "isbn", "barcode")
}

#[test]
fn a_single_literal_edit_preserves_all_callers_and_their_providers() {
    for source in [APP.to_owned(), APP.replace('\n', "\r\n")] {
        let files = workspace(&source, ACTION);
        let plan = proposal(&files).unwrap();
        let expected = source
            .replace("('isbn',", "('barcode',")
            .replace("focus_on_success=\"isbn\"", "focus_on_success=\"barcode\"");
        assert_eq!(plan.files.len(), 1);
        assert_eq!(plan.files["app.py"], expected);
        assert_eq!(files["app.py"], source);
        assert_eq!(
            plan.pages
                .iter()
                .map(|p| p.name.as_str())
                .collect::<Vec<_>>(),
            ["desk", "returns"]
        );
        let review = plan.review.join(" ");
        for fact in [
            "request_card",
            "request_book",
            "library.py",
            "loans.request",
            "/desk",
            "/returns",
            "identify",
            "staff",
            "receives _actor",
            "clear barcode, note",
            "focus barcode",
        ] {
            assert!(review.contains(fact), "{fact}: {review}");
        }
        assert!(!review.contains("Designer:"));
        let revised = workspace(&expected, ACTION);
        let catalog = control_section_catalog(Path::new("app.py"), &expected, &revised).unwrap();
        assert_eq!(catalog.forms[0].section.uses.len(), 2);
        assert!(proposal(&revised).is_err());
    }
}

#[test]
fn review_mixed_access_and_single_options() {
    let app = APP
        .replace("provide={\"_actor\": staff}", "")
        .replace("def returns(*, _actor)", "def returns()");
    let writer = ACTION.replace(", *, _actor: str", "");
    for source in [
        app.replace("focus_on_success=\"isbn\"", "focus_on_success=\"note\"")
            .replace("('isbn', \"note\")", "['isbn']"),
        app.replace("('isbn', \"note\")", "['note']"),
    ] {
        let plan = proposal(&workspace(&source, &writer)).unwrap();
        let review = plan.review.join(" ");
        for text in ["no provider", "identify", "does not receive _actor"] {
            assert!(review.contains(text), "{review}");
        }
        assert_eq!(plan.files["app.py"].matches("barcode").count(), 1);
        assert!(proposal(&workspace(&source, ACTION)).is_err());
    }
}

#[test]
fn never_patch_a_live_name_or_partial_repair() {
    for action in [
        ACTION.replace("barcode: str", "barcode: str, isbn: str"),
        ACTION.replace("barcode", "different"),
        ACTION.replace("_actor", "_private"),
        ACTION.replace("barcode: str", "barcode: object"),
        ACTION.replace("barcode: str", "barcode: str = unknown()"),
        format!("@wrapped\n{ACTION}"),
    ] {
        let err = proposal(&workspace(APP, &action)).unwrap_err().join(" ");
        assert!(!err.contains("_private"));
        assert!(!err.contains("unknown()"));
    }
    for source in [
        APP.replace("('isbn', \"note\")", "['isbn', 'barcode']"),
        APP.replace("('isbn', \"note\")", "['isbn', 'other']"),
        APP.replace("('isbn', \"note\")", "['isbn', 'isbn']"),
        APP.replace("('isbn', \"note\")", "fields()"),
        APP.replace("('isbn', \"note\")", "['is' 'bn']"),
        APP.replace("('isbn', \"note\")", "['_private', 'isbn']"),
        APP.replace("focus_on_success=\"isbn\"", "focus_on_success=dynamic()"),
        APP.replace(
            "request_card(title=\"Renew\")",
            "request_card(title=variable)",
        ),
        APP.replace(
            "request_card(title=\"Renew\")",
            "wrapper(request_card(title=\"Renew\"))",
        ),
        APP.replace(
            "def returns(*, _actor):",
            "def returns(*, _actor):\n    if may_act(): return hug.text('No')",
        ),
        APP.replace("key=\"request\"", "key=dynamic()"),
        APP.replace(
            "provide={\"_actor\": staff}",
            "provide=configuration('private-canary')",
        ),
        format!("{APP}\ncopy = request_card\n"),
    ] {
        let err = proposal(&workspace(&source, ACTION)).unwrap_err().join(" ");
        assert!(!err.contains("_private"));
        assert!(!err.contains("private-canary"));
    }
}

#[test]
fn authority_requires_all_references() {
    let mut files = workspace(APP, ACTION);
    files.insert("library.pyd".into(), String::new());
    assert!(proposal(&files).is_err());
    files.remove("library.pyd");
    for (old, new) in [
        ("_actor", "barcode"),
        ("isbn", "_actor"),
        ("isbn", "isbn"),
        ("isbn", "barcode')"),
    ] {
        assert!(repair_form_section(&files, "app.py", "request_card", old, new).is_err());
    }
    for use_case in [
        "from app import request_card as helper",
        "from app import *",
        "import app\napp.request_card(title='Another')",
        "import app\ngetattr(app, 'request_card')",
        "import app\ngetattr(app, dynamic())",
        "def broken(",
    ] {
        files.insert("other.py".into(), use_case.into());
        assert!(proposal(&files).is_err(), "{use_case}");
    }
}

#[test]
fn local_writer_in_the_shared_form_guide_keeps_storage_and_reader_untouched() {
    let guide = include_str!("../../../docs/form-sections.md").replace("\r\n", "\n");
    let example = guide
        .split_once("```python\n")
        .unwrap()
        .1
        .split_once("\n```")
        .unwrap()
        .0;
    let renamed = example
        .replace("item: str, note: str", "item: str, message: str")
        .replace("\"note\": note", "\"note\": message");
    let files = Workspace::from([("app.py".into(), renamed.clone())]);
    let plan = repair_form_section(&files, "app.py", "note_form", "note", "message").unwrap();
    let expected = renamed
        .replace(
            "clear_on_success=[\"note\"]",
            "clear_on_success=[\"message\"]",
        )
        .replace("focus_on_success=\"note\"", "focus_on_success=\"message\"");
    assert_eq!(plan.files["app.py"], expected);
    let review = plan.review.join(" ");
    for fact in [
        "desk.note",
        "returns.note",
        "save_note",
        "identify",
        "clear message",
        "focus message",
    ] {
        assert!(review.contains(fact), "{review}");
    }
    assert!(!review.contains("Demo Ada"));
    assert!(!review.contains("notes.jsonl"));
}
