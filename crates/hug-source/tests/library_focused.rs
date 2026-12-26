use hug_source::library::{browse, focused};
use std::fs;
use tempfile::tempdir;

#[test]
fn one_export_keeps_its_provenance_and_stub_without_other_branches() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::create_dir_all(root.join("tools/nested")).unwrap();
    fs::write(
        root.join("tools/__init__.py"),
        "from .nested import cost as quote\nfrom .unrelated import extra\n",
    )
    .unwrap();
    fs::write(
        root.join("tools/nested/__init__.py"),
        "from .fees import price as cost\n",
    )
    .unwrap();
    fs::write(
        root.join("tools/nested/fees.py"),
        "def price(weight): return weight * 2\ndef other(x): ...\n",
    )
    .unwrap();
    fs::write(
        root.join("tools/nested/fees.pyi"),
        "def price(weight: float): ...\ndef other(renamed: int): ...\n",
    )
    .unwrap();
    fs::write(root.join("tools/unrelated.py"), "def extra(): ...\n").unwrap();
    let one = focused(root, "tools.quote").unwrap();
    assert_eq!(one.module, "tools");
    assert!(one.modules.is_empty());
    assert!(one.warnings.is_empty());
    assert_eq!(one.callables.len(), 1);
    assert_eq!(one.callables[0].origin, "tools.nested.fees.price");
    assert_eq!(
        one.callables[0].stub_signature.as_deref(),
        Some("(weight: float)")
    );
    assert_eq!(
        one.revisions
            .iter()
            .map(|r| (r.module.as_str(), r.kind))
            .collect::<Vec<_>>(),
        [
            ("tools", "source"),
            ("tools.nested", "source"),
            ("tools.nested.fees", "source"),
            ("tools.nested.fees", "stub")
        ]
    );
    let full = browse(root, "tools").unwrap();
    assert_eq!(full.callables.len(), 2);
    assert!(full.revisions.iter().any(|r| r.module == "tools.unrelated"));
    assert!(!full.warnings.is_empty());
    let quote = full.callables.iter().find(|c| c.name == "quote").unwrap();
    assert_eq!(
        serde_json::to_value(quote).unwrap(),
        serde_json::to_value(&one.callables[0]).unwrap()
    );
}

#[test]
fn compiled_members_remain_unverified_and_stubs_restrict_lookup() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::write(root.join("math.so"), b"never loaded").unwrap();
    let one = focused(root, "math.sqrt").unwrap();
    assert_eq!(one.callables.len(), 1);
    assert_eq!(one.callables[0].evidence, "unverified");
    assert_eq!(one.revisions[0].kind, "compiled");
    fs::write(root.join("math.pyi"), "def sqrt(x: float): ...\n").unwrap();
    assert_eq!(
        focused(root, "math.sqrt").unwrap().callables[0].evidence,
        "stub"
    );
    for invalid in ["math", "math._private", "math.unknown", "../math.sqrt"] {
        assert!(focused(root, invalid).is_err());
    }
}

#[test]
fn returning_through_a_reexport_keeps_the_defining_modules_stub() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::create_dir_all(root.join("tools")).unwrap();
    fs::write(
        root.join("tools/__init__.py"),
        "def price(x): ...\nfrom .quotes import quote\n",
    )
    .unwrap();
    fs::write(root.join("tools/__init__.pyi"), "def price(x: int): ...\n").unwrap();
    fs::write(
        root.join("tools/quotes.py"),
        "from tools import price as quote\n",
    )
    .unwrap();
    let one = focused(root, "tools.quote").unwrap();
    assert_eq!(one.callables[0].origin, "tools.price");
    assert_eq!(one.callables[0].stub_signature.as_deref(), Some("(x: int)"));
}

#[test]
fn reviewing_a_target_beyond_the_listing_limit_tracks_its_actual_source() {
    use hug_source::library::browse_for;
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::create_dir(root.join("many")).unwrap();
    let mut init = String::new();
    for i in 0..40 {
        init.push_str(&format!("from .mod{i:02} import fee as quote{i:02}\n"));
        fs::write(
            root.join(format!("many/mod{i:02}.py")),
            "def fee(x): return x",
        )
        .unwrap();
    }
    fs::write(root.join("many/__init__.py"), init).unwrap();
    fs::write(root.join("many/mod39.pyi"), "def fee(other: float): ...").unwrap();
    let listing = browse(root, "many").unwrap();
    assert!(!listing.callables.iter().any(|item| item.name == "quote39"));
    let first = browse_for(root, "many.quote00").unwrap();
    assert_eq!(first.revisions, listing.revisions);
    assert_eq!(first.callables.len(), listing.callables.len());
    let last = browse_for(root, "many.quote39").unwrap();
    assert!(last.revisions.iter().any(|r| r.module == "many.mod39"));
    assert_eq!(last.callables.last().unwrap().origin, "many.mod39.fee");
    assert!(!last.warnings.iter().any(|w| w.contains("many.quote39")));
    assert!(last.warnings.iter().any(|w| w.contains("many.quote38")));
    assert!(last
        .warnings
        .iter()
        .any(|w| w.contains("many.mod39.fee has a different stub signature")));
    assert!(last
        .revisions
        .iter()
        .any(|r| r.module == "many.mod39" && r.kind == "stub"));
    for name in ["many._private", "many.typo", "many", "many..quote00"] {
        assert!(browse_for(root, name).is_err());
    }
}
