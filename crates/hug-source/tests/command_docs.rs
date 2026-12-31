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
