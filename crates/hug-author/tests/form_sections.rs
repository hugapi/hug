use hug_author::{insert_form_section, set_form_section_argument, Target, Workspace};
use hug_source::{control_section_catalog, table_section_catalog};
use std::{collections::BTreeMap, path::Path};

const APP: &str = r#"import hug
from library import request_book

def identify(request) -> str: raise PermissionError

def request_card(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.form(request_book, key="request", clear_on_success=["isbn"], focus_on_success="isbn"),
    )

@hug.page("/")
def visitors():
    return hug.column(hug.heading("Library"))

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(hug.heading("Desk"), key="loans")  # retain

@hug.page("/returns", provide={"_actor": identify})
def returns(*, _actor):
    return hug.row(request_card(title="Renew"))
"#;

fn actor() -> Target {
    Target {
        path: "app.py".into(),
        name: "identify".into(),
    }
}
const WRITER: &str = "def request_book(isbn: str, *, _actor: str) -> str: raise AssertionError";
fn files(app: &str, writer: &str) -> Workspace {
    Workspace::from([
        ("app.py".into(), app.into()),
        ("library.py".into(), writer.into()),
    ])
}

fn add(
    files: &Workspace,
    page: &str,
    provider: Option<&Target>,
) -> Result<hug_author::Proposal, Vec<String>> {
    insert_form_section(
        files,
        "app.py",
        page,
        &[],
        1,
        "request_card",
        &BTreeMap::from([("title".into(), "Reserve".into())]),
        provider,
    )
}

#[test]
fn title_only_change_preserves_shared_actions_and_scopes() {
    let before = files(APP, WRITER);
    let path = Path::new("app.py");
    assert!(table_section_catalog(path, APP, &before)
        .unwrap()
        .forms
        .is_empty());
    let plan = add(&before, "desk", Some(&actor())).unwrap();
    let expected = APP.replace(
        "), key=\"loans\"",
        "), request_card(title=\"Reserve\"), key=\"loans\"",
    );
    assert_eq!(plan.files["app.py"], expected);
    for fact in [
        "isbn",
        "loans.request",
        "identify",
        "library.py",
        "request_book",
        "_actor",
        "clear isbn",
        "focus isbn",
    ] {
        assert!(plan.review.join(" ").contains(fact), "{fact}");
    }
    let updated = files(&expected, WRITER);
    let catalog = control_section_catalog(path, &expected, &updated).unwrap();
    let form = &catalog.forms[0];
    assert_eq!(form.writer.node, [1]);
    assert!(form.writer.receives_actor);
    assert_eq!(form.section.uses.len(), 2);
    assert_eq!(catalog.guarded[0].controls[0].node, [1, 1]);
    let edit = set_form_section_argument(
        &updated,
        "app.py",
        "desk",
        &[1],
        "title",
        "Ask",
        Some(&actor()),
    )
    .unwrap();
    assert_eq!(edit.files["app.py"], expected.replace("Reserve", "Ask"));
    assert!(add(&updated, "desk", Some(&actor())).is_err());
    assert!(
        set_form_section_argument(&updated, "app.py", "desk", &[1], "title", "Ask", None).is_err()
    );
}

#[test]
fn no_implicit_authority_or_unknown_targets() {
    let f = files(APP, WRITER);
    assert!(add(&f, "visitors", None).is_err());
    let stale = Target {
        name: "other".into(),
        ..actor()
    };
    assert!(add(&f, "desk", Some(&stale)).is_err());
    for writer in [
        WRITER.replace("isbn", "barcode"),
        WRITER.replace("isbn: str", "isbn: object"),
        WRITER.replace("_actor", "_private"),
        format!("@decorated\n{WRITER}"),
        WRITER.replace("isbn: str", "isbn: str = dynamic()"),
    ] {
        assert!(
            add(&files(APP, &writer), "desk", Some(&actor())).is_err(),
            "{writer}"
        );
    }
    for source in [
        APP.replace("key=\"request\", ", ""),
        APP.replace("title, level=2", "compute(title), level=2"),
        APP.replace(
            "hug.heading(\"Desk\")",
            "hug.form(request_book, key=\"request\")",
        ),
    ] {
        assert!(add(&files(&source, WRITER), "desk", Some(&actor())).is_err());
    }
    let public = files(APP, &WRITER.replace(", *, _actor: str", ""));
    let plan = add(&public, "visitors", None).unwrap();
    assert!(plan.review.join(" ").contains("Everyone"));
}
