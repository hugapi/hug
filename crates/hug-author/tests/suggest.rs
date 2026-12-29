use hug_author::suggest::suggest;
use hug_source::{discover_file, Symbol};
use std::{fs, path::Path};

fn example(name: &str) -> Vec<Symbol> {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../examples");
    discover_file(&root, Path::new(name)).unwrap()
}

fn fixture(source: &str) -> Vec<Symbol> {
    let root = tempfile::tempdir().unwrap();
    fs::write(root.path().join("example.py"), source).unwrap();
    let symbols = discover_file(root.path(), Path::new("example.py")).unwrap();
    assert_eq!(fs::read_dir(root.path()).unwrap().count(), 1);
    symbols
}

#[test]
fn saved_command_registration_stays_out_of_form_suggestions() {
    let symbols =
        fixture("import hug\ndef submit(value: int): pass\ncommand = hug.cli()(function=submit)\n");
    let suggestions = suggest(&symbols);
    let [command] = suggestions.candidates.as_slice() else {
        panic!("expected one existing command");
    };
    assert_eq!(command.kind, "authored");
    assert_eq!(command.authored_surfaces, ["cli"]);
    assert!(command.layout.is_none());
}

#[test]
fn board_groups_by_name_without_creating_bindings() {
    let mut source = example("board/board.py");
    let result = suggest(&source);
    let [form, page, read] = result.candidates.as_slice() else {
        panic!()
    };
    assert_eq!(
        (form.name.as_str(), form.kind, form.layout),
        ("create_post", "form", Some("column"))
    );
    assert_eq!(
        (form.controls[0].control, form.controls[1].control),
        ("email", "text")
    );
    assert_eq!(page.kind, "authored");
    assert_eq!(page.authored_surfaces, ["page"]);
    assert_eq!((read.kind, read.layout), ("read", Some("paged_list")));
    assert!(!read.unknowns.is_empty());
    assert_eq!(result.relationships.len(), 1);
    assert_eq!(
        result.relationships[0].members,
        ["create_post", "recent_posts"]
    );
    let encoded = serde_json::to_string(&result).unwrap();
    source.reverse();
    assert_eq!(encoded, serde_json::to_string(&suggest(&source)).unwrap());
    for term in [
        "refresh_on",
        "_email",
        "sqlite",
        "board.py",
        "submit",
        "permission",
        "provide\":",
    ] {
        assert!(!encoded.contains(term), "{term}");
    }
    source
        .iter_mut()
        .find(|s| s.name == "recent_posts")
        .unwrap()
        .path = "different.py".into();
    assert!(suggest(&source).relationships.is_empty());
}

#[test]
fn choices_and_defaults_are_not_copied_into_proposals() {
    let source = fixture(
        r#"from typing import Literal
raise RuntimeError('never import')
Tool = Literal["canary1", "canary2"]
def lend(tool: Tool, slip: int, active: bool = True, note: str = "canary3", _actor: str = "canary4"):
    """canary5"""
def other(password: str = "canary6"): pass
def pending(item: Unresolved): pass
def erase(): pass
def _hidden(): pass
"#,
    );
    let result = suggest(&source);
    let [erase, lend, other, pending] = result.candidates.as_slice() else {
        panic!()
    };
    assert_eq!(
        lend.controls.iter().map(|c| c.control).collect::<Vec<_>>(),
        ["select", "number", "checkbox", "text"]
    );
    assert!(lend.controls[1].required);
    assert!(!lend.controls[2].required);
    assert!(lend.controls.iter().all(|c| !c.reason.is_empty()));
    for item in [erase, other, pending] {
        assert_eq!(item.kind, "review");
        assert!(item.layout.is_none());
    }
    let encoded = serde_json::to_string(&result).unwrap();
    for term in ["canary", "_actor", "password", "Unresolved", "_hidden"] {
        assert!(!encoded.contains(term), "{term}");
    }
}

#[test]
fn duplicate_and_authored_functions_stay_out_of_automatic_layouts() {
    let source = example("expenses/expenses.py");
    let result = suggest(&source);
    assert_eq!(result.candidates.len(), 4);
    assert!(result
        .candidates
        .iter()
        .all(|c| c.kind == "authored" && c.layout.is_none()));
    let mut ambiguous = example("shipping/file.py");
    ambiguous.extend(example("express/file.py"));
    let result = suggest(&ambiguous);
    assert!(result.candidates.is_empty());
    assert!(result.unknowns.iter().any(|q| q.contains("Duplicate")));
}

#[test]
fn reader_spelling_alone_never_links_two_actions() {
    let source = fixture(
        r#"def create_post(title: str): pass
def list_posts(cursor: str | None = None, limit: int = 20) -> bool: pass
def recent_posts(id: int): pass
def delete_posts(cursor: str | None = None, limit: int = 20): pass
"#,
    );
    let result = suggest(&source);
    assert!(result.relationships.is_empty());
    assert!(result.candidates.iter().all(|c| c.kind != "read"));
}

#[test]
fn repeated_controls_need_supported_defaults_and_describe_scalar_items() {
    let source =
        fixture("def collect(counts: tuple[int, ...], tags: list[str] | None = None): pass\n");
    let result = suggest(&source);
    let form = &result.candidates[0];
    assert_eq!(form.kind, "form");
    assert_eq!(form.controls.len(), 2);
    for field in &form.controls {
        assert_eq!(field.reason, "Repeated scalar values");
    }
    for signature in [
        "values: tuple[int, ...] = ()",
        "values: list[int] = []",
        "values: tuple[str, ...] | None = ('private-canary',)",
        "values: list[str] = None",
        "values: list[str] | None = choose()",
    ] {
        let symbols = fixture(&format!("def collect({signature}): pass\n"));
        let field = &symbols[0].fields[0];
        assert_eq!(field.control, None, "{signature}");
        assert!(field.reason.contains("nullable collection"));
        let result = suggest(&symbols);
        assert_eq!(result.candidates[0].kind, "review");
        assert!(!serde_json::to_string(&result)
            .unwrap()
            .contains("private-canary"));
    }
}
