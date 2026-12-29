use hug_source::{check_text, symbols_from_text};
use std::path::Path;

#[test]
fn nested_loaders_are_not_tools() {
    let path = Path::new("journey.py");
    let code = include_str!("../../../examples/composition/journey.py");
    let symbols = symbols_from_text(path, code).unwrap();
    assert_eq!(symbols.len(), 1);
    let f = &symbols[0];
    assert_eq!(
        f.fields.iter().map(|p| p.name.as_str()).collect::<Vec<_>>(),
        ["from_code", "from_country", "to_code", "to_country"]
    );
    assert_eq!(f.composition.as_ref().unwrap().dependencies.len(), 4);
    assert!(!f.fields[1].required);
    let collision = code.replace("to_", "from_");
    assert!(check_text(path, &collision)
        .iter()
        .any(|d| d.reason.contains("origin") && d.reason.contains("destination")));
}

#[test]
fn route_uses_public_leaf_and_keeps_private_inputs_out_of_review() {
    let code = r#"import hug
def load(article_id: int, *, _actor) -> str: pass
@hug.get("/comments/{article_id}")
@hug.inject(article=load)
def comments(article: str) -> str: pass
"#;
    let path = Path::new("app.py");
    let symbol = symbols_from_text(path, code).unwrap().remove(0);
    assert!(!serde_json::to_string(&symbol).unwrap().contains("_actor"));
    assert!(check_text(path, code).is_empty());
    assert!(check_text(path, &code.replace("{article_id}", "{article}"))
        .iter()
        .any(|d| d.code == "HUG-ROUTE-004"));
}

#[test]
fn unresolved_bindings_never_advertise_the_object() {
    let path = Path::new("app.py");
    for (import, decorator, arg, result) in [
        ("from hug import inject", "inject", "x", " -> str"),
        ("import hug as h", "h.inject", "x", " -> str"),
        ("import hug", "hug.inject", "article", " -> str"),
        ("import hug", "hug.inject", "x", ""),
        ("import hug", "hug.inject", "x", " -> list[str]"),
    ] {
        let code = format!("{import}\ndef load({arg}: int){result}: pass\n@{decorator}(article=load)\ndef comments(article: str): pass\n");
        let symbols = symbols_from_text(path, &code).unwrap();
        assert_eq!(symbols.len(), 1);
        assert!(symbols[0]
            .composition
            .as_ref()
            .unwrap()
            .unresolved
            .is_some());
        assert!(symbols[0].fields.is_empty());
        assert!(!check_text(path, &code).is_empty());
    }
}

#[test]
fn page_controls_and_reset_targets_use_public_leaves() {
    let code = r#"import hug
def load(article_id: int, *, _actor=None) -> str: pass
@hug.inject(article=load)
def save(article: str): pass
@hug.page("/")
def home(): return hug.form(save, focus_on_success="article_id")
"#;
    let path = Path::new("app.py");
    assert!(check_text(path, code).is_empty());
    let pages = hug_source::pages_from_text(path, code).unwrap();
    let fields = pages[0].root.form_fields();
    assert_eq!(fields.len(), 1);
    assert_eq!(fields[0].name, "article_id");
    let spoof = code.replace("\"article_id\"", "\"article\"");
    assert!(check_text(path, &spoof)
        .iter()
        .any(|d| d.code == "HUG-FORM-001"));
}
