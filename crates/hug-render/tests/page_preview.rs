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
    assert!(form.contains("Form · Create Post</p>"));
    assert!(form.contains(r#"<span class="submit-caption">Create Post</span>"#));
    assert!(!form.contains("<h2>"));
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
    assert!(html.contains("Form · Send</p>"));
    assert!(!html.contains("<h2>Send"));
    assert!(html.contains(r#"</ul><span class="submit-caption">Send &lt;now&gt;</span>"#));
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

#[test]
fn preview_shares_live_settings_without_link_targets_or_scripts() {
    use hug_render::{components, preview, Site};
    let pages = pages_from_text(
        Path::new("app.py"),
        "import hug\n@hug.page('/')\ndef home():\n    return hug.heading('Hello')\n",
    )
    .unwrap();
    let layout = &pages[0];
    let mut site = Site {
        accent: Some("#245c90".into()),
        font: Some("serif-headings".into()),
        spacing: Some("spacious".into()),
        ..Site::default()
    };
    let bare = preview::page_with_site(layout, &site).unwrap();
    assert!(bare.contains("#245c90"));
    assert!(!bare.contains("<nav"));
    site.navigation = vec![
        ("<Home>".into(), "/".into()),
        ("Private".into(), "/guarded".into()),
    ];
    let inert = preview::page_with_site(layout, &site).unwrap();
    let prepared = site.clone().prepare().unwrap();
    let live = components::page_with_site("Hello", "/", "", "nonce", Some(&prepared));
    for fragment in [
        "#245c90",
        "font-family:ui-serif",
        "gap:2rem",
        "&lt;Home&gt;",
        r#"aria-current="page""#,
    ] {
        assert!(
            inert.contains(fragment) && live.contains(fragment),
            "{fragment}"
        );
    }
    assert!(live.contains("href=\"/guarded\""));
    for fragment in ["href=", "/guarded", "<script", "<Home>", "<form", "url("] {
        assert!(!inert.contains(fragment), "{fragment}");
    }
    for accent in [
        "#fff",
        "#ffffff",
        "#777777",
        "red",
        "#123456</style>",
        "#१२",
    ] {
        site.accent = Some(accent.into());
        assert!(preview::page_with_site(layout, &site).is_err());
        assert!(site.clone().prepare().is_err());
    }
}

#[test]
fn section_preview_expands_only_the_verified_reference_without_child_edit_addresses() {
    use hug_render::{preview, Site};
    let source = r#"import hug

def colophon():
    return hug.column(hug.heading("Mika's work"), hug.text("Print <script> & type"))

@hug.page("/")
def home():
    return hug.column(hug.text("Intro"), colophon())

@hug.page("/archive")
def archive():
    return hug.row(colophon(), hug.text("Earlier work"))
"#;
    let mut catalog =
        hug_source::section_catalog(Path::new("app.py"), source, &Default::default()).unwrap();
    let site = Site {
        font: Some("serif-headings".into()),
        ..Site::default()
    };
    assert_eq!(catalog.sections[0].uses.len(), 2);
    for layout in &catalog.pages {
        let html = preview::page_with_sections(layout, &site, &catalog.sections).unwrap();
        assert_eq!(
            html,
            preview::page_from_catalog(&catalog, &site, &layout.name, None).unwrap()
        );
        assert!(html.contains(r#"data-hug-section="colophon""#));
        assert!(html.contains("Print &lt;script&gt; &amp; type"));
        assert_eq!(html.matches("data-hug-node=").count(), 3);
        assert!(!html.contains("<script"));
        assert!(!html.contains("Read-only section"));
        assert!(html.contains("ui-serif"));
    }
    let layout = &catalog.pages[0];
    let duplicate = catalog.sections[0].clone();
    catalog.sections.push(duplicate);
    assert!(preview::page_with_sections(layout, &site, &catalog.sections).is_err());
    catalog.sections.pop();
    catalog.sections[0].uses[0].call.end += 1;
    assert!(preview::page_with_sections(layout, &site, &catalog.sections).is_err());
}

#[test]
fn reject_opaque_calls_and_bound_repeated_escaped_output() {
    use hug_render::{preview, Site};
    let source=format!("import hug\ndef banner(): return hug.text('{}')\n@hug.page('/')\ndef home(): return hug.column({})\n","<".repeat(65536),"banner(),".repeat(65));
    let path = Path::new("app.py");
    let catalog = hug_source::section_catalog(path, &source, &Default::default()).unwrap();
    let site = Site::default();
    let msg = preview::page_from_catalog(&catalog, &site, "home", None).unwrap_err();
    assert!(msg.contains("16 MiB"));
    let opaque = pages_from_text(path, &source.replace("banner(),", "danger(),")).unwrap();
    let msg = preview::page_with_sections(&opaque[0], &site, &catalog.sections).unwrap_err();
    assert!(msg.contains("Reinspect"));
}

#[test]
fn shared_arguments_are_local_escaped_and_opaque_to_child_edits() {
    use hug_render::{preview, Site};
    let source = r#"import hug

def banner(*, title: str, body: str):
    """Developer-only instructions"""
    return hug.column(hug.heading(title), hug.row(hug.text(body), hug.text("Fixed")))

@hug.page("/")
def home():
    return hug.column(
        banner(body="A <script> & B", title="North <desk>"),
        banner(title="South", body="Library"),
    )
"#;
    let path = Path::new("app.py");
    let catalog = hug_source::section_catalog(path, source, &Default::default()).unwrap();
    let site = Site::default();
    let html = preview::page_from_catalog(&catalog, &site, "home", None).unwrap();
    assert!(html.contains("<title>Preview · North &lt;desk&gt;</title>"));
    assert!(html.contains("<h1>North &lt;desk&gt;</h1>"));
    assert!(html.contains("<h1>South</h1>"));
    assert!(html.contains("<p>A &lt;script&gt; &amp; B</p><p>Fixed</p>"));
    assert!(html.contains("<p>Library</p><p>Fixed</p>"));
    assert_eq!(html.matches("data-hug-node=").count(), 3);
    assert_eq!(html.matches("data-hug-section=").count(), 2);
    for private in ["Developer-only", "<script", "arg.body", "arg.title"] {
        assert!(!html.contains(private));
    }
    let old = &catalog.sections;
    for change in [
        // Same span, different value.
        source.replace("Library", "Reading"),
        // Same value and outer call span, different argument span.
        source.replace("title=\"South\", body=", "title= \"South\",body="),
    ] {
        let updated = hug_source::section_catalog(path, &change, &Default::default()).unwrap();
        let message = preview::page_with_sections(&updated.pages[0], &site, old).unwrap_err();
        assert!(message.contains("Reinspect"));
    }
    let mut stale = catalog.clone();
    stale.sections[0].uses[0].arguments.remove("body");
    assert!(preview::page_from_catalog(&stale, &site, "home", None).is_err());
}

#[test]
fn one_section_repeating_one_argument_obeys_the_escaped_size_budget() {
    use hug_render::{preview, Site};
    let source = format!(
        "import hug\ndef note(*, body: str): return hug.column({})\n@hug.page('/')\ndef home(): return hug.row(note(body='{}'))\n",
        "hug.text(body),".repeat(65), "<".repeat(65536)
    );
    let catalog =
        hug_source::section_catalog(Path::new("app.py"), &source, &Default::default()).unwrap();
    let message = preview::page_from_catalog(&catalog, &Site::default(), "home", None).unwrap_err();
    assert!(message.contains("16 MiB"));
}

#[test]
fn page_link_preview_shows_only_escaped_label() {
    let html = render(
        r#"import hug

@hug.page("/")
def home():
    return hug.column(hug.link("Books & <tools>", "/private-review"))
"#,
    );
    assert!(html.contains("Books &amp; &lt;tools&gt;"));
    assert!(!html.contains("/private-review"));
    let invalid = hug_render::components::link("Open", "//outside");
    assert!(!invalid.contains("href"));
}

#[test]
fn image_placeholder_never_loads_the_asset() {
    let html = render(
        r#"import hug
hug.assets("/assets", directory="public")

@hug.page("/")
def home():
    return hug.row(hug.image("/assets/desk.png", alt="Books & <tools>"), hug.image("/assets/mark.png", alt=""))
"#,
    );
    assert!(html.contains("Books &amp; &lt;tools&gt;"));
    assert!(html.contains("Decorative image"));
    assert!(!html.contains("<img"));
    assert!(!html.contains("/assets/"));
    let image = hug_render::components::image;
    assert!(image("/assets/desk.PNG", "A < B")
        .unwrap()
        .contains("A &lt; B"));
    for path in [
        "//host/img.png",
        "/assets/.private.png",
        "/assets/../x.jpg",
        "/assets/x.svg",
        "/assets/a%20b.png",
        "/assets/dir./x.png",
        "/assets/x.gif?test",
        "/assets/{item}/x.gif",
    ] {
        assert!(image(path, "").is_none(), "{path}");
    }
}

#[test]
fn table_section_preview_matches_guard_and_uses_no_live_reader() {
    let source = r#"import hug

def identify(request) -> str: raise PermissionError
def shelf(*, _actor): raise AssertionError("hidden-marker")

def inventory(*, title: str):
    return hug.column(hug.heading(title, level=2), hug.table(shelf, key="stock", columns=["tool"]))

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.row(inventory(title="Books & <tools>"))
"#;
    let mut catalog =
        hug_source::table_section_catalog(Path::new("app.py"), source, &Default::default())
            .unwrap();
    let site = hug_render::Site::default();
    let preview = hug_render::preview::page_from_table_catalog;
    assert!(preview(&catalog, &site, "desk", None).is_err());
    let actor = catalog.guarded[0].actor.clone();
    let html = preview(&catalog, &site, "desk", Some(&actor)).unwrap();
    assert!(html.contains("Books &amp; &lt;tools&gt;"));
    assert!(html.contains("No live rows"));
    for text in [
        "hidden-marker",
        "<script",
        "<form",
        "href=",
        "data-hug-table",
        "_actor",
    ] {
        assert!(!html.contains(text), "{text}");
    }
    catalog.tables[0].section.uses[0].call.end += 1;
    assert!(preview(&catalog, &site, "desk", Some(&actor)).is_err());
}

#[test]
fn reviewed_destructive_intent_survives_inert_rendering() {
    let html = render(
        r#"
import hug
def remove(number: int): pass
@hug.page("/")
def home(): return hug.form(remove, button="Remove <draft>", destructive=True)
"#,
    );
    assert!(html.contains("Destructive action"));
    assert!(html.contains("Remove &lt;draft&gt;"));
    assert!(!html.contains("<form"));
}
