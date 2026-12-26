use hug_source::library::{browse, resolve};
use std::fs;
use tempfile::tempdir;

#[test]
fn browsing_is_lazy_and_never_executes_sources_or_extension_files() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    let marker = root.join("imported.txt");
    fs::create_dir_all(root.join("tools/nested")).unwrap();
    fs::write(
        root.join("tools/__init__.py"),
        format!("open({:?}, 'w')\n", marker),
    )
    .unwrap();
    fs::write(
        root.join("tools/nested/quotes.py"),
        format!(
            "open({:?}, 'w')\ndef quote(n: int):\n    '''A quote.'''\n    return n\n",
            marker
        ),
    )
    .unwrap();
    fs::write(root.join("tools/nested/unread.py"), "syntax error").unwrap();
    fs::write(root.join("tools/nested/hidden.txt"), "not Python").unwrap();
    fs::write(root.join("tools/nested/_private.py"), "def secret(): ...").unwrap();
    fs::write(
        root.join("math.cpython-315-x86_64-linux-gnu.so"),
        b"invalid",
    )
    .unwrap();
    let inventory = browse(root, "").unwrap();
    assert!(inventory.revisions.is_empty());
    assert_eq!(inventory.modules.len(), 2);
    assert_eq!(inventory.modules[0].kind, "compiled");
    assert_eq!(inventory.modules[1].kind, "package");
    assert!(browse(root, "math").unwrap().callables.is_empty());
    assert_eq!(resolve(root, "math.sqrt").unwrap().evidence, "unverified");
    let tools = browse(root, "tools").unwrap();
    assert_eq!(tools.revisions.len(), 1);
    assert_eq!(tools.modules[0].name, "tools.nested");
    assert_eq!(tools.modules[0].kind, "namespace");
    let nested = browse(root, "tools.nested").unwrap();
    assert!(nested.warnings.is_empty());
    assert_eq!(nested.revisions.len(), 1);
    assert_eq!(nested.revisions[0].module, "tools");
    assert_eq!(nested.modules.len(), 2);
    let quotes = browse(root, "tools.nested.quotes").unwrap();
    assert_eq!(quotes.callables[0].doc, "A quote.");
    assert_eq!(quotes.callables[0].signature.as_deref(), Some("(n: int)"));
    assert!(quotes.warnings.is_empty());
    assert!(!serde_json::to_string(&quotes)
        .unwrap()
        .contains(root.to_str().unwrap()));
    assert!(!marker.exists());
}

#[test]
fn export_names_preserve_their_declaration_and_contributing_revisions() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::create_dir_all(root.join("calendar/tools")).unwrap();
    fs::write(
        root.join("calendar/__init__.py"),
        "from .tools import leap as isleap\n__all__=['isleap', 'JANUARY']\ndef omitted(): ...\n",
    )
    .unwrap();
    fs::write(
        root.join("calendar/tools/__init__.py"),
        "from ..dates import leap\n",
    )
    .unwrap();
    fs::write(
        root.join("calendar/dates.py"),
        "def leap_year(year): ...\nleap = leap_year\n",
    )
    .unwrap();
    let catalog = browse(root, "calendar").unwrap();
    assert!(catalog.warnings.is_empty(), "{:?}", catalog.warnings);
    assert_eq!(catalog.callables.len(), 1);
    let call = &catalog.callables[0];
    assert_eq!(call.name, "isleap");
    assert_eq!(call.origin, "calendar.dates.leap_year");
    assert_eq!(call.evidence, "reexport");
    assert_eq!(call.signature.as_deref(), Some("(year)"));
    assert_eq!(catalog.revisions.len(), 3);
    let alias = resolve(root, "calendar.dates.leap").unwrap();
    assert_eq!(alias.evidence, "alias");
    assert_eq!(alias.origin, call.origin);
    fs::write(root.join("calendar/dates.py"), "def leap(year, era): ...\n").unwrap();
    let changed = browse(root, "calendar").unwrap();
    assert_ne!(
        catalog.revisions.last().unwrap().bytes,
        changed.revisions.last().unwrap().bytes
    );
    assert_eq!(
        changed.callables[0].signature.as_deref(),
        Some("(year, era)")
    );
}

#[test]
fn source_retains_authority_and_stubs_are_separate_evidence() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::write(
        root.join("colorsys.py"),
        "def rgb_to_hsv(r,g,b): ...\ndef scale(value): ...\n",
    )
    .unwrap();
    fs::write(root.join("colorsys.pyi"), "def rgb_to_hsv(r: float,g: float,b: float): ...\ndef scale(other: int): ...\ndef extra(): ...\n").unwrap();
    let catalog = browse(root, "colorsys").unwrap();
    assert_eq!(catalog.callables.len(), 2);
    assert_eq!(catalog.revisions.len(), 2);
    assert_eq!(catalog.warnings.len(), 1);
    let rgb = &catalog.callables[0];
    assert_eq!(rgb.signature.as_deref(), Some("(r, g, b)"));
    assert_eq!(
        rgb.stub_signature.as_deref(),
        Some("(r: float, g: float, b: float)")
    );
    assert_eq!(rgb.stub.as_ref().unwrap().evidence, "stub");
    assert!(catalog.callables[1].stub.is_none());
    fs::write(
        root.join("math.pyi"),
        "def sqrt(x: float, /) -> float: ...\n",
    )
    .unwrap();
    assert_eq!(browse(root, "math").unwrap().selected.unwrap().kind, "stub");
    fs::write(root.join("math.abi3.so"), "invalid").unwrap();
    let call = resolve(root, "math.sqrt").unwrap();
    assert_eq!(call.evidence, "stub");
    assert_eq!(call.signature.as_deref(), Some("(x: float, /) -> float"));
    assert!(resolve(root, "math.unknown").is_err());
}

#[test]
fn invalid_exports_cycles_and_ambiguous_providers_do_not_guess() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::write(root.join("cycle.py"), "from other import foo as foo\n").unwrap();
    fs::write(root.join("other.py"), "from cycle import foo as foo\n").unwrap();
    fs::write(
        root.join("private.py"),
        "def visible(): ...\n__all__ = choose('canary')\n",
    )
    .unwrap();
    fs::write(root.join("one.py"), "def visible(): ...\n").unwrap();
    fs::write(root.join("one.pyd"), "invalid").unwrap();
    for module in ["cycle", "private"] {
        let result = browse(root, module).unwrap();
        assert!(result.callables.is_empty() && !result.warnings.is_empty());
        assert!(!serde_json::to_string(&result).unwrap().contains("canary"));
    }
    for invalid in ["../etc", "/etc", "C:\\path", "two..one", "_private", "one"] {
        assert!(browse(root, invalid).is_err(), "{invalid}");
    }
    assert!(resolve(root, "one._private").is_err());
}

#[cfg(unix)]
#[test]
fn refuse_links_to_other_roots_and_non_file_inputs() {
    let dir = tempdir().unwrap();
    let other = tempdir().unwrap();
    fs::write(other.path().join("module.py"), "def leaked(): ...\n").unwrap();
    std::os::unix::fs::symlink(other.path(), dir.path().join("escape")).unwrap();
    std::os::unix::fs::symlink(other.path().join("module.py"), dir.path().join("link.py")).unwrap();
    assert!(browse(dir.path(), "").unwrap().modules.is_empty());
    assert!(browse(dir.path(), "escape.module").is_err());
    assert!(browse(dir.path(), "link").is_err());
}

#[test]
fn overloaded_stubs_keep_alternatives_and_neighbors_available() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::write(root.join("reader.pyi"),"from typing import overload\n@overload\ndef read(key: int) -> str: ...\n@overload\ndef read(key: str) -> int: ...\ndef all_keys(count: int): ...\n").unwrap();
    let read = resolve(root, "reader.read").unwrap();
    assert_eq!(read.overloads, ["(key: int) -> str", "(key: str) -> int"]);
    assert!(read.symbol.is_none() && read.signature.is_none());
    fs::write(
        root.join("reader.py"),
        "def read(key): ...\ndef all_keys(count: float): ...\n",
    )
    .unwrap();
    let catalog = browse(root, "reader").unwrap();
    assert_eq!(catalog.callables.len(), 2);
    assert_eq!(catalog.callables[1].overloads, read.overloads);
    assert_eq!(catalog.callables[1].signature.as_deref(), Some("(key)"));
    assert!(catalog
        .warnings
        .iter()
        .any(|w| w.contains("conflicting annotations")));
}
