use hug_source::adaptive::review;
use std::{fs, path::Path};

fn setup() -> tempfile::TempDir {
    let root = tempfile::tempdir().unwrap();
    fs::create_dir_all(root.path().join("pkg/sub")).unwrap();
    fs::write(
        root.path().join("pkg/sub/tools.py"),
        "raise Exception('never run')",
    )
    .unwrap();
    root
}

const TARGET: &str = "pkg.sub.tools";

fn revision(root: &Path) -> String {
    review(root, TARGET).unwrap().revision
}

#[test]
fn path_and_dotted_name_are_bound_without_import_or_disclosure() {
    let dir = setup();
    let root = dir.path();
    let first = review(root, TARGET).unwrap();
    assert_eq!(
        first.path,
        root.canonicalize().unwrap().join("pkg/sub/tools.py")
    );
    assert_eq!(first.module, TARGET);
    assert!(first.revision.chars().all(|c| c.is_ascii_hexdigit()));
    assert_eq!(first.revision, revision(root));
    assert_ne!(first.revision, revision(setup().path()));
    fs::copy(root.join("pkg/sub/tools.py"), root.join("pkg/sub/same.py")).unwrap();
    assert_ne!(
        first.revision,
        review(root, "pkg.sub.same").unwrap().revision
    );
    assert_eq!(first.revision, revision(root));
}

#[test]
fn same_length_edits_and_missing_files_invalidate_review() {
    let dir = setup();
    let root = dir.path();
    for name in [
        "pkg/sub/tools.py",
        "pkg/__init__.py",
        "pkg/sub/__init__.py",
        "pkg/sub/tools.hug.toml",
        "hug.layout.toml",
    ] {
        let file = root.join(name);
        fs::write(&file, "# a").unwrap();
        let before = revision(root);
        let old = file.metadata().unwrap().modified().unwrap();
        fs::write(&file, "# b").unwrap();
        fs::File::options()
            .write(true)
            .open(&file)
            .unwrap()
            .set_modified(old)
            .unwrap();
        assert_ne!(before, revision(root), "{name}");
        if !name.ends_with("tools.py") {
            fs::write(&file, "").unwrap();
            let empty = revision(root);
            fs::remove_file(file).unwrap();
            assert_ne!(empty, revision(root), "{name}");
        }
    }
    fs::remove_file(root.join("pkg/sub/tools.py")).unwrap();
    assert!(review(root, TARGET).is_err());
}

#[test]
fn reject_outside_roots_private_names_environment_and_ambiguous_packages() {
    let dir = setup();
    let root = dir.path();
    for name in [
        "_private.py",
        "env/target.py",
        "dist/tools.py",
        "build/mod.py",
        "pkg/sub/_tool.py",
        "pkg/sub/__init__.py",
        "env/pyvenv.cfg",
    ] {
        let file = root.join(name);
        fs::create_dir_all(file.parent().unwrap()).unwrap();
        fs::write(file, "").unwrap();
    }
    for name in [
        "_private",
        "env.target",
        "dist.tools",
        "build.mod",
        "pkg.sub",
        "pkg.sub._tool",
        "pkg/sub/tools",
        "..tools",
        "pkg.sub.tools.py",
        "",
    ] {
        assert!(review(root, name).is_err(), "{name}");
    }
    fs::write(root.join("__init__.py"), "").unwrap();
    assert!(review(root, TARGET).is_err());
    fs::remove_file(root.join("__init__.py")).unwrap();
    fs::write(root.join("pkg/sub/tools.abi3.so"), "").unwrap();
    assert!(review(root, TARGET).is_err());
}

#[test]
fn reject_oversized_settings_source_and_initializer() {
    for (file, limit) in [
        ("pkg/sub/tools.py", 2 * 1024 * 1024),
        ("pkg/sub/__init__.py", 2 * 1024 * 1024),
        ("pkg/sub/tools.hug.toml", 65536),
        ("hug.layout.toml", 65536),
    ] {
        let dir = setup();
        fs::File::create(dir.path().join(file))
            .unwrap()
            .set_len(limit + 1)
            .unwrap();
        assert!(review(dir.path(), TARGET).unwrap_err().contains("limit"));
    }
}

#[cfg(unix)]
#[test]
fn reject_linked_sources_package_components_and_settings_including_dangling_links() {
    use std::os::unix::fs::symlink;
    let outside = setup();
    for file in [
        "pkg/sub/tools.py",
        "pkg",
        "pkg/sub/__init__.py",
        "pkg/sub/tools.hug.toml",
        "hug.layout.toml",
        "__init__.py",
    ] {
        let dir = setup();
        let path = dir.path().join(file);
        if path.exists() {
            fs::rename(&path, dir.path().join("moved")).unwrap();
        }
        symlink(outside.path().join(file), path).unwrap();
        assert!(review(dir.path(), TARGET).is_err(), "{file}");
    }
}

#[test]
fn page_registration_uses_only_the_supplied_text() {
    use hug_source::has_page_declaration_from_text;
    let dir = setup();
    let path = dir.path().join("absent.py");
    let source = "import hug\nraise Exception()\n@hug.page('/')\ndef _home(): ...";
    assert!(has_page_declaration_from_text(&path, source).unwrap());
    assert!(!has_page_declaration_from_text(&path, "def home(): ...").unwrap());
    assert!(has_page_declaration_from_text(&path, "def broken(").is_err());
}

#[cfg(unix)]
#[test]
fn decline_a_linked_package_that_would_shadow_the_selected_source() {
    let project = setup();
    let outside = tempfile::tempdir().unwrap();
    fs::write(project.path().join("pkg/sub/__init__.py"), "").unwrap();
    fs::write(outside.path().join("__init__.py"), "").unwrap();
    std::os::unix::fs::symlink(outside.path(), project.path().join("pkg/sub/tools")).unwrap();
    assert!(review(project.path(), TARGET).is_err());
}
