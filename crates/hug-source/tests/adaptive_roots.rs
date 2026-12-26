use hug_source::adaptive::{roots, Roots};
use std::{fs, path::Path};

fn create(root: &Path, path: &str) {
    let file = root.join(path);
    fs::create_dir_all(file.parent().unwrap()).unwrap();
    // Discovery would reject these bytes. Classification must never read them.
    fs::write(file, [0xff]).unwrap();
}

#[test]
fn single_module_is_absolute_and_multiple_requires_no_parsing() {
    let project = tempfile::tempdir().unwrap();
    let root = project.path();
    assert_eq!(roots(root).unwrap(), Roots::Empty);
    create(root, "file.py");
    assert_eq!(
        roots(root).unwrap(),
        Roots::Single(root.canonicalize().unwrap().join("file.py"))
    );
    create(root, "broken.py");
    assert_eq!(roots(root).unwrap(), Roots::Multiple);
    assert!(roots(&root.join("file.py")).is_err());
    assert!(roots(&root.join("missing")).is_err());
}

#[test]
fn namespaces_and_packages_require_tree_selection_even_with_one_file() {
    for path in [
        "__init__.py",
        "package/__init__.py",
        "namespace/nested/tools.py",
    ] {
        let project = tempfile::tempdir().unwrap();
        create(project.path(), path);
        assert_eq!(roots(project.path()).unwrap(), Roots::Multiple);
    }
}

#[test]
fn non_python_content_and_discovery_exclusions_do_not_force_tree_selection() {
    let project = tempfile::tempdir().unwrap();
    let root = project.path();
    create(root, "env/pyvenv.cfg");
    for path in [
        "env/lib/pkg.py",
        ".hidden.py",
        ".git/hidden.py",
        "build/setup.py",
        "nested/dist/pkg.py",
        "nested/__pycache__/cache.py",
        "node_modules/x.py",
        "assets/file.png",
        "types.pyi",
        "dir.py/readme.txt",
    ] {
        create(root, path);
    }
    assert!(hug_source::discover(root).unwrap().is_empty());
    assert_eq!(roots(root).unwrap(), Roots::Empty);
    create(root, "file.py");
    assert!(matches!(roots(root).unwrap(), Roots::Single(_)));
}

#[cfg(unix)]
#[test]
fn refuse_symlink_root_and_never_traverse_or_select_links_inside() {
    use std::os::unix::fs::symlink;
    let project = tempfile::tempdir().unwrap();
    let root = project.path();
    let outside = tempfile::tempdir().unwrap();
    create(outside.path(), "external.py");
    symlink(root, root.join("loop")).unwrap();
    symlink(outside.path(), root.join("package")).unwrap();
    symlink(outside.path().join("external.py"), root.join("tool.py")).unwrap();
    assert!(roots(&root.join("package")).is_err());
    assert!(roots(&root.join("package/")).is_err());
    assert_eq!(roots(root).unwrap(), Roots::Empty);
}
