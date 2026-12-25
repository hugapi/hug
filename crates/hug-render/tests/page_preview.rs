#![cfg(feature = "preview")]

use hug_render::preview::page;
use hug_source::pages_from_text;
use std::path::Path;

fn render(source: &str) -> String {
    let pages = pages_from_text(Path::new("app.py"), source).unwrap();
    assert_eq!(pages.len(), 1);
    let html = page(&pages[0]);
    for forbidden in [
        "<script",
        "<form",
        "<input",
        "<textarea",
        "<select",
        "<button",
        "<iframe",
        "src=",
        "href=",
        "url(",
        "_hug_csrf",
        "data-hug-form",
        "data-hug-table",
    ] {
        assert!(!html.contains(forbidden), "{forbidden}");
    }
    assert!(html.contains("form-action 'none'"));
    assert!(html.contains("Preview only."));
    assert!(html.contains("No live data."));
    assert!(!html.contains("<svg"));
    assert!(!html.contains(" · hug</title>"));
    assert!(html.find("</main>").unwrap() < html.find("Preview only.").unwrap());
    html
}

#[test]
fn real_board_uses_only_public_labels_and_child_indices() {
    let html = render(include_str!("../../../examples/board/board.py"));
    assert!(html.contains(r#"<div class="column" data-hug-node="0">"#));
    assert!(html.contains(r#"<h1 data-hug-node="0.0">Post board</h1>"#));
    assert!(html.contains("<title>Preview · Post board</title>"));
    assert_eq!(html.matches("<h1").count(), 1);
    assert_eq!(html.matches("data-hug-node=").count(), 4);
    let (form, table) = html.split_once(r#"data-hug-node="0.2""#).unwrap();
    assert!(form.contains(r#"data-hug-node="0.1""#));
    assert!(form.contains("<h2>Create Post</h2>"));
    assert!(form.contains("<li>Email</li><li>Text</li>"));
    assert!(table.contains("<h2>Recent Posts</h2>"));
    assert!(table.contains("<li>Created</li><li>Text</li>"));
    assert!(table.contains("Page size 20"));
    assert!(!table.contains("Email"));
    for value in ["_email", "board.sqlite3", "composer.success", "create_post"] {
        assert!(!html.contains(value));
    }
}

#[test]
fn nested_rows_keep_opaque_positions_and_escape_text() {
    let html = render(
        r#"
import hug
raise RuntimeError("never import")
def send(message: str = "private default", _token: str = "secret"): pass
@hug.page("/never-link")
def home():
    return hug.column(
        hug.heading("Notes & details"),
        hug.row(hug.text("</p><script>unsafe</script>"), dynamic("secret")),
        hug.heading("Mail", level=2),
        hug.form(send, button="Send <now>"),
    )
"#,
    );
    assert!(html.contains("Notes &amp; details"));
    assert!(html.contains(r#"<div class="row" data-hug-node="0.1">"#));
    assert!(html.contains(r#"<p data-hug-node="0.1.0">&lt;/p&gt;&lt;script&gt;"#));
    assert!(html.contains(r#"data-hug-node="0.1.1"><strong>Read-only section"#));
    assert!(html.contains(r#"<h2 data-hug-node="0.2">Mail</h2>"#));
    assert!(html.contains("Send &lt;now&gt;"));
    assert!(html.contains("<li>Message</li>"));
    for value in ["secret", "private default", "_token", "/never-link"] {
        assert!(!html.contains(value));
    }
}

#[test]
fn unknown_page_keeps_a_readable_title_without_source_or_controls() {
    let html = render(
        r#"
@hug.page("/")
def custom_page():
    return unknown("secret")
"#,
    );
    assert!(html.contains("<h1>Custom Page</h1>"));
    assert!(html.contains("Read-only section"));
    assert!(html.contains(r#"data-hug-node="0""#));
    assert!(!html.contains("secret"));
}

#[test]
fn explicit_title_is_escaped_and_keeps_the_heading() {
    let html = render(
        r#"import hug
@hug.page("/", title="Short <title>")
def home():
    return hug.heading("Long title")
"#,
    );
    assert!(html.contains("<title>Preview · Short &lt;title&gt;</title>"));
    assert!(html.contains(">Long title</h1>"));
}
