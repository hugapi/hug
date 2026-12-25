use hug_author::{set_table_filters, set_table_options, Target, Workspace};

const BOOKS: &str = r#"import hug
from typing import Literal

def books(*, category: Literal["all", "<books & more>"] = "<books & more>",
          binding: Literal["soft", "hard"] = "soft",
          region: Literal["west", "east"] = "west",
          token: Literal["canary"] = "canary"):
    raise RuntimeError("never read")

@hug.page("/")
def library():
    return hug.table(books, columns=["title"], page_size=5)
"#;

fn app(source: &str) -> Workspace {
    Workspace::from([("app.py".into(), source.into())])
}

#[test]
fn choose_reorder_clear_and_preview_only_verified_selections() {
    let files = app(BOOKS);
    let choose = |files: &Workspace, filters: &[String]| {
        set_table_filters(files, "app.py", "library", &[], filters, None)
    };
    let first = choose(&files, &["binding".into(), "category".into()]).unwrap();
    assert_eq!(
        first.files["app.py"],
        BOOKS.replace(
            "page_size=5",
            r#"page_size=5, filters=["binding", "category"]"#
        )
    );
    let table = &first.pages[0].root;
    assert_eq!(
        table
            .selected_filters()
            .map(|f| f.name.as_str())
            .collect::<Vec<_>>(),
        ["binding", "category"]
    );
    let summary = first.review.join(" ");
    assert!(
        summary.contains("binding, category")
            && summary.contains("URL")
            && summary.contains("defaults")
    );
    let preview = hug_render::preview::page(&first.pages[0]);
    assert!(preview.contains(
        "<li>Binding<span>soft</span></li><li>Category<span>&lt;books &amp; more&gt;</span></li>"
    ));
    for hidden in ["canary", "west", "region", "<books", "never read"] {
        assert!(!summary.contains(hidden));
        assert!(!preview.contains(hidden));
    }
    for forbidden in [
        "<select",
        "<form",
        "<button",
        "<input",
        "<script",
        "filter.books.",
        "action=",
    ] {
        assert!(!preview.contains(forbidden), "{forbidden}");
    }
    let reorder = choose(&first.files, &["category".into(), "binding".into()]).unwrap();
    assert_eq!(
        reorder.pages[0].root.properties["filters"].value,
        "category, binding"
    );
    let options = set_table_options(
        &reorder.files,
        "app.py",
        "library",
        &[],
        &["title".into()],
        10,
        None,
        None,
    )
    .unwrap();
    assert_eq!(
        options.files["app.py"],
        reorder.files["app.py"].replace("page_size=5", "page_size=10")
    );
    let removed = choose(&reorder.files, &[]).unwrap();
    assert_eq!(removed.files, files);
    assert!(removed.pages[0].root.selected_filters().next().is_none());
    assert!(removed.review[0].contains("saved links"));
    assert!(!hug_render::preview::page(&removed.pages[0]).contains("soft"));
}

#[test]
fn edits_only_one_bound_placement_and_keeps_links_and_comments() {
    let files = app(&BOOKS
        .replace("@hug.page", "def save(title: str): pass\n@hug.page")
        .replace(
            "    return hug.table(books, columns=[\"title\"], page_size=5)",
            r#"    editor = hug.form(save)
    first = hug.table(
        books, key="one",
        filters=("binding",),  # 📚
        refresh_on=editor.success,
    )
    second = hug.table(books, key="two", filters=["binding"])
    return hug.row(editor, hug.column(first, second))"#,
        )
        .replace('\n', "\r\n"));
    let edit = set_table_filters(
        &files,
        "app.py",
        "library",
        &[1, 0],
        &["category".into()],
        None,
    )
    .unwrap();
    assert_eq!(
        edit.files["app.py"],
        files["app.py"].replace(r#"("binding",)"#, r#"["category"]"#)
    );
    let table = &edit.pages[0].root.children[1].children[0];
    assert_eq!(table.properties["refresh_on"].value, "editor.success");
    let span = table.properties["filters"].span;
    assert_eq!(
        &edit.files["app.py"][span.start..span.end],
        r#"["category"]"#
    );
}

#[test]
fn protected_table_requires_matching_provider() {
    let source = BOOKS
        .replace(
            "def books(*,",
            "def member(request) -> str: return 'Ada'\ndef books(*, _actor,",
        )
        .replace(
            "@hug.page(\"/\")\ndef library()",
            "@hug.page(\"/\", provide={'_actor': member})\ndef library(*, _actor)",
        );
    let files = app(&source);
    let edit = |actor| {
        set_table_filters(
            &files,
            "app.py",
            "library",
            &[],
            &["category".into()],
            actor,
        )
    };
    let member = Target {
        path: "app.py".into(),
        name: "member".into(),
    };
    let wrong = Target {
        path: "other.py".into(),
        name: "member".into(),
    };
    assert!(edit(None).is_err());
    assert!(edit(Some(&wrong)).is_err());
    let proposal = edit(Some(&member)).unwrap();
    assert_eq!(
        proposal.files["app.py"],
        source.replace("page_size=5", r#"page_size=5, filters=["category"]"#)
    );
}

#[test]
fn no_guesses_on_invalid_choices_stale_sources_or_comments() {
    let files = app(BOOKS);
    for invalid in [
        vec![],
        vec!["token"],
        vec!["unknown"],
        vec!["cursor"],
        vec!["category", "category"],
        vec!["_actor"],
    ] {
        let filters = invalid.into_iter().map(String::from).collect::<Vec<_>>();
        let error = set_table_filters(&files, "app.py", "library", &[], &filters, None)
            .unwrap_err()
            .join(" ");
        assert!(!error.contains("canary"));
    }
    for source in [
        BOOKS.replace("page_size=5", "filters=choose()"),
        BOOKS.replace("page_size=5", "filters=['binding', # keep\n    ]"),
        BOOKS.replace("category:", "renamed:"),
        BOOKS.replace("page_size=5", "filters=['category']"),
    ] {
        assert!(set_table_filters(
            &app(&source),
            "app.py",
            "library",
            &[],
            &["category".into()],
            None
        )
        .is_err());
    }
}

#[test]
fn rechecks_the_imported_reader_before_changing_the_page() {
    let mut files = app("import hug\nfrom catalog import books\n@hug.page('/')\ndef home():\n    return hug.table(books)\n");
    let catalog = BOOKS.split_once("@hug.page").unwrap().0;
    files.insert("catalog.py".into(), catalog.into());
    let choose = |workspace: &Workspace| {
        set_table_filters(workspace, "app.py", "home", &[], &["category".into()], None)
    };
    let proposal = choose(&files).unwrap();
    assert_eq!(proposal.files.len(), 1);
    assert_eq!(
        proposal.files["app.py"],
        files["app.py"].replace("table(books)", r#"table(books, filters=["category"])"#)
    );
    files.insert(
        "catalog.py".into(),
        catalog.replace("category:", "renamed:"),
    );
    assert!(choose(&files).is_err());
}
