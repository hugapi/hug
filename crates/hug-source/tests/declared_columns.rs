use hug_source::check_text;
use std::path::Path;

const PAGE: &str = r#"from dataclasses import dataclass
import hug

@dataclass
class Message:
    _author: str
    body: str

def messages() -> hug.Page[Message]:
    raise AssertionError

def view():
    return hug.table(messages, columns=["typo-canary"])
"#;

#[test]
fn a_missing_public_field_points_to_the_column_and_reader_without_copying_names() {
    for source in [
        PAGE.into(),
        PAGE.replace("hug.Page", "list")
            .replace("table(messages", "table(reader=messages"),
        PAGE.replace("    body: str\n", ""),
    ] {
        let result = check_text(Path::new("messages.py"), &source);
        assert_eq!(result.len(), 1, "{result:?}");
        let d = &result[0];
        assert_eq!(d.code, "HUG-TABLE-001");
        assert_eq!(d.severity, "error");
        let line = source.lines().nth(d.span.line - 1).unwrap();
        assert_eq!(
            &line[d.span.column - 1..d.span.end_column - 1],
            "\"typo-canary\""
        );
        let origin = d.related.as_ref().unwrap();
        assert!(source
            .lines()
            .nth(origin.line - 1)
            .unwrap()
            .starts_with("def messages("));
        assert!(d.correction.contains("public field"));
        let diagnostic = serde_json::to_string(d).unwrap();
        for hidden in ["_author", "typo-canary"] {
            assert!(!diagnostic.contains(hidden));
        }
    }
}

#[test]
fn correct_or_unproven_columns_do_not_get_guessed() {
    for source in [
        PAGE.replace("typo-canary", "body"),
        PAGE.replace("def messages", "@wrapped\ndef messages"),
        PAGE.replace("def view():", "def view(messages):"),
        PAGE.replace("def view():", "from sibling import messages\ndef view():"),
        PAGE.replace(
            "def view():",
            "from sibling import rows as messages\ndef view():",
        ),
        PAGE.replace(
            "def view():",
            "def view():\n    from sibling import messages",
        ),
        PAGE.replace("table(messages", "table(other.messages"),
        PAGE.replace("table(messages", "table(select_reader()"),
        PAGE.replace("import hug", "import foreign as hug"),
        PAGE.replace("hug.Page[Message]", "list[dict]"),
        PAGE.replace("class Message:", "class Message(Base):"),
        PAGE.replace("import hug", "import hug\nfrom sibling import Unknown")
            .replace("    body: str", "    body: Unknown"),
        PAGE.replace("def view():", "__all__ = ['Message', 'view']\ndef view():"),
        PAGE.replace("def view():", "messages = wrapper(messages)\ndef view():"),
    ] {
        let result = check_text(Path::new("messages.py"), &source);
        assert!(result.is_empty(), "{source}\n{result:?}");
    }
}

#[test]
fn missing_field_type_only_reports_the_type_without_guessing_columns() {
    let source = PAGE.replace("    body: str", "    body: Unknown");
    let result = check_text(Path::new("messages.py"), &source);
    assert_eq!(result.len(), 1, "{result:?}");
    assert_eq!(result[0].code, "HUG-RECORD-004");
    assert_eq!(result[0].severity, "unresolved");
}
