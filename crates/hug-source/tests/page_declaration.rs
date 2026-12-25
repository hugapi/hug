use hug_source::{discover_file, has_page_declaration, pages};
use std::fs;

#[test]
fn application_registration_is_independent_of_public_target_selection() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path().join("app.py");
    for registration in [
        "@hug.page('/')\ndef home(): return hug.text('Hello')",
        "@hug.page('/review')\nasync def _home(): return custom_layout()",
        "def _home(): pass\nhug.page('/')(function=_home)",
        "@hug.page(route(), provide=policy())\ndef home(*, _actor): return render(_actor)",
    ] {
        let code = format!(
            "import hug\n__all__ = ['quote']\ndef quote(x: int): return x\nraise RuntimeError('never import')\n{registration}\n"
        );
        fs::write(&path, code).unwrap();
        assert!(has_page_declaration(&path).unwrap(), "{registration}");
        let targets = discover_file(root.path(), &path).unwrap();
        assert_eq!(targets.len(), 1);
        assert_eq!(targets[0].name, "quote");
        assert!(pages(&path).unwrap().is_empty());
    }
}

#[test]
fn an_opaque_body_and_repeated_imports_keep_the_page_declaration() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path().join("app.py");
    fs::write(
        &path,
        "import hug\n@hug.page('/')\ndef home():\n    if enabled(): return compose()\n    return other()\nimport hug\n",
    )
    .unwrap();
    assert_eq!(pages(&path).unwrap().len(), 1);
    assert!(has_page_declaration(&path).unwrap());
}

#[test]
fn lifespan_globals_leave_a_page_launchable_without_claiming_binding_evidence() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path().join("app.py");
    fs::write(
        &path,
        r#"import hug
@hug.page("/")
def home():
    return hug.heading("Home")
@hug.lifespan
def startup():
    globals()["theme"] = "blue"
    yield
"#,
    )
    .unwrap();
    assert_eq!(pages(&path).unwrap().len(), 1);
    assert!(has_page_declaration(&path).unwrap());
    let targets = discover_file(root.path(), &path).unwrap();
    assert!(targets[0].authored_surfaces.is_empty());
}

#[test]
fn ignores_unrelated_calls_and_mentions() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path().join("app.py");
    for code in [
        "import hug\n# @hug.page('/')\ndef demo(): return 'hug.page()'",
        "import hug\n@hug.ui('/')\ndef demo(): pass",
        "import hug\n@other.page('/')\ndef demo(): pass",
        "import hug\nhug = other\n@hug.page('/')\ndef demo(): pass",
        "import hug\ndef demo():\n    @hug.page('/')\n    def child(): pass",
    ] {
        fs::write(&path, code).unwrap();
        assert!(!has_page_declaration(&path).unwrap(), "{code}");
    }
}

#[test]
fn uses_script_decoding_and_reports_parse_errors() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path().join("app.py");
    fs::write(&path, b"\xef\xbb\xbfdef quote(): pass\n").unwrap();
    assert!(!has_page_declaration(&path).unwrap());
    fs::write(
        &path,
        b"# coding: latin-1\nimport hug\n__all__=[]\n@hug.page('/')\ndef home(): return hug.text('caf\xe9')",
    )
    .unwrap();
    assert!(has_page_declaration(&path).unwrap());
    fs::write(&path, "import hug\n@hug.page(\n").unwrap();
    assert!(has_page_declaration(&path).is_err());
}
