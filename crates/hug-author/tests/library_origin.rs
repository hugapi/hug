use hug_author::{check_library_import, Workspace};

fn files(names: &[&str]) -> Workspace {
    names
        .iter()
        .map(|name| (name.to_string(), "ignored contents".into()))
        .collect()
}

#[test]
fn select_the_public_import_including_reexport_packages() {
    let project = files(&[
        "app.py",
        "bookshop/__init__.py",
        "bookshop/tools/__init__.py",
        "bookshop/tools/fees.py",
        "bookshop/tools/fees.pyi",
        "bookshop/tools/math.py",
        "bookshop/tools/__pycache__/fees.cpython-312.pyc",
        "bookshop/notes.md",
    ]);
    for name in [
        "bookshop",
        "bookshop.tools",
        "bookshop.tools.fees",
        "bookshop.tools.math",
    ] {
        check_library_import(&project, "app.py", name, "project").unwrap();
    }
    let mut exports = project;
    exports.remove("bookshop/tools/fees.py");
    check_library_import(&exports, "other.py", "bookshop", "project").unwrap();
    assert!(check_library_import(&exports, "app.py", "bookshop.tools.fees", "project").is_err());
}

#[test]
fn external_modules_require_clear_top_level_names_even_when_nested() {
    for (kind, module) in [("stdlib", "math"), ("installed", "math.tools")] {
        check_library_import(
            &files(&["math.md", "maths.py", "other/math.py"]),
            "app.py",
            module,
            kind,
        )
        .unwrap();
        for key in [
            "./math.py",
            "other/../math.py",
            "math.PY",
            "Math.py",
            "math.pyi",
            "math.so",
            "math.abi3.pyd",
            "math.pyc",
            "math/__init__.py",
            "math/unrelated/foo.py",
            r"MATH\other.py",
        ] {
            assert!(
                check_library_import(&files(&[key]), "app.py", module, kind).is_err(),
                "{key}"
            );
        }
    }
}

#[test]
fn every_project_package_level_must_be_unambiguous() {
    let mut project = files(&[
        r"books\__init__.py",
        "books/core/__init__.py",
        "books/core/fees.py",
    ]);
    let check =
        |files: &Workspace| check_library_import(files, "app.py", "books.core.fees", "project");
    check(&project).unwrap();
    for extra in [
        "books.py",
        "books.pyi",
        "Books/core/fees.py",
        "books/__init__.abi3.so",
        "books/core.py",
        "books/core/__init__.pyc",
        "books/Core/fees.py",
        "books/core/fees.cpython-313.so",
        "books/core/Fees.py",
        "books/core/fees/__init__.py",
        r"books\core\fees.py",
    ] {
        let mut collision = project.clone();
        collision.insert(extra.into(), String::new());
        assert!(check(&collision).is_err(), "{extra}");
    }
    project.remove("books/core/__init__.py");
    assert!(check(&project).is_err());
    assert!(check_library_import(&files(&["math.py"]), "app.py", "math", "project").is_err());
}

#[test]
fn entry_names_and_kind_cannot_change_import_resolution() {
    for path in [
        "math.py",
        "MATH.py",
        "json.py",
        "hug.py",
        "nested/app.py",
        "class.py",
        "../app.py",
        "_app.py",
    ] {
        assert!(
            check_library_import(&Workspace::new(), path, "math", "stdlib").is_err(),
            "{path}"
        );
    }
    for key in ["APP.py", "app.pyd", "app/__init__.py"] {
        assert!(check_library_import(&files(&[key]), "app.py", "math", "stdlib").is_err());
    }
    for name in [
        "",
        "_private",
        "pkg.from",
        "pkg..foo",
        "foo/bar",
        "foo\nimport sys",
    ] {
        assert!(check_library_import(&Workspace::new(), "app.py", name, "installed").is_err());
    }
    assert!(check_library_import(&Workspace::new(), "app.py", "math", "arbitrary").is_err());
}

#[test]
fn insertion_rechecks_project_paths_and_import_aliases_in_the_entry() {
    use hug_author::{insert_library, Component, LibraryForm, Target};
    use std::collections::BTreeMap;

    let temp = tempfile::tempdir().unwrap();
    let mut files = Workspace::from([
        (
            "books/__init__.py".into(),
            "from .fees import price as quote\n".into(),
        ),
        (
            "books/fees.py".into(),
            "def price(count: int): return count * 2\n".into(),
        ),
    ]);
    std::fs::create_dir(temp.path().join("books")).unwrap();
    for (key, source) in &files {
        std::fs::write(temp.path().join(key), source).unwrap();
    }
    let catalog = hug_source::library::browse(temp.path(), "books").unwrap();
    let form = LibraryForm {
        catalog: &catalog,
        kind: "project",
        function: "quote",
        action: "calculate",
        types: &BTreeMap::from([("count".into(), "int".into())]),
    };
    let root = Component::Form {
        target: Target {
            path: "app.py".into(),
            name: "calculate".into(),
        },
        binding: "cost".into(),
        button: None,
        clear_on_success: vec![],
        focus_on_success: None,
    };
    let insert = |workspace: &Workspace| {
        insert_library(workspace, "app.py", "home", &[], 1, &root, &form, None)
    };
    let page = "@hug.page('/')\ndef home():\n    return hug.text('Library')\n";
    files.insert("app.py".into(), format!("import hug\n{page}"));
    let proposal = insert(&files).unwrap();
    assert!(proposal.files["app.py"].contains("from books import quote\n"));
    assert!(!proposal.files["app.py"].contains("from books.fees"));
    files.insert("books.so".into(), String::new());
    assert!(insert(&files).is_err());
    files.remove("books.so");
    for other in [
        "def greeting(): return 'Hi'\nfrom books import quote",
        "from other import quote",
        "from books import quote\nfrom other import quote",
        "from other import replacement as int",
        "from other import replacement as calculate",
    ] {
        files.insert("app.py".into(), format!("import hug\n{other}\n{page}"));
        assert!(insert(&files).is_err(), "{other}");
    }
}
