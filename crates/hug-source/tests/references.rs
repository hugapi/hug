use hug_source::{adaptive, symbols_from_text};
use std::path::Path;

#[test]
fn a_lookup_uses_an_id_and_does_not_publish_the_collection() {
    let text = r#"
from typing import Annotated
import hug
projects = dangerous()
Project = Annotated[int, hug.Reference(projects, label="title", owner="_author", archived="_retired")]
def log(project: Project, other: Project | None = None): ...
"#;
    let symbols = symbols_from_text(Path::new("log.py"), text).unwrap();
    let function = &symbols[0];
    assert!(function.fields.iter().all(|f| f.reference));
    assert_eq!(function.fields[0].annotation.as_deref(), Some("int"));
    assert_eq!(function.fields[1].annotation.as_deref(), Some("int | None"));
    assert!(adaptive::exclusion(function).is_none());
    assert!(!function.example_eligible);
    assert!(!function.signature.contains("_author"));
    assert!(!function.signature.contains("_retired"));
    for invalid in [
        text.replace("title", "password"),
        text.replace("\"_retired\"", "which()"),
        text.replace("projects, label", "unknown(), label"),
        text.replace("import hug", "import hug\nhug = fake"),
        text.replace("int, hug", "str, hug"),
    ] {
        let description = symbols_from_text(Path::new("log.py"), &invalid).unwrap();
        assert!(!description[0].fields[0].reference);
        assert!(adaptive::exclusion(&description[0]).is_some());
    }
}
