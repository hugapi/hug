use hug_source::{resolve, Symbol};
use std::fs;

fn inspect(code: &str) -> Symbol {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("app.py"), code).unwrap();
    resolve(dir.path(), "app.py:submit").unwrap()
}

#[test]
fn command_is_distinguishable_from_an_inferred_form_without_imports() {
    let expenses = include_str!("../../../examples/expenses/expenses.py");
    let command = inspect(expenses);
    assert_eq!(command.authored_surfaces, ["cli"]);
    assert_eq!(
        serde_json::to_value(command).unwrap()["authored_surfaces"],
        serde_json::json!(["cli"])
    );
    let ordinary = inspect(&expenses.replace("@hug.cli()", ""));
    assert!(ordinary.authored_surfaces.is_empty());
    assert!(serde_json::to_value(ordinary)
        .unwrap()
        .get("authored_surfaces")
        .is_none());
}

#[test]
fn direct_calls_and_decorators_preserve_order_and_omit_arguments() {
    let source = r#"import hug
raise RuntimeError("do not import")
@hug.get("/secret-route")
@hug.post("/secret-route", provide={"actor": secret_provider})
@hug.get("/secret-alias")
@hug.ui("/secret-ui")
@hug.cli("secret-command")
async def submit(value: int): pass
hug.stream("/secret-stream")(submit)
hug.page("/secret-page")(submit)
hug.cli()(submit)
"#;
    let symbol = inspect(source);
    assert_eq!(
        symbol.authored_surfaces,
        ["get", "post", "ui", "cli", "stream", "page"]
    );
    assert!(!serde_json::to_string(&symbol).unwrap().contains("secret"));
    let standalone = inspect("def submit(): pass\nimport hug\nhug.cli()(submit)");
    assert_eq!(standalone.authored_surfaces, ["cli"]);
}

#[test]
fn assignments_and_explicit_function_arguments_register_the_original_name() {
    let symbol = inspect(
        r#"import hug
def submit(text: str): pass
command = hug.cli("private-command")(function=submit)
saved = hug.post("/private-path", provide={"_actor": private_provider})(submit)
hug.ui("/private-ui")(function=submit)
hug.cli()(submit)
"#,
    );
    assert_eq!(symbol.authored_surfaces, ["cli", "post", "ui"]);
    assert!(!serde_json::to_string(&symbol).unwrap().contains("private"));
}

#[test]
fn ambiguous_or_indirect_calls_do_not_prove_an_authored_surface() {
    for source in [
        "import other as hug\n@hug.cli()\ndef submit(): pass",
        "import hug as h\n@h.cli()\ndef submit(): pass",
        "@hug.cli()\ndef submit(): pass\nimport hug",
        "import hug\nif flag: hug = other\n@hug.cli()\ndef submit(): pass",
        "import hug\nhug.cli = other\n@hug.cli()\ndef submit(): pass",
        "import hug\nfrom plugin import *\n@hug.cli()\ndef submit(): pass",
        "import hug\n@hug.form()\ndef submit(): pass",
        "import hug\ndef submit(): pass\nif flag: hug.cli()(submit)",
        "import hug\ndef submit(): pass\ncommand = hug.cli()\ncommand(submit)",
        "import hug\ndef submit(): pass\ndef setup(): hug.cli()(submit)",
        "import hug\ndef submit(): pass\nhug.cli()(other.submit)",
        "import hug\ndef submit(): pass\ncommand = hug.cli()(other=submit)",
        "import hug\ndef submit(): pass\ncommand = hug.cli()(submit, function=submit)",
        "import hug\ndef submit(): pass\ncommand = hug.cli()(function=submit, **more)",
        "import hug\ndef submit(): pass\ncommand = hug.cli()(*args)",
        "import hug\ndef submit(): pass\ncommand = hug.cli()(function=submit)\nif flag: submit = other",
        "import hug\ndef submit(): pass\ncommand = wrap(hug.cli()(function=submit))",
        "import hug\ndef submit(): pass\nif flag: command = hug.cli()(function=submit)",
        "import hug\nhug.cli()(submit)\ndef submit(): pass",
    ] {
        assert!(inspect(source).authored_surfaces.is_empty(), "{source}");
    }
}
