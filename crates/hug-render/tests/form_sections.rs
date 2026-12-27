#![cfg(feature = "preview")]

use hug_render::{preview::page_from_table_catalog as preview, Site};
use hug_source::{control_section_catalog, TableSectionCatalog};
use std::path::Path;

fn example() -> &'static str {
    include_str!("../../../docs/form-sections.md")
        .split_once("```python")
        .unwrap()
        .1
        .split_once("```")
        .unwrap()
        .0
}

fn inspect(source: &str) -> TableSectionCatalog {
    control_section_catalog(Path::new("app.py"), source, &Default::default()).unwrap()
}

#[test]
fn preview_shows_only_this_placement_and_never_activates_the_writer_or_reader() {
    let catalog = inspect(example());
    let site = Site::default();
    assert_eq!(catalog.forms.len(), 1);
    let form = &catalog.forms[0];
    assert_eq!(form.writer.target, "save_note");
    assert!(form.writer.receives_actor);
    assert_eq!(form.section.uses.len(), 2);
    let actor = &catalog.guarded[0].actor;
    for (page, title) in [("desk", "Tools &amp; repairs"), ("returns", "Return notes")] {
        let html = preview(&catalog, &site, page, Some(actor)).unwrap();
        assert!(html.contains(&format!("<h2>{title}</h2>")));
        assert!(html.contains(r#"data-hug-section="note_form""#));
        assert!(html.contains(r#"<span class="submit-caption">Save &amp; continue</span>"#));
        assert!(html.contains("<li>Item</li><li>Note</li>"));
        assert_eq!(html.contains("No live rows."), page == "desk");
        assert_eq!(html.contains("On the shelf"), page == "desk");
        assert_eq!(
            html.contains(r#"data-hug-section="stock_list""#),
            page == "desk"
        );
        for hidden in [
            "<script",
            "<form",
            "<input",
            "<select",
            "<button",
            "<textarea",
            "<a ",
            "href=",
            "action=",
            "data-hug-table",
            "data-hug-form",
            "_actor",
            "Demo Ada",
            "notes.jsonl",
            "Drill",
            "pending review",
        ] {
            assert!(!html.contains(hidden), "{hidden}");
        }
    }
}

#[test]
fn require_the_current_provider_and_matching_use_site() {
    let mut catalog = inspect(example());
    let site = Site::default();
    let actor = catalog.guarded[0].actor.clone();
    assert!(preview(&catalog, &site, "desk", None).is_err());
    let mut wrong = actor.clone();
    wrong.path = "other.py".into();
    assert!(preview(&catalog, &site, "desk", Some(&wrong)).is_err());
    wrong = actor.clone();
    wrong.name = "guest".into();
    assert!(preview(&catalog, &site, "desk", Some(&wrong)).is_err());
    catalog.forms[0]
        .section
        .uses
        .iter_mut()
        .find(|u| u.page == "desk")
        .unwrap()
        .call
        .end += 1;
    assert!(preview(&catalog, &site, "desk", Some(&actor)).is_err());
    assert!(preview(&catalog, &site, "returns", Some(&actor)).is_ok());
}

#[test]
fn form_and_table_keys_share_the_parent_namespace() {
    let source = example().replace("key=\"stock\"", "key=\"note\"");
    let conflicted = inspect(&source);
    let site = Site::default();
    let actor = &conflicted.guarded[0].actor;
    assert!(preview(&conflicted, &site, "desk", Some(actor)).is_err());
    let separate =
        inspect(&source.replace("stock_list(),", "hug.row(stock_list(), key=\"inventory\"),"));
    let html = preview(&separate, &site, "desk", Some(actor)).unwrap();
    assert!(html.contains("Save &amp; continue"));
    assert!(html.contains("No live rows."));
}

#[test]
fn website_preview_expands_guarded_helpers_without_relaxing_style_or_actor_checks() {
    use hug_render::preview::page_from_table_catalog_with_website as render;
    let catalog = inspect(example());
    let site = Site::default();
    let actor = Some(&catalog.guarded[0].actor);
    let style = hug_render::website::plan("", Some("h1 {color: #245c90}")).unwrap();
    let html = render(&catalog, &site, "desk", actor, &style).unwrap();
    assert!(html.contains(".hug.composed main h1{color:#245c90;}"));
    assert!(html.contains("No live rows."));
    assert!(html.contains("Save &amp; continue"));
    assert!(!html.contains("<form"));
    assert!(render(&catalog, &site, "desk", None, &style).is_err());
    assert!(render(&catalog, &site, "desk", actor, "</style>").is_err());
}
