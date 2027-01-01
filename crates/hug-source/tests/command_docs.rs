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
fn required_prompted_booleans_offer_both_switches_without_a_default() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    fs::write(
        root.join(file),
        r#"
raise AssertionError("never import")
import hug
from typing import Annotated
app = hug.CLI()
@app.cli
def delete(
    force: Annotated[bool, hug.Option(prompt="Delete?")],
    confirm: Annotated[bool, hug.Option(names=("--approve",), prompt="Approve?")],
    *,
    dry_run: bool,
): pass
"#,
    )
    .unwrap();
    for report in [
        command_docs(root, file).unwrap(),
        commands(root, file).unwrap(),
    ] {
        let fields = &report["commands"][0]["parameters"];
        assert_eq!(fields[0]["negative"], "--no-force");
        assert!(fields[0].get("default").is_none());
        assert_eq!(fields[1]["flag"], "--approve");
        assert!(fields[1].get("negative").is_none());
        assert!(fields[2].get("negative").is_none());
    }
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
fn help_option_is_literal_leaf_metadata() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    let script = r#"
import hug
raise AssertionError("never import")
@hug.cli(help_option=False)
def copy(force: bool = False): pass
if __name__ == "__main__":
    hug.run(copy)
"#;
    fs::write(root.join(file), script).unwrap();
    assert_eq!(
        command_docs(root, file).unwrap()["commands"][0]["help_option"],
        false
    );
    let flags = hug_source::mounted_command_completions(root, file).unwrap();
    assert!(flags["copy"].contains("--force"));
    assert!(!flags["copy"].contains("--help"));

    let group = r#"
import hug
app = hug.CLI()
@app.cli(help_option=False)
def quiet(): pass
@app.cli(help_option=True)
def normal(): pass
hug.mount(app)
"#;
    fs::write(root.join(file), group).unwrap();
    for report in [
        commands(root, file).unwrap(),
        command_docs(root, file).unwrap(),
    ] {
        let rows = report["commands"].as_array().unwrap();
        for row in rows {
            assert_eq!(row["help_option"] == false, row["name"] == "quiet");
        }
    }
    let flags = hug_source::mounted_command_completions(root, file).unwrap();
    assert!(flags["quiet"].is_empty());
    assert!(flags["normal"].contains("--help"));
    fs::write(
        root.join(file),
        "import hug\n@hug.cli(help_option=False)\ndef quiet(): pass\napp = hug.CLI()\napp.cli(help_option=True)(quiet)\n",
    )
    .unwrap();
    assert_eq!(
        commands(root, file).unwrap()["commands"][0]["help_option"],
        false
    );
    for invalid in [
        group.replace("help_option=False", "help_option=compute()"),
        group.replace("help_option=True", "help_option=1"),
        group.replace("CLI()", "CLI(help_option=False)"),
    ] {
        fs::write(root.join(file), invalid).unwrap();
        assert!(hug_source::mounted_command_completions(root, file).is_err());
    }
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

#[test]
fn rich_script_docs_follow_the_guard_without_importing_or_running() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("report.py");
    let source = r#"
import hug
raise RuntimeError("do not import")
@hug.argument("other", default_label="World")
def report(name: str, other: str = "private"):
    """[bold]Report[/bold]

    Args:
        name: First [green]name[/green]
        other: Another name
    """
    raise RuntimeError("do not run")
if __name__ == "__main__":
    hug.run(report, markup="rich")
"#;
    let private = source.replace("[bold]Report[/bold]", r"\fPrivate notes");
    fs::write(root.join(file), private).unwrap();
    let report = command_docs(root, file).unwrap();
    assert_eq!(report["commands"][0]["help"], "");
    assert!(!report.to_string().contains("Private notes"));
    assert!(!report.to_string().contains("First [green]name"));

    let marker = r#"@hug.argument("other", default_label="World")"#;
    for declaration in ["", marker, r#"@hug.cli(markup="rich")"#] {
        fs::write(root.join(file), source.replace(marker, declaration)).unwrap();
        let report = command_docs(root, file).unwrap();
        assert_eq!(report["standalone"], true);
        let command = &report["commands"][0];
        assert_eq!(command["markup"], "rich");
        assert_eq!(command["help"], "[bold]Report[/bold]");
        assert_eq!(
            command["parameters"][0]["help"],
            "First [green]name[/green]"
        );
        if declaration == marker {
            assert_eq!(command["parameters"][1]["positional"], true);
        }
        assert!(!report.to_string().contains("private"));
    }
    for invalid in [
        source.replace(marker, "@wrapper"),
        source.replace(marker, r#"@hug.cli(markup="markdown")"#),
        source.replace(
            "run(report, markup=\"rich\")",
            "run(factory(), markup=\"rich\")",
        ),
        source.replace("run(report, markup=\"rich\")", "run(report, debug=True)"),
        source.replace(
            "run(report, markup=\"rich\")",
            "run(report, markup=\"rich\")\n    hug.run(report)",
        ),
        source.replace(
            "run(report, markup=\"rich\")",
            "run(other, markup=\"rich\")",
        ),
        source.replace("run(report, markup=\"rich\")", "run_rich(report)"),
        source.replace("import hug", "import hug\nhug = other"),
    ] {
        fs::write(root.join(file), &invalid).unwrap();
        assert!(command_docs(root, file).is_err(), "{invalid}");
    }

    // Composed hug.run with explicit argv, public_choices, positional_collections and markup.
    let composed = r#"
import hug
from pathlib import Path
from typing import Literal
raise AssertionError("do not import")
def order(items: list[Path], flavor: Literal["vanilla", "chocolate"] = "vanilla"):
    """Order [bold]gelato[/bold]."""
    raise AssertionError("do not run")
if __name__ == "__main__":
    hug.run(
        order,
        argv=["a.txt"],
        positional_collections=True,
        public_choices=("flavor",),
        markup="rich",
    )
"#;
    fs::write(root.join(file), composed).unwrap();
    let report = command_docs(root, file).unwrap();
    assert_eq!(report["standalone"], true);
    let command = &report["commands"][0];
    assert_eq!(command["markup"], "rich");
    assert_eq!(command["parameters"][0]["positional"], true);
    assert_eq!(command["parameters"][1]["show_in_errors"], true);

    // Unicode public_choices parameter name and set[str] positional collection succeed statically.
    let unicode_and_set = r#"
import hug
from typing import Literal
def order(tags: set[str], café: Literal["latte", "mocha"] = "latte"):
    pass
if __name__ == "__main__":
    hug.run(order, positional_collections=True, public_choices=("café",))
"#;
    fs::write(root.join(file), unicode_and_set).unwrap();
    let report = command_docs(root, file).unwrap();
    let fields = &report["commands"][0]["parameters"];
    assert_eq!(fields[0]["positional"], true);
    assert_eq!(fields[1]["show_in_errors"], true);

    // Runtime-rejected positional_collections shapes and shadowed list are refused statically.
    for invalid_pc in [
        "import hug\ndef f(a: list[str], b: list[str]): pass\nif __name__ == '__main__':\n    hug.run(f, positional_collections=True)\n",
        "import hug\nfrom typing import Annotated\ndef f(a: Annotated[list[str], hug.Argument()], b: list[str]): pass\nif __name__ == '__main__':\n    hug.run(f, positional_collections=True)\n",
        "import hug\n@hug.argument('a')\n@hug.argument('b')\ndef f(a: list[str], b: list[str]): pass\nif __name__ == '__main__':\n    hug.run(f)\n",
        "import hug\ndef f(items: list[tuple[str, int]]): pass\nif __name__ == '__main__':\n    hug.run(f, positional_collections=True)\n",
        "import hug\ndef f(items: list[dict]): pass\nif __name__ == '__main__':\n    hug.run(f, positional_collections=True)\n",
        "import hug\ndef f(items: list[str] = []): pass\nif __name__ == '__main__':\n    hug.run(f, positional_collections=True)\n",
        "import hug\ndef f(items: list[str] = None): pass\nif __name__ == '__main__':\n    hug.run(f, positional_collections=True)\n",
        "import hug\nfrom other import list\ndef f(items: list[str]): pass\nif __name__ == '__main__':\n    hug.run(f, positional_collections=True)\n",
        "import hug\napp = hug.CLI()\n@app.cli\ndef greet(name: str): pass\nif __name__ == '__main__':\n    hug.run(app, markup='rich')\n",
    ] {
        fs::write(root.join(file), invalid_pc).unwrap();
        assert!(command_docs(root, file).is_err(), "{invalid_pc}");
    }
}

#[test]
fn published_cli_is_an_explicit_static_root() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    let source = r#"
import hug
raise AssertionError("never import")
def greet(name: str = "World"):
    """Say hello"""
    print("Hello", name)
def bye(): pass
def helper(): pass
application = hug.CLI.publish(greet, bye)
"#;
    fs::write(root.join(file), source).unwrap();
    let report = command_docs(root, file).unwrap();
    assert_eq!(report["commands"][0]["help"], "Say hello");
    assert_eq!(report["commands"].as_array().unwrap().len(), 2);
    let flags = hug_source::mounted_command_flags(root, file).unwrap();
    assert!(flags["greet"].contains("--name"));
    assert!(!flags.contains_key("helper"));
    for invalid in [
        "",
        "later",
        "greet, greet",
        "*commands",
        "helper()",
        "first=greet",
    ] {
        fs::write(root.join(file), source.replace("greet, bye", invalid)).unwrap();
        assert!(command_docs(root, file).is_err(), "{invalid}");
    }
}

#[test]
fn guarded_plain_functions_use_explicit_input_bindings() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("greet.py");
    let source = r#"
import hug
from typing import Annotated
raise AssertionError("do not import")
@hug.option("/last-name")
def greet(name: Annotated[str, hug.Argument()] = "private", last_name: str = "private"):
    """Greet a visitor."""
    raise AssertionError("do not call")
if __name__ == "__main__":
    hug.run(greet)
"#;
    for program in [
        source.to_owned(),
        source.replace("@hug.option(\"/last-name\")", "").replace(
            "last_name: str",
            r#"last_name: Annotated[str, hug.Option(names=("/last-name",))]"#,
        ),
    ] {
        fs::write(root.join(file), program).unwrap();
        let report = command_docs(root, file).unwrap();
        let command = &report["commands"][0];
        assert_eq!(command["help"], "Greet a visitor.");
        assert_eq!(command["parameters"][0]["positional"], true);
        assert_eq!(command["parameters"][1]["flag"], "/last-name");
        assert!(!report.to_string().contains("private"));
    }
    for invalid in [
        source.replace("/last-name", "/wrong"),
        source.replace("/last-name", "/last/name"),
        source.replace("def greet(", "def greet(*, "),
        source.replace("def greet(", "@wrapper\ndef greet("),
        source.replace("hug.run(greet)", "hug.run(factory())"),
    ] {
        fs::write(root.join(file), &invalid).unwrap();
        assert!(command_docs(root, file).is_err(), "{invalid}");
    }
}

#[test]
fn grouped_docs_keep_local_help_and_shared_results() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let source = r#"
import hug
from typing import Annotated
raise RuntimeError("do not import")
app = hug.CLI()
@app.cli()
@hug.option("weight", help="Local.")
def quote(weight: Annotated[float, "Mass."], *, units: Annotated[int, "Count.", hug.Range(gt=0), hug.Option(help="Pieces.")] = 1) -> Annotated[float, "Price."]:
    """Quote.

    Args:
        weight: old
    Returns:
        old price
    """
"#;
    fs::write(dir.path().join(file), source).unwrap();
    let report = command_docs(dir.path(), file).unwrap();
    let command = &report["commands"][0];
    assert_eq!(command["parameters"][0]["help"], "Local.");
    assert_eq!(command["parameters"][1]["help"], "Pieces.");
    assert_eq!(command["return_description"], "Price.");
}
