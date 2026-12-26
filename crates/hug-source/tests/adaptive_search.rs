use hug_source::{adaptive::search, library::browse};
use std::{fs, path::Path};

fn write(root: &Path, name: &str, body: &str) {
    let file = root.join(name);
    fs::create_dir_all(file.parent().unwrap()).unwrap();
    fs::write(file, body).unwrap();
}

#[test]
fn matches_public_library_evidence_without_invocation_examples_or_defaults() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let marker = root.join("imported");
    write(
        root,
        "parcel/__init__.py",
        "from .prices import quote as alias\ndef postage(): pass",
    );
    write(
        root,
        "parcel/prices.py",
        &format!(
            r#"
from pathlib import Path
Path({:?}).touch()
__all__ = ["quote", "measure"]
def quote(weight: float, label: str = "private-value", _token: str = "secret"):
    """Estimate café shipping.
    >>> quote(73951.0)
    73951.0
    """
    raise RuntimeError
def measure(length: int):
    """>>> measure(73951)"""
    return length
def staff_only(): pass
def _hidden(): pass
"#,
            marker.to_str().unwrap()
        ),
    );
    let catalog = browse(root, "parcel.prices").unwrap();
    let call = catalog
        .callables
        .iter()
        .find(|c| c.name == "quote")
        .unwrap();
    for query in [" QUOTE ", "Weight: FLOAT", "CAFÉ", "Parcel.Prices.Quo"] {
        let result = search(root, query).unwrap();
        assert_eq!(result.skipped, 0);
        assert_eq!(result.matches.len(), 1);
        let item = &result.matches[0];
        assert_eq!(item.module, "parcel.prices");
        assert_eq!(item.name, "quote");
        assert_eq!(Some(&item.signature), call.signature.as_ref());
        assert_eq!(item.doc, "Estimate café shipping.");
    }
    let results = search(root, "parcel/PRICES.py").unwrap();
    assert_eq!(results.matches.len(), 2);
    let output = serde_json::to_string(&results).unwrap();
    for hidden in [
        "private-value",
        "secret",
        "_token",
        "73951",
        "staff_only",
        "_hidden",
        "alias",
        ">>>",
    ] {
        assert!(!output.contains(hidden), "{hidden}");
        assert!(search(root, hidden).unwrap().matches.is_empty());
    }
    assert_eq!(search(root, "postage").unwrap().matches[0].module, "parcel");
    assert!(!marker.exists());
}

#[test]
fn reports_unreadable_and_ambiguous_sources_without_falling_back_to_private_files() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let text = "def find_me(): pass";
    for name in [
        "_hidden.py",
        "_internal/file.py",
        ".hidden/file.py",
        "build/job.py",
        "dist/app.py",
        "node_modules/use.py",
        "env/example.py",
        "stubs.pyi",
        "same.py",
        "same/__init__.py",
        "same/child.py",
        "valid/sub.py",
    ] {
        write(root, name, text);
    }
    write(root, "env/pyvenv.cfg", "");
    write(root, "broken.py", "def find_me(");
    write(
        root,
        "duplicate.py",
        "def find_me(): pass\ndef find_me(): pass",
    );
    write(root, "oversized.py", &" ".repeat(2 * 1024 * 1024 + 1));
    let result = search(root, "find_me").unwrap();
    assert_eq!(result.skipped, 4);
    assert_eq!(result.matches.len(), 1);
    assert_eq!(result.matches[0].module, "valid.sub");
    assert!(!result.truncated);
}

#[test]
fn bounded_queries_and_results_are_stable_and_distinguish_exact_limit() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    for query in [
        "",
        "   ",
        "tab\t",
        "a\n",
        "\u{202e}",
        "&".repeat(129).as_str(),
    ] {
        assert!(search(root, query).is_err());
    }
    assert!(search(root, &"é".repeat(128)).is_ok());
    let body = (0..100)
        .map(|i| format!("def item_{i:03}(): pass\n"))
        .collect::<String>();
    write(root, "first.py", &body);
    let result = search(root, "item").unwrap();
    assert_eq!(result.matches.len(), 100);
    assert!(!result.truncated);
    write(root, "second.py", "def item_100(): pass");
    let result = search(root, "item").unwrap();
    assert!(result.truncated);
    assert_eq!(result.matches.len(), 100);
    assert_eq!(result.matches[99].name, "item_099");
    assert_eq!(search(root, "second.item_100").unwrap().matches.len(), 1);
}

#[cfg(unix)]
#[test]
fn never_follows_linked_directories_sources_or_initializers() {
    use std::os::unix::fs::symlink;
    let root = tempfile::tempdir().unwrap();
    let outside = tempfile::tempdir().unwrap();
    let file = outside.path().join("tools.py");
    fs::write(&file, "def linked(): pass").unwrap();
    symlink(&file, root.path().join("file.py")).unwrap();
    symlink(outside.path(), root.path().join("folder")).unwrap();
    fs::create_dir(root.path().join("package")).unwrap();
    symlink(file, root.path().join("package/__init__.py")).unwrap();
    let result = search(root.path(), "linked").unwrap();
    assert!(result.matches.is_empty());
    assert_eq!(result.skipped, 1);
    assert!(search(&root.path().join("folder"), "linked").is_err());
}

#[test]
fn local_aliases_match_exported_spellings_without_duplicating_definitions() {
    let tmp = tempfile::tempdir().unwrap();
    let src = "def quote(weight: int): return weight\nshipping = quote\n";
    let root = tmp.path();
    write(root, "shipping.py", src);
    let result = search(root, "weight").unwrap();
    assert_eq!(
        result
            .matches
            .iter()
            .map(|m| m.name.as_str())
            .collect::<Vec<_>>(),
        ["quote", "shipping"]
    );
    write(
        root,
        "shipping.py",
        &format!("{src}__all__ = ['shipping']\n"),
    );
    assert!(search(root, "quote").unwrap().matches.is_empty());
    assert_eq!(
        search(root, "shipping.shipping").unwrap().matches[0].name,
        "shipping"
    );
}
