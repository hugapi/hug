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

#[test]
fn compiled_binding_requires_a_matching_reviewed_signature_and_clear_import() {
    use hug_author::{insert_inspected_library, plan_inspected_library};
    let tmp = tempfile::tempdir().unwrap();
    fs::write(tmp.path().join("math.so"), b"never loaded").unwrap();
    let catalog = hug_source::library::browse_for(tmp.path(), "math.sqrt").unwrap();
    let selected = LibraryForm {
        catalog: &catalog,
        kind: "stdlib",
        function: "sqrt",
        action: "leap",
        types: &BTreeMap::from([("x".into(), "float".into())]),
    };
    let receipt = r#"{"version":1,"status":"inspected","target":"math.sqrt","origin":"math.sqrt","kind":"stdlib","fields":[{"name":"x","binding":"positional_only","required":true,"annotation":null}]}"#;
    let files = Workspace::new();
    let propose = |bytes: &[u8]| plan_inspected_library(&files, &intent(), &selected, bytes, None);
    let plan = propose(receipt.as_bytes()).unwrap();
    let check = |bytes: Option<&[u8]>| {
        hug_author::check_library_binding(
            &plan.files,
            "app.py",
            &plan.pages[0].root,
            &catalog,
            "stdlib",
            bytes,
        )
    };
    check(Some(receipt.as_bytes())).unwrap();
    assert!(check(None).is_err());
    assert!(plan.files["app.py"].contains("leap = hug.library.bind(sqrt, x=float)"));
    assert!(plan
        .review
        .join(" ")
        .contains("x (positional only, required)"));
    assert_eq!(
        plan.pages[0].root.library_target.as_deref(),
        Some("math.sqrt")
    );
    assert!(plan_library(&files, &intent(), &selected, None).is_err());
    for bad in [
        "".to_owned(),
        receipt.replacen("sqrt", "sin", 1),
        receipt.replace("stdlib", "installed"),
        receipt.replace("null", "\"str\""),
        receipt.replace("\"x\"", "\"private\""),
        receipt.replace("positional_only", "var_positional"),
    ] {
        assert!(propose(bad.as_bytes()).is_err());
    }
    let mut app = Workspace::from([(
        "app.py".into(),
        "import hug\n@hug.page('/')\ndef home():\n    return hug.column(hug.text('Calc'))\n".into(),
    )]);
    let insert = |files: &Workspace| {
        insert_inspected_library(
            files,
            "app.py",
            "home",
            &[],
            1,
            &component(),
            &selected,
            receipt.as_bytes(),
            None,
        )
    };
    assert!(insert(&app).unwrap().files["app.py"].contains("from math import sqrt"));
    app.insert("math.py".into(), String::new());
    assert!(insert(&app).is_err());
}

#[test]
fn reopening_rechecks_input_exposure_including_added_defaults() {
    let original = catalog(GOOD);
    let saved = plan_library(&Workspace::new(), &intent(), &form(&original), None).unwrap();
    let node = &saved.pages[0].root;
    let check = |current: &Catalog| {
        hug_author::check_library_binding(&saved.files, "app.py", node, current, "installed", None)
    };
    check(&original).unwrap();
    for change in [
        "def check(year, *, multiplier=2): return year * multiplier",
        "def check(year: str): return year",
        "def check(*, _actor, year): return year",
        "def check(date): return date",
        "@guarded\ndef check(year): return year",
    ] {
        assert!(check(&catalog(change)).is_err(), "{change}");
    }
}

#[test]
fn annotations_do_not_override_incompatible_literal_defaults() {
    for (parameter, ty, ok) in [
        ("year: bool = 1", "bool", false),
        ("year: bool = None", "bool", false),
        ("year = None", "bool", false),
        ("year: bool = 'False'", "bool", false),
        ("year: int = False", "int", false),
        ("year: float = -1", "float", true),
        ("year: str = 'text'", "str", true),
        ("year = False", "bool", true),
    ] {
        let c = catalog(&format!("def check({parameter}): return year"));
        let types = BTreeMap::from([("year".into(), ty.into())]);
        let symbol = c.callables[0].symbol.as_deref().unwrap();
        for selected in [&types, &BTreeMap::new()] {
            assert_eq!(
                hug_author::check_library_inputs(symbol, selected).is_ok(),
                ok,
                "{parameter}"
            );
        }
        let bound = LibraryForm {
            types: &types,
            ..form(&c)
        };
        assert_eq!(
            plan_library(&Workspace::new(), &intent(), &bound, None).is_ok(),
            ok,
            "{parameter}"
        );
    }
}
