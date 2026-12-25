use hug_author::{
    attach_page, plan, propose, reconcile, Component, ImpactKind, Intent, Target, Workspace,
};

const SOURCE: &str = "def quote(weight: float): return weight";
fn request(path: &str) -> (Intent, Target) {
    let target = Target {
        path: path.into(),
        name: "quote".into(),
    };
    (
        Intent::CreatePage {
            path: "app.py".into(),
            name: "home".into(),
            route: "/".into(),
            root: Component::Form {
                target: target.clone(),
                binding: "price".into(),
                button: None,
                clear_on_success: vec![],
                focus_on_success: None,
            },
        },
        target,
    )
}

#[test]
fn bootstrap_and_worker_collisions_block_proposals_and_attachments() {
    for module in [
        "time.py",
        "sys.py",
        "builtins.py",
        "os.py",
        "abc.py",
        "typing.py",
        "inspect.py",
        "datetime.py",
        "pathlib.py",
        "TIME.py",
    ] {
        let (intent, target) = request(module);
        let mut files = Workspace::from([(module.into(), SOURCE.into())]);
        assert!(plan(&files, &intent).is_err(), "{module}");
        assert!(propose(&files, "app.py", "home", "/", &[target]).is_err());
        files.insert("app.py".into(), "import hug\n".into());
        assert!(attach_page(&files, &intent).is_err());
    }
}

#[test]
fn package_and_extension_precedence_is_conservative_across_platforms() {
    let (intent, _) = request("cost.py");
    for name in [
        "cost.so",
        "cost.cp312-win_amd64.pyd",
        "COST.abi3.SO",
        "cost/__init__.pyc",
        "cost/__init__.so",
        "cost\\__init__.PY",
        "cost/__init__.cpython-312-x86_64-linux-gnu.so",
    ] {
        let files = Workspace::from([
            ("cost.py".into(), SOURCE.into()),
            (name.into(), "never-read-bytecode".into()),
        ]);
        let errors = plan(&files, &intent).expect_err(name);
        assert!(!errors.join("").contains("never-read-bytecode"));
    }
    let files = Workspace::from([
        ("cost.py".into(), SOURCE.into()),
        ("cost/README.md".into(), "notes".into()),
        ("other/cost.so".into(), "".into()),
    ]);
    assert!(plan(&files, &intent).is_ok());
}

#[test]
fn adding_a_module_cannot_replace_an_import_of_its_own_name() {
    for before in [
        "import app",
        "import app.widgets as widget",
        "from app import price",
        "def existing():\n    import app",
    ] {
        let files = Workspace::from([("cost.py".into(), format!("{before}\n{SOURCE}"))]);
        let (intent, _) = request("cost.py");
        let error = plan(&files, &intent).unwrap_err().join(" ");
        assert!(error.contains("imports app"), "{error}");
    }
    let files = Workspace::from([("cost.py".into(), format!("import apple as app\n{SOURCE}"))]);
    assert!(plan(&files, &request("cost.py").0).is_ok());
    let relative = Workspace::from([(
        "cost.py".into(),
        format!("from .rates import rate\n{SOURCE}"),
    )]);
    assert!(plan(&relative, &request("cost.py").0).is_err());
}

#[test]
fn imported_signature_impacts_require_unambiguous_origins() {
    let old = Workspace::from([("app.py".into(),"import hug\nfrom cost import quote\n@hug.page('/')\ndef home(): return hug.form(quote)".into()),("cost.py".into(),SOURCE.into())]);
    let mut new = old.clone();
    new.insert("cost.py".into(), SOURCE.replace("float", "str"));
    assert!(matches!(
        reconcile(&old, &new).impacts[0].kind,
        ImpactKind::ControlChanged { .. }
    ));
    new.insert("cost.pyd".into(), String::new());
    assert_eq!(reconcile(&old, &new).impacts[0].kind, ImpactKind::Review);
    let local = Workspace::from([(
        "time.py".into(),
        format!("import hug\n{SOURCE}\n@hug.page('/')\ndef home(): return hug.form(quote)"),
    )]);
    assert!(reconcile(&local, &local).impacts.is_empty());
}
