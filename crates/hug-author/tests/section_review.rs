//! Verify a saved read stays explicit across authoring, source changes and preview.
use hug_author::{
    copy_component, duplicate_page, insert_section_with_args, insert_table_section,
    set_table_section_argument, Site, Target, Workspace,
};
use hug_render::preview::page_from_table_catalog;
use hug_source::table_section_catalog;
use std::{collections::BTreeMap, path::Path};

const APP: &str = r#"import hug
from accounts import identify
from stockroom import list_items

def inventory(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.table(list_items, key="stock", columns=["area, zone", "category"], filters=["category"]),
    )

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.row(
        hug.column(hug.text("Ready"), key="desk"),  # keep
        hug.column(hug.table(list_items, key="stock", columns=["category"]), key="lobby"),
    )
"#;
const READER: &str = r#"from typing import Literal
def list_items(*, _actor, category: Literal["Books","All"]="All", cursor=None, limit=10):
    raise AssertionError("private-row-marker")
"#;
fn workspace() -> Workspace {
    Workspace::from([
        ("app.py".into(), APP.into()),
        ("stockroom.py".into(), READER.into()),
        (
            "accounts.py".into(),
            "def identify(request) -> str: raise PermissionError('private-account-marker')\n"
                .into(),
        ),
    ])
}
fn actor() -> Target {
    Target {
        path: "accounts.py".into(),
        name: "identify".into(),
    }
}
fn args(title: &str) -> BTreeMap<String, String> {
    BTreeMap::from([("title".into(), title.into())])
}
fn add(files: &Workspace) -> Result<hug_author::Proposal, Vec<String>> {
    insert_table_section(
        files,
        "app.py",
        "desk",
        &[0],
        1,
        "inventory",
        &args("A & B"),
        Some(&actor()),
    )
}
fn edit(files: &Workspace, title: &str) -> Result<hug_author::Proposal, Vec<String>> {
    set_table_section_argument(
        files,
        "app.py",
        "desk",
        &[0, 1],
        "title",
        title,
        Some(&actor()),
    )
}

#[test]
fn review_distinguishes_nested_read_from_same_reader_and_key_elsewhere() {
    let mut files = workspace();
    let created = add(&files).unwrap();
    files.extend(created.files);
    let renamed = edit(&files, "Returns").unwrap();
    for effects in [created.review, renamed.review] {
        let review = effects.join("\n");
        for fact in [
            "desk.stock",
            r#"["area, zone","category"]"#,
            r#"category = "All""#,
            "list_items",
            "stockroom.py",
            "identify",
            "accounts.py",
            "_actor",
        ] {
            assert!(review.contains(fact), "Missing {fact} in {review}");
        }
        assert!(!review.contains("lobby.stock"));
    }
    assert_eq!(renamed.files.len(), 1);
    assert_eq!(
        renamed.files["app.py"],
        files["app.py"].replace("title=\"A & B\"", "title=\"Returns\"")
    );
    assert!(renamed.files["app.py"].contains("# keep"));
}

#[test]
fn display_and_generic_copy_cannot_activate_a_reader() {
    let mut files = workspace();
    let actor = actor();
    assert!(insert_section_with_args(
        &files,
        "app.py",
        "desk",
        &[0],
        1,
        "inventory",
        &args("A & B"),
        Some(&actor)
    )
    .is_err());
    files.extend(add(&files).unwrap().files);
    // Duplicate helper calls are refused even under a separate namespace.
    assert!(insert_table_section(
        &files,
        "app.py",
        "desk",
        &[],
        2,
        "inventory",
        &args("Again"),
        Some(&actor)
    )
    .is_err());
    assert!(copy_component(&files, "app.py", "desk", &[0], &[], 2, Some(&actor)).is_err());
    assert!(duplicate_page(&files, "app.py", "desk", "other", "/other").is_err());
}

#[test]
fn title_edits_revalidate_the_exact_provider_and_reader_after_sibling_changes() {
    let mut files = workspace();
    files.extend(add(&files).unwrap().files);
    for replacement in [
        READER.replace("_actor,", "_actor, region,"),
        READER.replace("_actor,", "_actor=None,"),
        READER.replace("Literal[\"Books\",\"All\"]", "str"),
        READER.replace("=\"All\"", "=\"Other\""),
    ] {
        let mut changed = files.clone();
        changed.insert("stockroom.py".into(), replacement);
        assert!(edit(&changed, "New").is_err());
    }
    let mut stale = files.clone();
    stale.insert("Stockroom.py".into(), READER.into());
    assert!(edit(&stale, "New").is_err());
    let account = files["accounts.py"].clone();
    files.insert("visitors.py".into(), account);
    let source = files["app.py"].replace("from accounts", "from visitors");
    files.insert("app.py".into(), source);
    assert!(edit(&files, "New").is_err());
    let catalog = table_section_catalog(Path::new("app.py"), &files["app.py"], &files).unwrap();
    assert_eq!(catalog.guarded[0].actor.path, "visitors.py");
}

#[test]
fn preview_escapes_the_selected_title_and_shows_only_the_public_filter_default() {
    let mut files = workspace();
    files.extend(add(&files).unwrap().files);
    let title = "A & <Tools> 📚";
    files.extend(edit(&files, title).unwrap().files);
    let catalog = table_section_catalog(Path::new("app.py"), &files["app.py"], &files).unwrap();
    let guarded = &catalog.guarded[0];
    assert_eq!(
        guarded
            .controls
            .iter()
            .map(|c| c.node.as_slice())
            .collect::<Vec<_>>(),
        [&[0, 1, 1][..], &[1, 0][..]]
    );
    let preview = |actor| page_from_table_catalog(&catalog, &Site::default(), "desk", actor);
    let mut wrong = guarded.actor.clone();
    wrong.path = "other.py".into();
    assert!(preview(Some(&wrong)).is_err());
    assert!(preview(None).is_err());
    let html = preview(Some(&guarded.actor)).unwrap();
    assert!(html.contains("A &amp; &lt;Tools&gt; 📚"));
    assert_eq!(html.matches("No live rows.").count(), 2);
    assert!(html.contains("<span>All</span>"));
    for marker in [
        "Books",
        "private-row-marker",
        "private-account-marker",
        "<script",
        "<form",
        "href=",
        "data-hug-table",
        "_actor",
    ] {
        assert!(!html.contains(marker), "{marker}");
    }
}
