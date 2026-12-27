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
        match self.kind.as_str() {
            "tool" => Ok(()),
            "result" if result => Ok(()),
            "action" if !result || !symbol.fields.is_empty() => Ok(()),
            "field"
                if symbol.fields.iter().any(|f| {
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
pub(super) fn page(mut root: &serde_json::Value, address: &str) -> Result<(), String> {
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
    Ok(())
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
