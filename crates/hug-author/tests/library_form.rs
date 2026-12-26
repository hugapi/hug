use hug_author::{insert_library, plan_library, Component, Intent, LibraryForm, Target, Workspace};
use hug_source::library::{browse, Catalog};
use std::{collections::BTreeMap, fs};

fn catalog(source: &str) -> Catalog {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path();
    fs::create_dir(root.join("dates")).unwrap();
    fs::write(
        root.join("dates/__init__.py"),
        "from .years import check as isleap\n",
    )
    .unwrap();
    fs::write(root.join("dates/years.py"), source).unwrap();
    browse(root, "dates").unwrap()
}

fn form(c: &Catalog) -> LibraryForm<'_> {
    static TYPES: std::sync::LazyLock<BTreeMap<String, String>> =
        std::sync::LazyLock::new(|| BTreeMap::from([("year".into(), "int".into())]));
    LibraryForm {
        catalog: c,
        kind: "installed",
        function: "isleap",
        action: "leap",
        types: &TYPES,
    }
}
fn component() -> Component {
    Component::Form {
        target: Target {
            path: "app.py".into(),
            name: "leap".into(),
        },
        binding: "lookup".into(),
        button: None,
        clear_on_success: vec![],
        focus_on_success: None,
    }
}
fn intent() -> Intent {
    Intent::CreatePage {
        path: "app.py".into(),
        name: "home".into(),
        route: "/".into(),
        root: component(),
    }
}
const GOOD: &str = "raise RuntimeError('no imports')\ndef check(year): return year % 4 == 0\n";
#[test]
fn creates_a_real_import_and_explains_the_alias() {
    let c = catalog(GOOD);
    let p = plan_library(&Workspace::new(), &intent(), &form(&c), None).unwrap();
    assert_eq!(p.files.len(), 1);
    assert!(p.files["app.py"]
        .contains("from dates import isleap\n\nleap = hug.library.bind(isleap, year=int)"));
    assert_eq!(
        p.pages[0].root.library_target.as_deref(),
        Some("dates.isleap")
    );
    assert!(p.review.join(" ").contains("dates.years.check"));
}

#[test]
fn inserts_beside_existing_content_and_preserves_comments() {
    let c = catalog(GOOD);
    let source =
        "import hug\n\n# Reading room\n@hug.page('/')\ndef home():\n    return hug.text('Hours')\n";
    let files = Workspace::from([("app.py".into(), source.into())]);
    let p = insert_library(
        &files,
        "app.py",
        "home",
        &[],
        1,
        &component(),
        &form(&c),
        None,
    )
    .unwrap();
    let text = &p.files["app.py"];
    assert!(text.contains("# Reading room\n@hug.page('/')"));
    assert!(text.contains("hug.text('Hours')"));
    assert_eq!(
        p.pages[0].root.children[1].library_target.as_deref(),
        Some("dates.isleap")
    );
    assert_eq!(files["app.py"], source);
}
#[test]
fn rejects_missing_hidden_unsupported_and_conflicting_selections() {
    for source in [
        "def check(year, _key=1): pass",
        "def check(year:str): pass",
        "def check(year='text'): pass",
        "def check(*year): pass",
        "def check(year,other): pass",
        "@protected\ndef check(year): pass",
    ] {
        let c = catalog(source);
        assert!(
            plan_library(&Workspace::new(), &intent(), &form(&c), None).is_err(),
            "{source}"
        );
    }
    let c = catalog(GOOD);
    let files = Workspace::from([("dates.py".into(), GOOD.into())]);
    assert!(plan_library(&files, &intent(), &form(&c), None).is_err());
}
