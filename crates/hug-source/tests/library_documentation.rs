//! Public suggestions survive re-exports without changing the callable.
use hug_source::library::{browse, resolve};
use std::fs;
use tempfile::tempdir;

#[test]
fn explain_legacy_inputs_without_copying_parameter_prose_or_loading_the_package() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    let pkg = root.join("scales");
    fs::create_dir(&pkg).unwrap();
    let marker = root.join("imported");
    fs::write(pkg.join("__init__.py"),format!("from pathlib import Path\nPath({:?}).touch()\nfrom .ops import normalize as scale\n__all__=['scale']\n",marker)).unwrap();
    fs::write(
        pkg.join("ops.py"),
        r#"
def normalize(value, /, *, trim=True):
    """Normalize a reading.

    Args:
        value (float): CANARY
        trim (boolean, optional): Shorten display
        old (str): Obsolete
    """
    raise RuntimeError()
"#,
    )
    .unwrap();
    fs::write(
        pkg.join("ops.pyi"),
        "def normalize(value: int, /, *, trim: bool = ...): ...\n",
    )
    .unwrap();
    let f = resolve(root, "scales.scale").unwrap();
    assert_eq!(f.origin, "scales.ops.normalize");
    assert_eq!(f.suggestions.len(), 2);
    assert_eq!(f.suggestions[0].annotation, "float");
    assert!(f.suggestions[0].conflict);
    assert!(!f.suggestions[1].conflict);
    assert!(f
        .suggestions
        .iter()
        .all(|item| item.reason == "Google-style parameter documentation"));
    assert!(f.symbol.unwrap().fields[0].annotation.is_none());
    let catalog = browse(root, "scales").unwrap();
    assert_eq!(catalog.callables[0].suggestions, f.suggestions);
    assert!(!serde_json::to_string(&catalog).unwrap().contains("CANARY"));
    assert!(!marker.exists());
}

#[test]
fn exclude_examples_returns_and_unrelated_names_from_documented_input_evidence() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::write(
        root.join("normalize.py"),
        r#"
def scale(x, y, z):
    """Adjust two channels.

    Parameters
    ----------
    x, y : float
        z : str
    Returns
    -------
    z : int
    """
    pass

def clean(text, limit):
    """Clean text.
    :param str text: a sample
    :type limit: integer
    :rtype: bool
    """
    pass
"#,
    )
    .unwrap();
    for (name, fields, reason) in [
        (
            "scale",
            [("x", "float"), ("y", "float")],
            "NumPy-style parameter documentation",
        ),
        (
            "clean",
            [("text", "str"), ("limit", "int")],
            "Sphinx parameter documentation",
        ),
    ] {
        let f = resolve(root, &format!("normalize.{name}")).unwrap();
        assert_eq!(f.suggestions.len(), fields.len());
        for (suggestion, (key, ty)) in f.suggestions.iter().zip(fields) {
            assert_eq!(suggestion.name, key);
            assert_eq!(suggestion.annotation, ty);
            assert_eq!(suggestion.reason, reason);
            assert!(!suggestion.conflict);
        }
    }
}
