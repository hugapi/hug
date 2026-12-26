use hug_source::library::browse;
use std::{fs, path::Path};
use tempfile::tempdir;

fn replace_at_same_time(path: &Path, old: &str, new: &str) {
    let previous = fs::metadata(path).unwrap();
    let modified = previous.modified().unwrap();
    let text = fs::read_to_string(path).unwrap();
    assert!(text.contains(old));
    fs::write(path, text.replace(old, new)).unwrap();
    fs::File::options()
        .write(true)
        .open(path)
        .unwrap()
        .set_modified(modified)
        .unwrap();
    let after = fs::metadata(path).unwrap();
    assert_eq!(previous.len(), after.len());
    assert_eq!(after.modified().unwrap(), modified);
}

#[test]
fn track_parents_source_sibling_stubs_and_defining_packages_despite_preserved_timestamps() {
    let tmp = tempdir().unwrap();
    let root = tmp.path();
    fs::create_dir_all(root.join("tools/display")).unwrap();
    fs::create_dir_all(root.join("shared")).unwrap();
    let fixtures = [
        ("tools/__init__.py", "raise RuntimeError('private-canary')"),
        (
            "tools/display/__init__.py",
            "from .views import quote as offer",
        ),
        (
            "tools/display/views.py",
            "from shared.prices import compute as quote",
        ),
        ("shared/__init__.py", "import os"),
        ("shared/prices.py", "def compute(x): return x + 1"),
        ("shared/prices.pyi", "def compute(x: int) -> int: ..."),
    ];
    for (path, code) in fixtures {
        fs::write(root.join(path), format!("{code}\n# version A\n")).unwrap();
    }
    let read = || browse(root, "tools.display").unwrap();
    let mut last = read();
    assert_eq!(last.callables[0].origin, "shared.prices.compute");
    assert!(!serde_json::to_string(&last)
        .unwrap()
        .contains("private-canary"));
    assert_eq!(last.revisions.len(), fixtures.len());
    assert_eq!(last.revisions, read().revisions);
    for (index, (path, _)) in fixtures.iter().enumerate() {
        replace_at_same_time(&root.join(path), "version A", "version B");
        let next = read();
        let changed = last
            .revisions
            .iter()
            .zip(&next.revisions)
            .enumerate()
            .filter(|(_, (a, b))| a != b)
            .map(|(i, _)| i)
            .collect::<Vec<_>>();
        assert_eq!(changed, [index], "{path}");
        assert_ne!(
            last.revisions[index].fingerprint,
            next.revisions[index].fingerprint
        );
        last = next;
    }
}

#[test]
fn adding_an_initializer_changes_the_previously_empty_namespace() {
    let tmp = tempdir().unwrap();
    let root = tmp.path();
    fs::create_dir_all(root.join("tools")).unwrap();
    fs::write(root.join("tools/run.py"), "def run(): pass").unwrap();
    let before = browse(root, "tools.run").unwrap();
    assert_eq!(before.revisions.len(), 1);
    fs::write(root.join("tools/__init__.py"), "raise RuntimeError()").unwrap();
    let after = browse(root, "tools.run").unwrap();
    assert_eq!(after.revisions.len(), 2);
    assert_eq!(after.revisions[0].module, "tools");
    assert_eq!(before.revisions[0], after.revisions[1]);
}

#[cfg(unix)]
#[test]
fn a_linked_initializer_is_not_an_empty_namespace() {
    let tmp = tempdir().unwrap();
    let root = tmp.path();
    fs::create_dir(root.join("tools")).unwrap();
    fs::write(root.join("tools/run.py"), "def run(): pass").unwrap();
    std::os::unix::fs::symlink(root.join("missing.py"), root.join("tools/__init__.py")).unwrap();
    assert!(browse(root, "tools.run").is_err());
}

#[test]
fn inaccessible_parent_blocks_every_reexport_even_when_modules_share_the_parent() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    fs::create_dir(root.join("tools")).unwrap();
    fs::write(root.join("tools/__init__.py"), b"\xff").unwrap();
    fs::write(root.join("tools/api.py"), "def a(): ...\ndef b(): ...").unwrap();
    fs::write(root.join("tools/secondary.py"), "def c(): ...").unwrap();
    fs::write(
        root.join("public.py"),
        "from tools.api import a as a, b as b\nfrom tools.secondary import c as c",
    )
    .unwrap();
    let catalog = browse(root, "public").unwrap();
    assert!(catalog.callables.is_empty());
    assert!(catalog
        .warnings
        .iter()
        .any(|w| w.contains("Could not read tools")));
    assert!(browse(root, "tools.api").is_err());
}

#[test]
fn review_binds_the_public_selection_origin_signature_and_package_revision() {
    use hug_source::library::review;
    let tmp = tempdir().unwrap();
    let root = tmp.path();
    fs::create_dir(root.join("tools")).unwrap();
    let init = root.join("tools/__init__.py");
    fs::write(&init, "# revision A\n").unwrap();
    fs::write(
        root.join("tools/ops.py"),
        "def normalize(value): return value.strip()\ntrim=normalize\n",
    )
    .unwrap();
    let catalog = browse(root, "tools.ops").unwrap();
    let call = &catalog.callables[0];
    let target = "tools.ops.normalize";
    let key = review(root, "project", target, call, &catalog).unwrap();
    assert_eq!(key.len(), 16);
    assert!(key.bytes().all(|b| b.is_ascii_hexdigit()));
    assert_eq!(
        key,
        review(
            &root.canonicalize().unwrap(),
            "project",
            target,
            &call.clone(),
            &catalog
        )
        .unwrap()
    );
    assert_ne!(
        key,
        review(root, "installed", target, call, &catalog).unwrap()
    );
    assert_ne!(
        key,
        review(
            root,
            "project",
            "tools.ops.trim",
            &catalog.callables[1],
            &catalog
        )
        .unwrap()
    );
    assert!(review(Path::new("."), "project", target, call, &catalog).is_err());
    assert!(review(root, "unknown", target, call, &catalog).is_err());
    assert!(review(root, "project", "tools.ops.trim", call, &catalog).is_err());
    for change in ["signature", "origin"] {
        let mut other = catalog.clone();
        if change == "signature" {
            other.callables[0].signature = Some("(new_value)".into());
        } else {
            other.callables[0].origin = "tools.ops.other".into();
        }
        assert!(review(root, "project", target, call, &other).is_err());
        assert_ne!(
            key,
            review(root, "project", target, &other.callables[0], &other).unwrap()
        );
    }
    replace_at_same_time(&init, "revision A", "revision B");
    let fresh = browse(root, "tools.ops").unwrap();
    assert_ne!(
        key,
        review(root, "project", target, &fresh.callables[0], &fresh).unwrap()
    );
}

#[test]
fn same_bytes_and_times_in_two_distinct_roots_belong_to_different_reviews() {
    use hug_source::library::review;
    let first = tempdir().unwrap();
    let second = tempdir().unwrap();
    let source = first.path().join("ops.py");
    fs::write(&source, "def convert(x): return x\n").unwrap();
    fs::hard_link(&source, second.path().join("ops.py")).unwrap();
    let check = |root: &Path| {
        let catalog = browse(root, "ops").unwrap();
        let key = review(
            root,
            "project",
            "ops.convert",
            &catalog.callables[0],
            &catalog,
        )
        .unwrap();
        (catalog.revisions, key)
    };
    let a = check(first.path());
    let b = check(second.path());
    assert_eq!(a.0, b.0);
    assert_ne!(a.1, b.1);
}
