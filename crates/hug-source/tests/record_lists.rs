use hug_source::{adaptive::exclusion, symbols_from_text, Symbol};
use std::path::Path;

const SOURCE: &str = r#"from dataclasses import dataclass, field
from datetime import date
from typing import Literal

@dataclass
class Step:
    title: str
    station: Literal["Bench", "Lathe"] = "Bench"
    created: date = field(init=False,default_factory=date.today)
    _private: int = 71234

@dataclass
class Batch:
    steps: list[Step] = field(default_factory=list)

def prepare(steps: list[Step]): pass
def save(batch: Batch): pass
raise RuntimeError("no imports")
"#;

fn tools(source: &str) -> Vec<Symbol> {
    symbols_from_text(Path::new("tasks.py"), source).unwrap()
}

#[test]
fn metadata_is_a_single_row_template() {
    let functions = tools(SOURCE);
    assert!(!serde_json::to_string(&functions).unwrap().contains("71234"));
    for (i, name) in ["steps", "batch.steps"].into_iter().enumerate() {
        let f = &functions[i];
        assert_eq!(exclusion(f), None);
        let item = &f.fields[0];
        assert_eq!(item.control, Some("repeatable_record"));
        assert!(item.named());
        assert_eq!(item.name, name);
        assert_eq!(item.annotation.as_deref(), Some("list[Step]"));
        assert_eq!(item.required, i == 0);
        assert_eq!(item.item_fields.len(), 2);
        assert_eq!(item.item_fields[0].name, "title");
        assert_eq!(item.item_fields[1].choices, ["Bench", "Lathe"]);
    }
}

#[test]
fn repeated_field_keeps_description_and_factory() {
    let source = SOURCE
        .replace(
            "from typing import Literal",
            "from typing import Annotated, Literal",
        )
        .replace(
            "steps: list[Step] =",
            r#"steps: Annotated[list[Step], "Batch steps."] ="#,
        );
    let functions = tools(&source);
    let field = &functions[1].fields[0];
    assert_eq!(field.name, "batch.steps");
    assert_eq!(field.description.as_deref(), Some("Batch steps."));
    assert_eq!(field.control, Some("repeatable_record"));
    assert_eq!(field.item_fields.len(), 2);
    assert!(!field.required);
}

#[test]
fn unknown_or_private_shapes_do_not_publish_partial_row_metadata() {
    let overflow = (0..17)
        .map(|n| format!("n{n}: str"))
        .collect::<Vec<_>>()
        .join("\n    ");
    for replacement in [
        "tags: list[str]",
        "password: str",
        "_actor: str",
        "broken: Missing",
        &overflow,
    ] {
        let source = SOURCE.replace("title: str", replacement);
        for f in tools(&source) {
            assert!(f.fields.iter().all(|item| item.item_fields.is_empty()));
            assert!(exclusion(&f).is_some(), "{replacement}");
        }
    }
    for f in tools(&format!("list=opaque\n{SOURCE}")) {
        assert!(f.fields.iter().all(|item| item.item_fields.is_empty()));
    }
}

#[test]
fn documented_items_preserve_input_rows_and_adaptive_results() {
    for item in ["Annotated[Step, 'Entry']", "Entry"] {
        let source = SOURCE
            .replace(
                "from typing import Literal",
                "from typing import Annotated, Literal",
            )
            .replace(
                "@dataclass\nclass Batch",
                "Entry = Annotated[Step, 'Entry']\n@dataclass\nclass Batch",
            )
            .replace("list[Step]", &format!("list[{item}]"));
        let functions = tools(&format!("{source}\ndef recent() -> list[{item}]: pass"));
        for input in &functions[..2] {
            assert_eq!(input.fields[0].control, Some("repeatable_record"));
            assert_eq!(input.fields[0].annotation.as_deref(), Some("list[Step]"));
            assert_eq!(input.fields[0].item_fields.len(), 2);
        }
        assert_eq!(functions[2].display_rows().unwrap().record, "Step");
    }
}
