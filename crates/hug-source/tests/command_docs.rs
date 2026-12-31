use hug_source::{command_docs, commands};
use serde_json::json;
use std::{fs, path::Path};

#[test]
fn grouped_docs_preserve_inspection_and_default_privacy() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    fs::write(
        root.join(file),
        r#"
raise AssertionError("never import")
import hug
app = hug.CLI(cli_help="Demo App", epilog="The end", markup="markdown")
@app.cli
def top():
    """Top command"""
sub = hug.CLI("sub")
@hug.option("name", default_label="World")
def hello(name: str = "private", age: int = 0):
    """Say Hello

    Args:
        age: Age of the user
    """
@hug.argument(help="The name", default_label="World")
def hi(user: str = "private"):
    """Say Hi\fInternal note"""
def bye():
    pass
sub.cli(hello, hi, bye)
app.include(sub)
"#,
    )
    .unwrap();
    let report = command_docs(root, file).unwrap();
    assert_eq!(
        report["groups"],
        json!([
            {"name":"","help":"Demo App","epilog":"The end","markup":"markdown","hidden":false},
            {"name":"sub","help":"","epilog":"","markup":"markdown","hidden":false}
        ])
    );
    assert!(report.get("standalone").is_none());
    let hello = &report["commands"][1];
    assert_eq!(hello["name"], "sub hello");
    assert_eq!(hello["help"], "Say Hello");
    assert_eq!(hello["markup"], "markdown");
    assert_eq!(hello["parameters"][0]["default_label"], "World");
    assert_eq!(hello["parameters"][0]["default"], json!({"hidden":true}));
    assert_eq!(hello["parameters"][1]["help"], "Age of the user");
    assert_eq!(hello["parameters"][1]["default"], 0);
    let hi = &report["commands"][2];
    assert_eq!(hi["help"], "Say Hi");
    assert_eq!(hi["parameters"][0]["positional"], true);
    assert_eq!(hi["parameters"][0]["default_label"], "World");
    assert!(!report.to_string().contains("private"));
    let inspect = commands(root, file).unwrap();
    assert!(inspect.get("groups").is_none());
    assert!(!inspect.to_string().contains("Age of the user"));
    assert!(inspect["commands"][1].get("help").is_none());
}

#[test]
fn standalone_requires_a_direct_guarded_run() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    let source = r#"
import hug
@hug.cli(markup="rich")
@hug.argument("user_2", default_label="World")
def hello(user_1: str, user_2: str = "private", force: bool = False):
    """Say [bold]Hello[/bold]

    Args:
        user_1: First user
        force: Force the message
    """
    raise AssertionError
if __name__ == "__main__":
    hug.run(hello)
"#;
    fs::write(root.join(file), source).unwrap();
    let report = command_docs(root, file).unwrap();
    assert_eq!(report["standalone"], true);
    let cmd = &report["commands"][0];
    assert_eq!(cmd["markup"], "rich");
    assert_eq!(cmd["help"], "Say [bold]Hello[/bold]");
    assert_eq!(cmd["parameters"][0]["help"], "First user");
    assert_eq!(cmd["parameters"][1]["positional"], true);
    assert_eq!(cmd["parameters"][2]["help"], "Force the message");
    assert_eq!(cmd["parameters"][2]["negative"], "--no-force");
    for invalid in [
        "hug.run(get())",
        "hug.run(other)",
        "hug.run(hello, extra=True)",
        "hug.run(hello)\n    hug.run(other)",
    ] {
        fs::write(root.join(file), source.replace("hug.run(hello)", invalid)).unwrap();
        assert!(command_docs(root, file).is_err());
    }
}

#[test]
fn docs_propagate_hidden_ancestors_and_reject_dynamic_settings() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    let source = r#"
import hug
app = hug.CLI()
branch = hug.CLI("branch", hidden=True)
leaf = hug.CLI("leaf")
@leaf.cli(help="Visible text", epilog="End", markup="rich", hidden=False)
@hug.option(hidden=True)
def run(flag: bool=False):
    """Overridden"""
branch.include(leaf)
app.include(branch)
"#;
    fs::write(root.join(file), source).unwrap();
    let report = command_docs(root, file).unwrap();
    assert_eq!(report["groups"][2]["name"], "branch leaf");
    assert_eq!(report["groups"][2]["hidden"], true);
    let cmd = &report["commands"][0];
    assert_eq!(cmd["help"], "Visible text");
    assert_eq!(cmd["epilog"], "End");
    assert_eq!(cmd["hidden"], true);
    assert_eq!(cmd["parameters"][0]["hidden"], true);
    assert!(commands(root, file).is_err());
    for key in ["True", "False", "\"Visible text\"", "\"End\"", "\"rich\""] {
        fs::write(root.join(file), source.replace(key, "get_value()")).unwrap();
        assert!(command_docs(root, file).is_err());
    }
    fs::write(root.join(file), "def run(): pass").unwrap();
    assert!(command_docs(root, file)
        .unwrap_err()
        .contains("No Hug CLI application found"));
    fs::write(root.join(file), "import hug\na=hug.CLI()\nb=hug.CLI()").unwrap();
    assert!(command_docs(root, file)
        .unwrap_err()
        .contains("one console root"));
}

#[test]
fn launcher_exposes_only_visible_command_paths_and_flags() {
    use std::collections::{BTreeMap, BTreeSet};

    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    let source = r#"
import hug
raise AssertionError("never import")
@hug.cli()
@hug.option("private", hidden=True)
def hello(person: str, name: str = "secret", formal: bool = False, private: int = 0):
    pass
@hug.cli(hidden=True)
def internal(token: str = "secret"): pass
@hug.cli("goodbye")
def bye(): pass
"#;
    let expected = BTreeMap::from([
        (
            "hello".to_owned(),
            BTreeSet::from([
                "--name".to_owned(),
                "--formal".to_owned(),
                "--no-formal".to_owned(),
            ]),
        ),
        ("goodbye".to_owned(), BTreeSet::new()),
    ]);
    fs::write(root.join(file), source).unwrap();
    assert_eq!(
        hug_source::mounted_command_flags(root, file).unwrap(),
        expected
    );

    let group = source
        .replace("import hug", "import hug\napp = hug.CLI()")
        .replace("@hug.cli", "@app.cli");
    let mounted = format!(
        r#"{group}
sub = hug.CLI("private", hidden=True)
@sub.cli
def hidden(value: int = 1): pass
app.include(sub)
hug.mount(app)
"#
    );
    fs::write(root.join(file), mounted).unwrap();
    assert_eq!(
        hug_source::mounted_command_flags(root, file).unwrap(),
        expected
    );
    for other in [
        "",
        "hug.mount(missing)",
        "hug.mount(app, cli=False)",
        "hug.mount(app)\nhug.mount(app)",
        "hug.mount(select())",
        "hug.mount(app)\nif flag:\n    hug.mount(other)",
        "hug.mount(app)\n@app.cli\ndef late(): pass",
        "app = other\nhug.mount(app)",
        "if flag:\n    hug.mount(app)",
    ] {
        fs::write(root.join(file), format!("{group}\n{other}\n")).unwrap();
        assert!(
            hug_source::mounted_command_flags(root, file).is_err(),
            "{other}"
        );
    }
}

#[test]
fn launcher_rejects_external_and_ambiguous_bindings() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().join("project");
    fs::create_dir(&root).unwrap();
    let file = Path::new("app.py");
    let source = "import hug\n@hug.cli()\ndef hello(name: str = 'world'): pass\n";
    fs::write(dir.path().join(file), source).unwrap();
    assert!(hug_source::mounted_command_flags(&root, Path::new("../app.py")).is_err());
    assert!(hug_source::mounted_command_flags(&root, &dir.path().join(file)).is_err());
    for extra in [
        "hello = replacement",
        "hug = other",
        "app = hug.CLI()\nhug.mount(app)",
    ] {
        fs::write(root.join(file), format!("{source}{extra}\n")).unwrap();
        assert!(
            hug_source::mounted_command_flags(&root, file).is_err(),
            "{extra}"
        );
    }
}

#[test]
fn launcher_uses_scalar_defaults_only_for_explicit_commands() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("cli.py");
    let root = dir.path();
    let app = "import hug\n@hug.cli()\ndef hello(name='World', formal=False): pass\n";
    fs::write(root.join(file), app).unwrap();
    let commands = hug_source::mounted_command_flags(root, file).unwrap();
    assert_eq!(
        commands["hello"]
            .iter()
            .map(String::as_str)
            .collect::<Vec<_>>(),
        ["--formal", "--name", "--no-formal"]
    );
    for other in [
        app.replace("'World'", "factory()"),
        app.replace("@hug.cli()", ""),
    ] {
        fs::write(root.join(file), other).unwrap();
        assert!(hug_source::mounted_command_flags(root, file).is_err());
    }
}
