use hug_source::{numeric_page_path, numeric_pages_from_text, pages_from_text};
use std::path::Path;

const SOURCE: &str = "import hug\n@hug.page('/books/{book_id}')\ndef details(book_id: int):\n    return hug.column(hug.heading('Book details'), hug.text(str(book_id)))\n";

#[test]
fn separate_evidence_keeps_dynamic_values_opaque() {
    let file = Path::new("books.py");
    let pages = numeric_pages_from_text(file, SOURCE).unwrap();
    assert_eq!(pages.len(), 1);
    let p = &pages[0];
    assert_eq!(p.parameter, "book_id");
    assert_eq!(p.layout.route.as_deref(), Some("/books/{book_id}"));
    assert_eq!(p.layout.root.children[0].kind, "heading");
    assert_eq!(p.layout.root.children[1].kind, "opaque");
    assert_eq!(
        pages_from_text(file, SOURCE).unwrap()[0].root.kind,
        "opaque"
    );
    for text in [
        SOURCE.replace("int)", "int=1)"),
        SOURCE.replace("int)", "str)"),
        SOURCE.replace("book_id:", "other:"),
        SOURCE.replace("}')", "}', provide=actors)"),
        SOURCE.replace("}')", "}', template='index')"),
        SOURCE.replace("def details", "@wrapped\ndef details"),
        SOURCE.replace("def details", "async def details"),
        SOURCE.replace("def details", "def _details"),
        SOURCE.replace("/books/", "/{type}/"),
        SOURCE.replace("}')", "}/edit')"),
        SOURCE.replace("import hug", "import hug\nint = str"),
    ] {
        assert!(
            numeric_pages_from_text(file, &text).unwrap().is_empty(),
            "{text}"
        );
    }
}

#[test]
fn single_canonical_final_id() {
    for value in ["0", "7", "2147483647"] {
        assert_eq!(
            numeric_page_path("/books/{id}", "id", value).unwrap(),
            format!("/books/{value}")
        );
    }
    for bad in [
        "",
        "07",
        " 7",
        "7 ",
        "+7",
        "-0",
        "-1",
        "７",
        "2147483648",
        "7/8",
        "7?x",
        "7#x",
    ] {
        assert!(numeric_page_path("/books/{id}", "id", bad).is_err());
    }
    assert!(numeric_page_path("/books/{id}", "other", "1").is_err());
    assert!(numeric_page_path("/books/{id}/edit", "id", "1").is_err());
}
