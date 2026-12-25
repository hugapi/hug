#![cfg(feature = "preview")]
use hug_render::{preview, Presentation};
use std::fs;

#[test]
fn literal_aliases_share_the_inline_choices_renderer() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path().join("tools.py");
    let source = r#"from typing import Literal
Tool = Literal["Bike pump", "Fruit picker", "<Tile & cutter>"]
def lend(tool: Tool, slip: int): raise RuntimeError
"#;
    let html = |text: &str| {
        fs::write(&path, text).unwrap();
        let symbol = hug_source::resolve(root.path(), "lend").unwrap();
        preview::render(&symbol, &Presentation::default())
    };
    let preview = html(source).unwrap();
    assert!(preview.contains("<select"));
    assert!(preview.contains("&lt;Tile &amp; cutter&gt;"));
    assert!(preview.contains("disabled"));
    assert!(!preview.contains("<form"));
    assert_eq!(
        preview,
        html(&source.replace(
            "tool: Tool",
            r#"tool: Literal["Bike pump", "Fruit picker", "<Tile & cutter>"]"#
        ))
        .unwrap()
    );
    let error = html(&format!("{source}Tool = other")).unwrap_err();
    assert!(error.contains("tool: control unresolved"));
    assert!(!error.contains("Bike pump"));
}
