use hug_render::{
    load_presentation,
    website::{describe, plan},
    Site,
};
use std::fs;

const STYLE: &str = "h1 { color: #245c90; font-family: serif; }\n.row { gap: 2rem }";

#[test]
fn review_has_no_loads_and_updates_only_a_single_css_value() {
    let before = "# owned by author\r\n[calculate]\r\nbutton = 'Estimate' # stay\r\n";
    let draft = plan(before, Some(STYLE)).unwrap();
    assert!(draft.starts_with(before));
    assert!(!draft.replace("\r\n", "").contains('\n'));
    let review = describe(&draft).unwrap().unwrap();
    assert_eq!(review.version, 1);
    assert_eq!(review.scope, ".hug.composed main");
    assert_eq!(review.css, STYLE);
    assert_eq!(review.selectors, ["h1", ".row"]);
    assert!(review.resources.is_empty());
    assert_eq!(plan(&draft, Some(STYLE)).unwrap(), draft);
    assert_eq!(plan(&draft, None).unwrap(), before);
    let custom = "[_html] # first\ncss = 'h1 {color: #123456}' # keep\n# theme\nversion = 1\n[tool]\nbutton = 'Save'\n";
    let revised = plan(custom, Some(STYLE)).unwrap();
    assert_eq!(
        revised,
        custom.replace("'h1 {color: #123456}'", &format!("'''{STYLE}'''"))
    );
    assert_eq!(
        plan(&revised, None).unwrap(),
        " # first\n # keep\n# theme\n[tool]\nbutton = 'Save'\n"
    );
}

#[test]
fn no_at_rules_urls_dynamic_values_or_unrestricted_selectors() {
    for css in [
        "@import 'remote.css';",
        "h1 {background: url(https://invalid.example)}",
        "h1 {color: var(--ink)}",
        "h1 {color: #ffffff}",
        "h1 {font-family: evil}",
        "h1 {font-size: 0rem}",
        "h1 {font-size: 3.001rem}",
        "h1 {font-size: 1e0rem}",
        "h1 {font-size: NaNrem}",
        "h1 {color:#123456;color:#123456}",
        "p {color:#123456} p {font-weight:400}",
        ".row {gap:1rem} body {gap:1rem}",
        "h1 {display:none}",
        ".row {gap:1rem !important}",
        "h1 {color:#123456} </style><script>",
        ".page-link:hover {color:#123456}",
        "input {font-weight:700}",
        "h1 {color:#123456} h2",
        "h1 {color:#123456} /* hidden */",
        "h1{c\\6Flor:#123456}",
    ] {
        assert!(plan("", Some(css)).is_err(), "{css}");
    }
    for malformed in [
        "[_html]\nversion=2\ncss='h1{color:#123456}'",
        "[_html]\nversion=1\ncss='h1{color:#123456}'\nsecret='private-canary'",
    ] {
        assert!(!describe(malformed).unwrap_err().contains("private-canary"));
    }
}

#[test]
fn website_does_not_supply_private_or_public_form_settings() {
    let dir = tempfile::tempdir().unwrap();
    let source = dir.path().join("app.py");
    let path = source.with_extension("hug.toml");
    fs::write(
        path,
        plan("[calculate]\nbutton = 'Estimate'\n", Some(STYLE)).unwrap(),
    )
    .unwrap();
    assert_eq!(
        load_presentation(&source, "calculate", &[]).unwrap()["button"],
        "Estimate"
    );
    assert_eq!(
        load_presentation(&source, "_html", &[]).unwrap(),
        serde_json::json!({})
    );
    let prepared = Site::default()
        .prepare()
        .unwrap()
        .with_website(&source)
        .unwrap();
    let live = hug_render::components::page_with_site(
        "Demo",
        "/",
        "<h1>Demo</h1>",
        "local",
        Some(&prepared),
    );
    assert!(live.contains(".hug.composed main h1{color:#245c90;font-family:serif;}"));
}

#[cfg(feature = "preview")]
#[test]
fn inert_preview_and_live_use_identical_scoped_styles() {
    let page = hug_source::pages_from_text(
        std::path::Path::new("app.py"),
        "import hug\nraise AssertionError('no import')\n@hug.page('/')\ndef home(): return hug.heading('Welcome')\n",
    ).unwrap();
    let text = plan("", Some(STYLE)).unwrap();
    let inert =
        hug_render::preview::page_with_website(&page[0], &Site::default(), &[], &text).unwrap();
    assert!(inert.contains(".hug.composed main h1{color:#245c90;font-family:serif;}"));
    assert!(inert.contains("default-src 'none'"));
    assert!(!inert.contains("<script"));
}
