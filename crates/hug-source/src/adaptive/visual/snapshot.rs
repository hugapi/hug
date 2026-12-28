//! A snapshot reuses a visible automatic reader's current projection. A
//! return annotation alone is insufficient evidence of an automatic read.
use super::{Design, ResultShape, Symbol};
use std::collections::BTreeMap;

pub(super) fn check(
    id: &String,
    design: &Design,
    results: &BTreeMap<String, ResultShape>,
    bound: &BTreeMap<String, &Symbol>,
    visible: impl Fn(&String) -> bool,
    scope: &str,
) -> Result<(), &'static str> {
    if !visible(id) || !results.contains_key(id) {
        return Err("Restore the visible public reader in this module or remove its snapshot.");
    }
    let rows = bound[id]
        .display_rows()
        .ok_or("Choose an automatic record reader.")?;
    let writers = if rows.after.is_empty() {
        &rows.passive_after
    } else {
        &rows.after
    };
    if !writers
        .iter()
        .any(|writer| visible(&format!("{scope}:{writer}")))
    {
        return Err(
            "Choose a passive list or explicit refresh reader with a visible linked writer.",
        );
    }
    if design.prefills.contains_key(id)
        || design.result_sources.contains_key(id)
        || design.result_sources.values().any(|source| source == id)
    {
        return Err("Disconnect prefill and shared result mappings before adding a snapshot.");
    }
    if let Some(views) = design.results.get(id) {
        for view in [&views.shared, &views.narrow, &views.wide]
            .into_iter()
            .flatten()
            .chain(views.targets.values())
        {
            if !matches!(
                view.kind.as_str(),
                "" | "auto" | "table" | "cards" | "list" | "grid"
            ) {
                return Err("Use automatic, table, cards, list or grid on every source view or remove its snapshot.");
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::adaptive::visual::{describe, plan, Block};
    use serde_json::json;
    use std::path::Path;

    const FILE: &str = "app.py";
    const READER: &str = "app.py:recent";
    const CODE: &str = r#"import hug
from dataclasses import dataclass
raise RuntimeError("never import")
@dataclass
class Task:
    label: str
    notes: str
_items: list[Task] = []
def save(task: Task):
    _items.append(task)
def recent() -> list[Task]:
    return _items
def archive() -> list[Task]:
    return list(_items)
"#;

    fn symbols(code: &str) -> Vec<Symbol> {
        crate::symbols_from_text(Path::new(FILE), code).unwrap()
    }

    fn snapshot() -> Block {
        serde_json::from_value(json!({
            "id":"copy","kind":"snapshot","view":"cards","target":READER
        }))
        .unwrap()
    }

    #[test]
    fn passive_and_declared_snapshots_round_trip_without_another_tool_or_mapping() {
        let base = "[modules.'app.py']\r\nlayout = 'grid' # keep\r\n";
        let declared = CODE.replace("return _items", "return list(_items)")
            + "\nhug.refresh(recent, after=save)\n";
        for source in [CODE, &declared] {
            let tools = symbols(source);
            let design: Design = serde_json::from_value(json!({
                "blocks":[{"id":"group","kind":"column","children":[
                    snapshot(), {"id":"original","kind":"tool","target":READER},
                    {"id":"second","kind":"snapshot","target":READER,"view":"list"}
                ]}],
                "results":{(READER):{"shared":{"kind":"table","fields":["label"]},"narrow":{"search":true}}}
            })).unwrap();
            let saved = plan(&tools, base, FILE, &design).unwrap();
            assert!(saved.starts_with(base));
            let reopened = describe(&tools, &saved, FILE).unwrap();
            assert!(reopened.snapshots);
            assert_eq!(reopened.design, design);
            assert_eq!(plan(&tools, &saved, FILE, &design).unwrap(), saved);
            assert_eq!(
                plan(&tools, &saved, FILE, &Design::default()).unwrap(),
                base
            );
        }
    }

    #[test]
    fn snapshots_lose_eligibility_with_reader_or_last_visible_writer() {
        let tools = symbols(CODE);
        let mut design = Design {
            blocks: vec![snapshot()],
            ..Design::default()
        };
        let saved = plan(&tools, "", FILE, &design).unwrap();
        let manual = symbols(&CODE.replace("return _items", "return list(_items)"));
        assert!(describe(&manual, &saved, FILE)
            .unwrap_err()
            .contains("visible linked writer"));
        for id in [READER, "app.py:save"] {
            let hidden = format!("[modules.'app.py']\nhidden = ['{id}']\n");
            assert!(plan(&tools, &hidden, FILE, &design).is_err());
            let mut curated = design.clone();
            curated.members = Some(vec![id.into()]);
            assert!(plan(&tools, "", FILE, &curated).is_err());
        }
        for id in [
            "other.py:recent",
            "app.py:gone",
            "app.py:archive",
            "app.py:save",
        ] {
            design.blocks[0].target = Some(id.into());
            assert!(plan(&tools, "", FILE, &design).is_err());
        }
    }

    #[test]
    fn reject_control_properties_reuse_and_incompatible_presentations() {
        let tools = symbols(CODE);
        let invalid = |value| {
            if let Ok(design) = serde_json::from_value(value) {
                assert!(plan(&tools, "", FILE, &design).is_err(), "{design:?}");
            }
        };
        for (key, value) in [
            ("view", json!(null)),
            ("view", json!("selection")),
            ("kind", json!("tool")),
            ("text", json!("override")),
            ("fields", json!(["notes"])),
            ("variants", json!({"wide":{"view":"grid"}})),
            ("inputs", json!({"label":{"shared":{"label":"Title"}}})),
        ] {
            let mut block = json!(snapshot());
            block[key] = value;
            invalid(json!({"blocks":[block]}));
        }
        invalid(
            json!({"blocks":[{"id":"full","kind":"card","children":[snapshot()]},{"id":"again","kind":"reuse","target":"full"}]}),
        );
        invalid(json!({"blocks":[{"id":"overlay","kind":"stack","children":[snapshot()]}]}));
        for views in [
            json!({"shared":{"kind":"selection"}}),
            json!({"targets":{"web":{"kind":"json"}}}),
            json!({"wide":{"kind":"summary"}}),
        ] {
            invalid(json!({"blocks":[snapshot()],"results":{(READER):views}}));
        }
        for (source, destination) in [(READER, "app.py:archive"), ("app.py:archive", READER)] {
            invalid(
                json!({"blocks":[snapshot()],"results":{(source):{"shared":{"kind":"list"}}},"result_sources":{(destination):source}}),
            );
        }
        invalid(
            json!({"blocks":[snapshot()],"prefills":{(READER):{"target":"app.py:save","fields":{"task.label":"label"}}}}),
        );
    }
}
