use hug_source::library::{browse, resolve};
use std::fs;
use tempfile::tempdir;

#[test]
fn direct_observations_suggest_controls_without_annotating_the_function() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::write(
        root.join("examples.py"),
        r#"
def isleap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
def colors(r,g,b):
    top = max(r,g,b)
    return top-r, top-g, top-b
def normalize(raw):
    return raw.strip().lower()
"#,
    )
    .unwrap();
    let leap = resolve(root, "examples.isleap").unwrap();
    assert_eq!(leap.suggestions.len(), 1);
    let suggestion = &leap.suggestions[0];
    assert_eq!(suggestion.name, "year");
    assert_eq!(suggestion.annotation, "int");
    assert_eq!(suggestion.reason, "Remainder with an integer");
    assert!(!suggestion.conflict);
    assert_eq!(leap.signature.as_deref(), Some("(year)"));
    let field = &leap.symbol.as_ref().unwrap().fields[0];
    assert!(field.annotation.is_none() && field.control.is_none());
    let colors = resolve(root, "examples.colors").unwrap();
    assert_eq!(
        colors
            .suggestions
            .iter()
            .map(|s| (s.name.as_str(), s.annotation))
            .collect::<Vec<_>>(),
        [("r", "float"), ("g", "float"), ("b", "float")]
    );
    assert_eq!(
        resolve(root, "examples.normalize").unwrap().suggestions[0].annotation,
        "str"
    );
}

#[test]
fn comparisons_follow_parameter_order_deduplicate_and_disclose_no_values() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::write(
        root.join("tool.py"),
        r#"
def check(z, a, b, _hidden, password):
    return a == "canary" and -12 < z <= 9999 and b is True and _hidden > 5 and password.strip()
"#,
    )
    .unwrap();
    let hints = resolve(root, "tool.check").unwrap().suggestions;
    assert_eq!(
        hints
            .iter()
            .map(|s| (s.name.as_str(), s.annotation))
            .collect::<Vec<_>>(),
        [("z", "int"), ("a", "str"), ("b", "bool")]
    );
    let json = serde_json::to_string(&hints).unwrap();
    for token in ["canary", "9999", "_hidden", "password"] {
        assert!(!json.contains(token));
    }
}

#[test]
fn operations_may_disagree_with_defaults_annotations_stubs_and_one_another() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::write(
        root.join("tool.py"),
        r#"
def normalize(text, count: str, size, percent=True):
    """Normalize.

    :type text: int
    """
    return text.strip(), count % 2, size / 2, percent > 0
"#,
    )
    .unwrap();
    fs::write(
        root.join("tool.pyi"),
        "def normalize(text, count, size: str, percent=True): ...\n",
    )
    .unwrap();
    let hints = resolve(root, "tool.normalize").unwrap().suggestions;
    assert_eq!(hints.len(), 5);
    assert!(hints.iter().all(|s| s.conflict));
    let again = browse(root, "tool").unwrap();
    assert_eq!(again.callables[0].suggestions, hints);
}

#[test]
fn reassigned_names_inner_scopes_and_arbitrary_calls_are_inconclusive() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::write(
        root.join("tool.py"),
        r#"
def check(value, other, token, record):
    def sub(other): return other + 1
    ignored = lambda other: other / 2
    seen = [other % 3 for other in record]
    value = "fixed"
    return value.lower(), unknown(other), record.x > 2, token > 1
"#,
    )
    .unwrap();
    assert!(resolve(root, "tool.check").unwrap().suggestions.is_empty());
}

#[test]
fn pattern_and_exception_bindings_cannot_create_parameter_evidence() {
    let dir = tempdir().unwrap();
    fs::write(
        dir.path().join("bindings.py"),
        r#"
def after_try(x):
    try:
        x = read()
    except ValueError:
        return
    return x.strip()
def after_match(x):
    match read():
        case [x]: pass
    return x / 4
"#,
    )
    .unwrap();
    let catalog = browse(dir.path(), "bindings").unwrap();
    assert_eq!(catalog.callables.len(), 2);
    assert!(catalog.callables.iter().all(|c| c.suggestions.is_empty()));
}
