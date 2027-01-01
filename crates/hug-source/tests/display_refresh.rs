use hug_source::pages_from_text;
use std::path::Path;

#[test]
fn inspect_public_links_without_traversing_readers() {
    let app = r#"from hug import ui
raise RuntimeError("never import")
@ui.page("/", state=dict)
def main(state):
    return ui.column(
        ui.button("Buy", order, "private", key="buy"),
        ui.display("Waiting", key="total", refresh_on=("buy", "refresh"), read=secret()),
        ui.display("Waiting", key="list", refresh_on=private(), read=secret()),
    )
"#;
    let page = pages_from_text(Path::new("app.py"), app).unwrap().remove(0);
    let displays = &page.root.children;
    assert_eq!(displays[1].kind, "opaque");
    assert_eq!(displays[1].properties["key"].value, "total");
    assert_eq!(
        displays[1].properties["refresh_on"].value,
        r#"["buy","refresh"]"#
    );
    assert!(displays[2].properties.is_empty());
    let outline = serde_json::to_string(&page).unwrap();
    assert!(!outline.contains("secret") && !outline.contains("private"));
}
