//! A focus request narrows the initial location inside the reviewed module.
//! It never creates an entry point or changes which tools may be invoked.
use super::STALE;
use hug_source::{adaptive::visual, Symbol};
use serde::{Deserialize, Serialize};
use std::process::Command;

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Focus {
    pub kind: String,
    pub name: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub field: Option<String>,
}
impl Focus {
    pub(crate) fn scalar_result(symbol: &Symbol) -> bool {
        matches!(
            symbol.return_type.as_deref(),
            Some("str" | "float" | "bool" | "int")
        )
    }

    pub(super) fn verify(
        &self,
        file: &str,
        symbols: &[Symbol],
        functions: &[String],
        visual: &visual::Description,
    ) -> Result<(), String> {
        if self.name.is_empty()
            || self.name.starts_with('-')
            || self.name.chars().any(char::is_control)
            || (self.kind == "field") != self.field.is_some()
        {
            return Err(STALE.into());
        }
        if self.kind == "block" {
            let mut pending = visual.design.blocks.iter().collect::<Vec<_>>();
            while let Some(item) = pending.pop() {
                if item.id == self.name && item.kind != "tool" {
                    return Ok(());
                }
                pending.extend(item.children.iter());
            }
            return Err(STALE.into());
        }
        if !functions.contains(&self.name) {
            return Err(STALE.into());
        }
        let symbol = symbols
            .iter()
            .find(|s| s.name == self.name && s.public)
            .ok_or(STALE)?;
        let result = visual
            .results
            .contains_key(&format!("{file}:{}", self.name));
        // A zero-input list reader without a visible writer still has a
        // submit action. Paged readers require a writer and never have one.
        let reader = symbol.display_rows().is_some_and(|rows| {
            rows.page_size.is_some()
                || rows
                    .after
                    .iter()
                    .chain(&rows.passive_after)
                    .any(|writer| functions.contains(writer))
        });
        match self.kind.as_str() {
            "tool" => Ok(()),
            "result" if result || Self::scalar_result(symbol) => Ok(()),
            "action" if !reader => Ok(()),
            "field"
                if !reader
                    && symbol.adaptive_fields().any(|f| {
                        Some(&f.name) == self.field.as_ref()
                            && f.control.is_some()
                            && !f.name.split('.').any(|part| part.starts_with('_'))
                    }) =>
            {
                Ok(())
            }
            _ => Err("Refresh the module and choose a visible field, action or result.".into()),
        }
    }
    pub(super) fn append(&self, command: &mut Command) {
        if self.kind == "block" {
            command.args(["--focus-block", &self.name]);
            return;
        }
        command.args(["--focus-tool", &self.name]);
        match self.kind.as_str() {
            "result" => {
                command.arg("--focus-result");
            }
            "action" => {
                command.arg("--focus-action");
            }
            "field" => {
                command.args([
                    "--focus-field",
                    self.field.as_deref().expect("verified field"),
                ]);
            }
            _ => {}
        }
    }
}
pub(super) fn page<'a>(
    mut root: &'a serde_json::Value,
    address: &str,
) -> Result<&'a serde_json::Value, String> {
    let mut parts = address.split('.');
    if parts.next() != Some("0") {
        return Err(STALE.into());
    }
    for part in parts {
        let index = part.parse::<usize>().map_err(|_| STALE)?;
        if index.to_string() != part {
            return Err(STALE.into());
        }
        root = root["children"].get(index).ok_or(STALE)?;
    }
    if matches!(root["kind"].as_str(), None | Some("opaque")) {
        return Err("Choose a visible component on the saved page.".into());
    }
    Ok(root)
}
#[test]
fn page_focus_requires_a_known_canonical_position() {
    let tree = serde_json::json!({"kind":"column","children":[{"kind":"form"},{"kind":"opaque"}]});
    for path in ["0", "0.0"] {
        assert!(page(&tree, path).is_ok());
    }
    for path in ["1", "0.", "0.-1", "0.00", "0.+0", "0.0.0", "0.1", "0.2"] {
        assert!(page(&tree, path).is_err());
    }
}

#[test]
fn scalar_focus_needs_a_visible_tool_with_a_supported_return_annotation() {
    let file = "quotes.py";
    let name = "quote";
    let focus = Focus {
        kind: "result".into(),
        name: name.into(),
        field: None,
    };
    for (suffix, scalar) in [
        (" -> str", true),
        (" -> bool", true),
        (" -> float", true),
        (" -> int", true),
        ("", false),
        (" -> None", false),
        (" -> int | None", false),
        (" -> list[str]", false),
        (" -> dict[str, int]", false),
        (" -> bytes", false),
    ] {
        // The body is deliberately identical. Never infer a result from it.
        let source = format!("def {name}(){suffix}:\n    return 10\n");
        let (symbols, _) =
            hug_source::adaptive::module_from_text(std::path::Path::new(file), &source).unwrap();
        let visual = visual::describe(&symbols, "", file).unwrap();
        let visible = [name.to_owned()];
        assert_eq!(Focus::scalar_result(&symbols[0]), scalar, "{suffix}");
        assert_eq!(
            focus.verify(file, &symbols, &visible, &visual).is_ok(),
            scalar,
            "{suffix}"
        );
        assert!(focus.verify(file, &symbols, &[], &visual).is_err());
        let forged = Focus {
            field: Some("value".into()),
            ..focus.clone()
        };
        assert!(forged.verify(file, &symbols, &visible, &visual).is_err());
        let action = Focus {
            kind: "action".into(),
            ..focus.clone()
        };
        assert!(action.verify(file, &symbols, &visible, &visual).is_ok());
    }
}

#[test]
fn zero_input_reader_action_requires_a_visible_manual_form() {
    let file = "activities.py";
    let source = r#"from dataclasses import dataclass
from pathlib import Path

@dataclass
class Activity:
    title: str

_items = []
def create_activity(activity: Activity):
    _items.append(activity)

def activities() -> list[Activity]:
    return _items

def export_log() -> list[Activity]:
    Path("calls").touch()
    return _items
"#;
    let (symbols, _) =
        hug_source::adaptive::module_from_text(std::path::Path::new(file), source).unwrap();
    let visual = visual::describe(&symbols, "", file).unwrap();
    let all = [
        "create_activity".to_owned(),
        "activities".to_owned(),
        "export_log".to_owned(),
    ];
    let action = |name: &str| Focus {
        kind: "action".into(),
        name: name.into(),
        field: None,
    };
    for name in ["activities", "export_log"] {
        assert!(visual.results.contains_key(&format!("{file}:{name}")));
        assert!(action(name).verify(file, &symbols, &[], &visual).is_err());
        assert!(action(name)
            .verify(file, &symbols, &all[1..], &visual)
            .is_ok());
    }
    assert!(action("activities")
        .verify(file, &symbols, &all, &visual)
        .is_err());
    let manual = action("export_log");
    manual.verify(file, &symbols, &all, &visual).unwrap();
    let mut command = Command::new("hug");
    manual.append(&mut command);
    assert!(command
        .get_args()
        .eq(["--focus-tool", "export_log", "--focus-action"]));
}
