use hug_source::{
    adaptive, library, resolve, resolve_local, selected_text, symbols_from_text, Symbol,
};
use std::{fs, path::Path};

fn inspect(source: &str) -> Symbol {
    symbols_from_text(Path::new("file.py"), source)
        .unwrap()
        .remove(0)
}

#[test]
fn explicit_greeting_is_text_without_inventing_a_type_or_automatic_eligibility() {
    let source = "raise RuntimeError('never import')\ndef greeting(name): return 'Hello ' + name";
    let original = inspect(source);
    let projected = selected_text(&original);
    assert_eq!(original.fields[0].control, None);
    assert!(!original.fields[0].is_selected_text());
    assert_eq!(projected.signature, "(name)");
    let name = &projected.fields[0];
    assert!(name.is_selected_text());
    assert!(name.required);
    assert_eq!(name.control, Some("text"));
    assert_eq!(name.annotation, None);
    assert!(name.reason.contains("raw text") && name.reason.contains("unknown"));
    assert!(!name.inferred_from_default);
    assert_eq!(name.validation, None);
    assert!(!projected.example_eligible);
    assert!(adaptive::exclusion(&projected).is_some());
    let data = serde_json::to_value(&projected).unwrap();
    assert!(data["fields"][0]["type"].is_null());
    assert!(data["fields"][0].get("raw_text_eligible").is_none());
    assert_eq!(
        data,
        serde_json::to_value(selected_text(&projected)).unwrap()
    );

    let typed = inspect(&source.replace("name):", "name: str):"));
    assert_eq!(adaptive::exclusion(&typed), None);
    let field = &selected_text(&typed).fields[0];
    assert_eq!(field.annotation.as_deref(), Some("str"));
    assert_eq!(field.control, Some("text"));
    assert!(!field.is_selected_text());
}

#[test]
fn distinguish_opaque_annotation_from_absence_and_preserve_sibling_contracts() {
    let symbol=inspect("def greeting(first, /, other: unknown(), times: int = 1, *, last, title=compute(), middle=None, suffix='ok'): pass");
    let selected = selected_text(&symbol);
    let chosen: Vec<_> = selected
        .fields
        .iter()
        .filter(|f| f.is_selected_text())
        .map(|f| f.name.as_str())
        .collect();
    assert_eq!(chosen, ["first", "last"]);
    for i in [1, 2, 4, 5, 6] {
        assert_eq!(
            serde_json::to_value(&selected.fields[i]).unwrap(),
            serde_json::to_value(&symbol.fields[i]).unwrap()
        );
    }
    assert!(selected.fields[1].control.is_none());
    assert!(selected.fields[4].control.is_none());
    assert!(selected.fields[5].control.is_none());
    assert_eq!(selected.fields[6].control, Some("text"));
}

#[test]
fn keep_registered_decorated_private_sensitive_and_variadic_functions_out() {
    for source in [
        "def greet(name): raise NotImplementedError",
        "import hug\n@hug.get('/')\ndef greet(name): pass",
        "import hug\ndef greet(name): pass\nhug.cli()(greet)",
        "@wrapper\ndef greet(name): pass",
        "import hug\n@hug.example('Ada', expected='Hello Ada')\ndef greet(name): pass",
        "def greet(name, *, _actor): pass",
        "def greet(name, *, _internal=None): pass",
        "def greet(name, token): pass",
        "def greet(name, key): pass",
        "def greet(name, *args): pass",
        "def greet(name, **kwargs): pass",
    ] {
        let original = inspect(source);
        let projected = selected_text(&original);
        assert_eq!(
            serde_json::to_value(original).unwrap(),
            serde_json::to_value(projected).unwrap(),
            "{source}"
        );
    }
}

#[test]
fn a_library_origin_stays_separate_even_for_the_same_local_file() {
    let tmp = tempfile::tempdir().unwrap();
    let root = tmp.path();
    fs::write(
        root.join("tools.py"),
        "raise RuntimeError('no import')\ndef greet(name): pass\ndef _hidden(name): pass",
    )
    .unwrap();
    let local = resolve(root, "tools.py:greet").unwrap();
    assert!(selected_text(&local).fields[0].is_selected_text());
    let private = resolve_local(root, "tools.py:_hidden").unwrap();
    assert!(!selected_text(&private).fields[0].is_selected_text());
    fs::write(root.join("api.py"), "from tools import greet as hello").unwrap();
    for target in ["tools.greet", "api.hello"] {
        let callable = library::resolve(root, target).unwrap();
        let source = callable.symbol.unwrap();
        assert_eq!(source.evidence, "source");
        assert_eq!(selected_text(&source).fields[0].control, None);
    }
}
