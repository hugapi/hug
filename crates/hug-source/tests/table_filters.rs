use hug_source::{
    check, check_text, pages_from_text, pages_in_workspace, pages_with_actor_in_workspace,
    symbols_from_text,
};
use std::{collections::BTreeMap, fs, path::Path};

const READER: &str = r#"from typing import Literal
import typing

Category = Literal["All", "Books", "Tools"]
def recent(
    positional: Category = "All", *,
    category: Category = "Books",
    status: typing.Literal['New', 'Done'] = 'Done',
    area: Literal['East', 'West'] = 'East',
    cursor=None,
    limit=20,
    _private: Category = "All",
    api_key: Literal["private-canary"] = "private-canary",
    tags: list[str] = [],
    maybe: Category | None = "All",
): return []
"#;
const PAGE: &str = r#"@hug.page("/")
def home():
    return hug.table(recent, columns=["title"], filters=["status", "category"])
"#;

fn local() -> String {
    format!("import hug\n{READER}\n{PAGE}")
}

#[test]
fn available_choices_are_separate_from_explicit_publication_and_in_authored_order() {
    let source = local();
    let path = Path::new("app.py");
    assert!(check_text(path, &source).is_empty());
    let fields = symbols_from_text(path, &source).unwrap().remove(0).fields;
    let eligible: Vec<_> = fields
        .iter()
        .filter(|f| f.table_filter())
        .map(|f| f.name.as_str())
        .collect();
    assert_eq!(eligible, ["category", "status", "area"]);
    let table = pages_from_text(path, &source).unwrap().remove(0).root;
    assert_eq!(table.fields, ["title"]);
    let selected: Vec<_> = table.selected_filters().collect();
    assert_eq!(selected.len(), 2);
    assert_eq!(selected[0].name, "status");
    assert_eq!(selected[0].choices, ["New", "Done"]);
    assert_eq!(selected[1].choices, ["All", "Books", "Tools"]);
    assert_eq!(selected[1].default_choice, Some(1));
    assert_eq!(table.available_filters().len(), 3);
    let property = &table.properties["filters"];
    assert_eq!(property.value, "status, category");
    assert_eq!(
        &source[property.span.start..property.span.end],
        "[\"status\", \"category\"]"
    );
    let json = serde_json::to_string(&table).unwrap();
    assert!(!json.contains("East") && !json.contains("private-canary"));
    for options in ["", ", filters=[]", ", filters=()"] {
        let text = source.replace(", filters=[\"status\", \"category\"]", options);
        let node = pages_from_text(path, &text).unwrap().remove(0).root;
        assert_eq!(node.available_filters().len(), 3);
        assert_eq!(node.selected_filters().count(), 0);
    }
}

#[test]
fn filter_choices_must_be_visible_even_when_the_default_is_valid() {
    let path = Path::new("app.py");
    for choice in [
        "",
        "   ",
        r"\t",
        r"\r",
        r"X\nY",
        r"X\r\nY",
        r"X\0Y",
        r"X\u200bY",
        r"X\u2028Y",
        r"X\u00a0Y",
    ] {
        let source = local().replace("\"Tools\"", &format!("\"{choice}\""));
        let fields = symbols_from_text(path, &source).unwrap().remove(0).fields;
        assert!(
            !fields
                .iter()
                .find(|f| f.name == "category")
                .unwrap()
                .table_filter(),
            "{choice:?}"
        );
        let findings = check_text(path, &source);
        assert!(
            findings
                .iter()
                .any(|d| d.code == "HUG-TABLE-006" && d.severity == "error"),
            "{choice:?}: {findings:?}"
        );
        assert_eq!(
            pages_from_text(path, &source).unwrap().remove(0).root.kind,
            "opaque"
        );
    }
    let source = local().replace("Tools", " Café 📦 ");
    assert!(check_text(path, &source).is_empty());
    let table = pages_from_text(path, &source).unwrap().remove(0).root;
    assert_eq!(
        table.selected_filters().nth(1).unwrap().choices[2],
        " Café 📦 "
    );
}

#[test]
fn repeated_reader_placements_choose_different_filters() {
    let source = format!("import hug\n{READER}\n@hug.page('/')\ndef home():\n    return hug.row(hug.table(recent, key='a', filters=('category',)), hug.table(recent, key='b', filters=['area']))\n");
    let path = Path::new("app.py");
    assert!(check_text(path, &source).is_empty());
    let row = pages_from_text(path, &source).unwrap().remove(0).root;
    for (node, name) in row.children.iter().zip(["category", "area"]) {
        assert_eq!(node.selected_filters().next().unwrap().name, name);
        assert_eq!(node.available_filters().len(), 3);
    }
}

#[test]
fn invalid_and_dynamic_fields_stay_opaque_without_echoing_literals() {
    let path = Path::new("app.py");
    for value in [
        "['category','category']",
        "['positional']",
        "['cursor']",
        "['limit']",
        "['tags']",
        "['maybe']",
        "['missing']",
        "['_private']",
        "['api_key']",
        "['private-canary']",
        "['status.code']",
        "['category',2]",
        "None",
        "'category'",
        "computed()",
        "[name]",
        "[*choices]",
    ] {
        let text = local().replace("[\"status\", \"category\"]", value);
        let diagnostics = check_text(path, &text);
        assert!(!diagnostics.is_empty(), "{value}");
        assert!(
            diagnostics
                .iter()
                .all(|d| matches!(d.code, "HUG-TABLE-005" | "HUG-TABLE-006")),
            "{value}: {diagnostics:?}"
        );
        assert!(!serde_json::to_string(&diagnostics)
            .unwrap()
            .contains("private-canary"));
        let node = pages_from_text(path, &text).unwrap().remove(0).root;
        assert_eq!(node.kind, "opaque", "{value}");
        assert!(node.available_filters().is_empty());
    }
}

#[test]
fn no_invented_choices_for_computed_defaults_mixed_literals_or_shadowed_typing() {
    let path = Path::new("app.py");
    for decl in [
        "def recent(*, category: Literal['x']): pass",
        "def recent(*, category: Literal['x']='z'): pass",
        "def recent(*, category: Literal['x']=pick()): pass",
        "def recent(*, category: Literal['x',1]='x'): pass",
        "def recent(*, category: Literal['x']='x', **options): pass",
        "Literal = dynamic\ndef recent(*, category: Literal['x']='x'): pass",
        "@custom\ndef recent(*, category: Literal['x']='x'): pass",
        "def recent(*, category: Literal['x']='x'): pass\nrecent = other",
    ] {
        let source = format!(
            "import hug\nfrom typing import Literal\n{decl}\n{}",
            PAGE.replace("\"status\", ", "")
        );
        let findings = check_text(path, &source);
        assert!(!findings.is_empty(), "{decl}");
        assert_eq!(
            pages_from_text(path, &source).unwrap().remove(0).root.kind,
            "opaque",
            "{decl}"
        );
    }
}

#[test]
fn imported_guarded_reader_uses_only_the_supplied_sibling_revision() {
    let path = Path::new("app.py");
    let auth = "def member(request) -> str: return 'test'";
    let source = format!(
        "import hug\nfrom records import recent\n{auth}\n{}",
        PAGE.replace(
            "@hug.page(\"/\")\ndef home():",
            "@hug.page('/', provide={'_actor': member})\ndef home(*, _actor):"
        )
    );
    let reader = READER.split("    _private").next().unwrap().to_owned()
        + "    _actor: str,\n): return []\n";
    let mut files = BTreeMap::from([("records.py".into(), reader.clone())]);
    let guarded = pages_with_actor_in_workspace(path, &source, &files)
        .unwrap()
        .remove(0);
    assert_eq!(guarded.layout.root.selected_filters().count(), 2);
    files.insert("records.py".into(), reader.replace("category:", "other:"));
    assert!(pages_with_actor_in_workspace(path, &source, &files)
        .unwrap()
        .is_empty());
}

#[test]
fn saved_checks_use_adjacent_source_without_importing_modules() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("app.py");
    let reader = dir.path().join("records.py");
    let source = format!("import hug\nfrom records import recent\n{PAGE}");
    let sibling = format!("raise RuntimeError('must never run')\n{READER}");
    fs::write(&path, &source).unwrap();
    fs::write(&reader, &sibling).unwrap();
    assert!(check(&path).unwrap().is_empty());
    assert!(check_text(&path, &source)
        .iter()
        .all(|d| d.severity == "unresolved"));
    let workspace = BTreeMap::from([("records.py".into(), sibling.clone())]);
    let table = pages_in_workspace(Path::new("app.py"), &source, &workspace)
        .unwrap()
        .remove(0)
        .root;
    assert_eq!(table.selected_filters().count(), 2);
    fs::write(&reader, sibling.replace("category:", "other:")).unwrap();
    let diagnostics = check(&path).unwrap();
    assert_eq!(diagnostics.len(), 1);
    assert_eq!(diagnostics[0].code, "HUG-TABLE-006");
}
