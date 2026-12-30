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
fn reject_dynamic_ambiguous_and_mixed_declarations() {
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
        "@app.cli()\ndef another(): pass",
    ] {
        fs::write(root.join(file), format!("{app}{extra}\n")).unwrap();
        assert!(commands(root, file).is_err(), "{extra}");
    }
}
