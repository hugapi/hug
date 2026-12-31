use hug_source::{resolve, Symbol};
use std::fs;

fn inspect(code: &str) -> Symbol {
    let dir = tempfile::tempdir().unwrap();
    fs::write(dir.path().join("app.py"), code).unwrap();
    resolve(dir.path(), "app.py:submit").unwrap()
}

#[test]
fn required_private_parameters_do_not_leak_into_public_descriptions() {
    for (parameters, required) in [
        ("_internal, /, title: str", true),
        ("title: str, _internal", true),
        ("title: str, *, _internal", true),
        ("title: str, *, _internal=None", false),
    ] {
        let symbol = inspect(&format!("def submit({parameters}): pass"));
        assert_eq!(symbol.requires_private_input, required);
        let public = serde_json::to_string(&symbol).unwrap();
        assert!(!public.contains("_internal"));
        assert!(!public.contains("requires_private_input"));
    }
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
fn repeated_plain_imports_preserve_page_evidence_without_granting_edit_access() {
    let source =
        "import hug\n@hug.page('/returns')\ndef submit(): return hug.text('Returns')\nimport hug\n";
    assert_eq!(inspect(source).authored_surfaces, ["page"]);
    let pages = hug_source::pages_from_text(std::path::Path::new("app.py"), source).unwrap();
    assert_eq!(pages[0].route.as_deref(), Some("/returns"));
    assert!(pages[0].route_span.is_none());
    let calls = "import os, hug\ndef submit(): pass\nimport hug\nhug.cli()(submit)";
    assert_eq!(inspect(calls).authored_surfaces, ["cli"]);
}

#[test]
fn repeated_imports_do_not_excuse_uncertain_bindings_or_a_late_first_import() {
    for statement in [
        "import other as hug",
        "import hug.tools",
        "from plugin import *",
        "if flag: import hug",
        "hug.page = other",
        "del hug",
        "exec(code)",
    ] {
        let source = format!(
            "import hug\n@hug.page('/returns')\ndef submit(): pass\n{statement}\nimport hug"
        );
        assert!(inspect(&source).authored_surfaces.is_empty(), "{source}");
    }
    let late = "@hug.page('/returns')\ndef submit(): pass\nimport hug\nimport hug";
    assert!(inspect(late).authored_surfaces.is_empty());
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

#[test]
fn local_groups_and_method_factories_are_authored_even_without_mount() {
    let source = "import hug\nitems = hug.Group()\n@items.route('PUT', '/items')\ndef submit(): pass\nitems.delete('/items')(submit)\n";
    assert_eq!(inspect(source).authored_surfaces, ["put", "delete"]);
    assert_eq!(
        inspect("import hug\n@hug.route(method, '/items')\ndef submit(): pass").authored_surfaces,
        ["route"]
    );
    assert!(
        inspect("import hug\nother = dict()\ndef submit(): pass\nother.get('/items')(submit)")
            .authored_surfaces
            .is_empty()
    );
}

#[test]
fn only_literal_requirement_names_and_scopes_are_visible_without_imports() {
    let code = r#"import hug
raise Exception("never import")
shop = hug.auth.oauth2(secret_verifier, name="Shop", authorization_url="/secret", token_url="/secret", scopes={"inventory:read": "secret"})
guard = hug.auth.bearer(secret_verifier)
app = hug.Group(requires=guard)
@app.get("/secret", requires=(shop.require("inventory:read"), unrelated.require("private")))
def submit(): pass
"#;
    let symbol = inspect(code);
    let snapshot = serde_json::to_value(&symbol).unwrap();
    assert_eq!(
        snapshot["authored_security"],
        serde_json::json!([
            {"scheme": "Bearer", "scopes": []},
            {"scheme": "Shop", "scopes": ["inventory:read"]}
        ])
    );
    assert!(!snapshot.to_string().contains("secret"));
    assert!(!snapshot.to_string().contains("private"));
    for variant in [
        format!("{code}\nshop = other"),
        code.replace("shop.require(\"inventory:read\")", "shop.require(dynamic)"),
    ] {
        assert_eq!(inspect(&variant).authored_security.len(), 1);
    }
    assert!(inspect(&format!("{code}\nhug = other"))
        .authored_security
        .is_empty());
}

#[test]
fn group_setup_is_private_unless_it_also_has_an_authored_surface() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let path = root.join("demo.py");
    for declaration in [
        "app = hug.CLI()\n@app.callback\ndef setup(x: int = 1): pass",
        "def setup(x: int = 1): pass\napp = hug.CLI()\napp.callback(setup)",
        "def setup(x: int = 1): pass\nprepare = setup\napp = hug.CLI()\napp.callback(prepare)",
        "def setup(x: int = 1): pass\napp = hug.CLI()\napp.include(hug.commands(setup))",
        "def setup(x: int = 1): pass\napp = hug.commands(setup)",
        "def setup(x: int = 1): pass\napp = hug.commands(callback=setup)",
        "def setup(x: int = 1): pass\napp = hug.CLI(callback=setup)",
        "def setup(x: int = 1): pass\napp = hug.Group(callback=setup)",
        "def setup(x: int = 1): pass\napp = hug.CLI()\n@app.cli(callback=setup)\ndef other(): pass",
    ] {
        let source =
            format!("import hug\nraise AssertionError\n{declaration}\n@app.cli\ndef run(): pass\n");
        fs::write(&path, &source).unwrap();
        let symbols = hug_source::discover_file(root, &path).unwrap();
        assert!(symbols.iter().all(|s| s.name != "setup"), "{source}");
        assert_eq!(
            resolve(root, "demo.py:run").unwrap().authored_surfaces,
            ["cli"]
        );
        for target in ["setup", "demo.setup", "demo.py:setup"] {
            assert!(resolve(root, target).is_err(), "{source}");
        }
        let local = hug_source::resolve_local(root, "demo.py:setup").unwrap();
        assert!(
            !local.public && !local.library_bindable && !local.example_eligible,
            "{source}"
        );
        fs::write(&path, format!("{source}app.cli(setup)\n")).unwrap();
        assert_eq!(
            resolve(root, "demo.py:setup").unwrap().authored_surfaces,
            ["cli"]
        );
    }
}

#[test]
fn unrelated_callback_methods_do_not_hide_functions() {
    let source =
        "import hug\napp = other.CLI()\n@app.callback\ndef submit(): pass\napp.callback(submit)\n";
    assert!(inspect(source).public);
}

#[test]
fn imported_group_constructors_only_withhold_setup_from_inference() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    for declaration in [
        "from hug import commands\napp = commands()\napp.include(commands(setup))",
        "from hug import commands as make\napp = make(setup)",
        "from hug import CLI\napp = CLI(callback=setup)",
        "from hug import CLI as App\napp = App()\napp.callback(setup)",
        "from hug import Group\napp = Group(callback=setup)",
        "from hug import Group as Team\napp = Team(callback=setup)",
        "from hug import commands\napp = commands()\nchild = commands()\napp.include(child)\n@child.callback\ndef setup(x: int = 1): pass",
    ] {
        let definition = if declaration.contains("def setup") { "" } else { "def setup(x: int = 1): pass" };
        let source = format!("{definition}\n{declaration}\n@app.cli\ndef run(): pass\n");
        fs::write(root.join("demo.py"), &source).unwrap();
        assert!(resolve(root, "demo.py:setup").is_err(), "{source}");
        assert!(!hug_source::resolve_local(root, "demo.py:setup").unwrap().public, "{source}");
        assert!(resolve(root, "demo.py:run").unwrap().authored_surfaces.is_empty(), "{source}");
    }
}
