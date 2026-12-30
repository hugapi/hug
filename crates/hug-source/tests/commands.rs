use hug_source::{check, commands};
use std::{fs, path::Path};

#[test]
fn inspect_composed_functions_without_importing() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    fs::write(
        root.join(file),
        "import hug\nfrom ops import check as verify\napp=hug.Group()\napp.include(verify)\n",
    )
    .unwrap();
    fs::write(root.join("ops.py"),"import hug\nfrom fields import Strict\nraise AssertionError\n@hug.cli(result='status',defaults={'strict':False})\ndef check(strict: Strict=True): check = 1; raise AssertionError\n").unwrap();
    fs::write(root.join("fields.py"),"from typing import Annotated\nfrom hug import Option\nStrict=Annotated[bool,Option('-s',negative='--relaxed')]\n").unwrap();
    let report = commands(root, file).unwrap();
    let cmd = &report["commands"][0];
    assert_eq!(cmd["name"], "check");
    assert_eq!(cmd["result"], "status");
    assert_eq!(cmd["parameters"][0]["negative"], "--relaxed");
    assert_eq!(cmd["parameters"][0]["default"], false);
    assert!(check(&root.join(file)).unwrap().is_empty());
    fs::write(root.join("fields.py"), "Strict=compute()").unwrap();
    assert!(commands(root, file).is_err());
    assert!(check(&root.join(file))
        .unwrap()
        .iter()
        .any(|d| d.code == "HUG-GROUP-001"));
}

#[test]
fn reject_dynamic_and_ambiguous_declarations() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    let app = "import hug\napp=hug.Group()\n@hug.cli()\ndef run(value: str='private'): pass\napp.include(run)\n";
    fs::write(root.join(file), app).unwrap();
    assert!(!commands(root, file)
        .unwrap()
        .to_string()
        .contains("private"));
    for extra in [
        "run=other",
        "app.include(*extra)",
        "app.include(run)",
        "app.cli(run)",
    ] {
        fs::write(root.join(file), format!("{app}{extra}\n")).unwrap();
        assert!(commands(root, file).is_err(), "{extra}");
    }
}

#[test]
fn group_defaults_and_plain_commands_are_visible_without_imports() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    fs::write(root.join("ops.py"),"raise AssertionError\ndef check() -> bool: return False\ndef ready() -> bool: return True\ndef save() -> str: return 'ok'\n").unwrap();
    let app = r#"import hug
from ops import check, ready, save
app = hug.Group(cli_result="status")
child = hug.Group("sub", cli_result="silent")
app.cli(check, ready)
child.cli(save)
app.include(child)
app.cli("query", output="json")(check)
@app.cli(result="data")
def count() -> int: return 2
"#;
    fs::write(root.join(file), app).unwrap();
    let report = commands(root, file).unwrap();
    let rows = report["commands"].as_array().unwrap();
    let labels: Vec<_> = rows
        .iter()
        .map(|c| {
            (
                c["name"].as_str().unwrap(),
                c["result"].as_str().unwrap(),
                c["result_source"].as_str().unwrap(),
            )
        })
        .collect();
    assert_eq!(
        labels,
        [
            ("check", "status", "app"),
            ("ready", "status", "app"),
            ("sub save", "silent", "child"),
            ("query", "data", "output"),
            ("count", "data", "command")
        ]
    );
    assert!(check(&root.join(file)).unwrap().is_empty());
    for invalid in ["compute()", "'bad'"] {
        fs::write(root.join(file), app.replace("\"status\"", invalid)).unwrap();
        assert!(commands(root, file).is_err());
    }
}

#[test]
fn inherited_status_diagnostic_precedes_execution() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    for annotation in ["int", "'int'"] {
        fs::write(root.join(file),format!("import hug\napp=hug.Group(cli_result='status')\ndef count() -> {annotation}: raise AssertionError\napp.cli(count)\n")).unwrap();
        let findings = check(&root.join(file)).unwrap();
        assert!(findings.iter().any(|d| d.code == "HUG-CLI-001"
            && d.reason.contains("count")
            && d.reason.contains("app")
            && d.correction.contains("data")));
        assert!(commands(root, file).unwrap_err().contains("requires bool"));
    }
}

#[test]
fn package_exports_are_bounded_and_unambiguous() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    let package = root.join("ops");
    fs::create_dir(&package).unwrap();
    fs::write(
        root.join(file),
        "import hug\nfrom ops import check\napp=hug.Group()\napp.cli(check)\n",
    )
    .unwrap();
    let init = package.join("__init__.py");
    let valid = "raise AssertionError\nfrom .impl import verify as check\n";
    fs::write(&init, valid).unwrap();
    fs::write(package.join("impl.py"),"from typing import Annotated\nimport hug\n@hug.cli(result='status')\ndef verify(quiet:Annotated[bool,hug.Option(default=False)]=True)->bool:raise AssertionError\n").unwrap();
    let report = commands(root, file).unwrap();
    let cmd = &report["commands"][0];
    assert_eq!(cmd["name"], "verify");
    assert_eq!(cmd["result"], "status");
    assert_eq!(cmd["parameters"][0]["default"], false);
    assert_eq!(cmd["parameters"][0]["default_source"], "option");
    for bad in [
        "from . import check",
        "from .impl import *",
        "from .impl import verify as check\ncheck=other",
        "from .loop import check",
    ] {
        fs::write(package.join("loop.py"), "from . import check").unwrap();
        fs::write(&init, bad).unwrap();
        assert!(commands(root, file).is_err(), "{bad}");
    }
    fs::write(&init, valid).unwrap();
    fs::write(root.join("ops.py"), "def check():pass").unwrap();
    assert!(commands(root, file).is_err());
}

#[test]
fn signed_defaults_and_wrapped_declarations() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("app.py");
    fs::write(&file,"import hug\nfrom typing import Annotated\napp=hug.Group()\n@app.cli(defaults={'rate':+1.5})\ndef run(n:Annotated[int,hug.Option(default=-5)]=3,rate:float=0.0,offset:float=-2.25): pass\n").unwrap();
    let report = commands(dir.path(), &file).unwrap();
    let fields = &report["commands"][0]["parameters"];
    assert_eq!(fields[0]["default"], -5);
    assert_eq!(fields[1]["default"], 1.5);
    assert_eq!(fields[2]["default"], -2.25);
    assert!(check(&file).unwrap().is_empty());
    fs::write(&file,"import hug\napp=hug.Group()\n@wrap\n@hug.cli(provide={'_a':deny},result='status')\ndef run(_a=None)->bool: pass\napp.cli(run)\n").unwrap();
    assert!(commands(dir.path(), &file).unwrap_err().contains("wrapper"));
}

#[test]
fn competing_absolute_imports_and_external_policies_are_unresolved() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fs::create_dir(root.join("sub")).unwrap();
    let entry = Path::new("sub/app.py");
    fs::write(
        root.join(entry),
        "import hug\nfrom ops import run\napp=hug.Group(cli_result='status')\napp.cli(run)\n",
    )
    .unwrap();
    fs::write(root.join("sub/ops.py"), "def run() -> bool: return True").unwrap();
    assert!(commands(root, entry).is_ok());
    fs::write(root.join("ops.py"), "def run() -> int: return 1").unwrap();
    assert!(commands(root, entry)
        .unwrap_err()
        .contains("Ambiguous command import"));
    fs::remove_file(root.join("ops.py")).unwrap();
    fs::write(root.join("sub/impl.py"), "def run() -> bool: return True").unwrap();
    fs::write(
        root.join("sub/ops.py"),
        "import hug\nfrom impl import run\nhug.cli(result='silent')(run)\n",
    )
    .unwrap();
    assert!(commands(root, entry).unwrap_err().contains("external CLI"));
}
