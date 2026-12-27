//! Breakpoint visibility is strictly a local display preference. Revalidate
//! against the whole module, even for links outside today's member list.
use super::{Design, Symbol};
use std::collections::BTreeSet;

/// Full IDs of independent manual forms in this module, before the layout
/// check for sidebar or tabs. Live bindings must check actual connections
/// and keep pending actions visible. This source query neither changes
/// membership nor establishes permission.
pub fn manual_visibility(symbols: &[Symbol], scope: &str, design: &Design) -> BTreeSet<String> {
    let mut allowed = BTreeSet::new();
    let mut linked = BTreeSet::new();
    for symbol in symbols.iter().filter(|s| {
        s.path
            .to_str()
            .is_some_and(|path| path.replace(std::path::MAIN_SEPARATOR, "/") == scope)
    }) {
        if let Some(rows) = &symbol.visual_list {
            // Check the source relationships even if display_rows() withholds
            // this result's columns. Never expose the referenced names.
            linked.extend(rows.after.iter().chain(&rows.passive_after));
        }
        if symbol.public
            && !symbol.name.starts_with('_')
            && crate::adaptive::exclusion(symbol).is_none()
            && symbol.visual_list.is_none()
            && symbol.output_fields.is_none()
            && !symbol
                .return_type
                .as_deref()
                .is_some_and(|ty| ty.starts_with("list["))
            && !symbol.fields.is_empty()
            && symbol.fields.iter().all(|f| {
                !f.name.contains('.')
                    && !crate::hide_default(&f.name)
                    && !f.reference
                    && f.item_fields.is_empty()
                    && f.requirement.is_none()
                    && f.requires_positive.is_none()
                    && matches!(
                        f.control
                            .map(|name| name.strip_prefix("nullable_").unwrap_or(name)),
                        Some(
                            "text"
                                | "number"
                                | "checkbox"
                                | "select"
                                | "date"
                                | "time"
                                | "datetime-local"
                                | "email"
                                | "textarea"
                        )
                    )
            })
        {
            allowed.insert(format!("{scope}:{}", symbol.name));
        }
    }
    for writer in linked {
        allowed.remove(&format!("{scope}:{writer}"));
    }
    for id in design
        .forms
        .keys()
        .chain(design.results.keys())
        .chain(design.result_sources.keys())
    {
        allowed.remove(id);
    }
    for (reader, link) in &design.prefills {
        allowed.remove(reader);
        allowed.remove(&link.target);
    }
    allowed
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::adaptive::visual::{describe, plan, FormOptions, Prefill};
    use serde_json::json;
    use std::path::Path;

    const FILE: &str = "app.py";
    const TOOL: &str = "app.py:quote";
    const CODE: &str = r#"import hug
from dataclasses import dataclass
raise RuntimeError("never import")
@dataclass
class Task:
    label: str
def quote(name: str) -> str: return name
def tasks() -> list[Task]: return []
"#;

    fn symbols(code: &str) -> Vec<Symbol> {
        crate::symbols_from_text(Path::new(FILE), code).unwrap()
    }
    fn design() -> Design {
        serde_json::from_value(json!({"blocks":[{
            "kind":"tool","id":"quote","target":TOOL,
            "variants":{"narrow":{"visible":false},"web+narrow":{"visible":true}}
        }]}))
        .unwrap()
    }

    #[test]
    fn target_rules_keep_membership_and_are_rechecked_after_python_changes() {
        let mut tools = symbols(CODE);
        let altered = format!("{CODE}\nhug.refresh(tasks, after=quote)\n");
        let writer = symbols(&altered);
        assert_eq!(writer[1].display_rows().unwrap().after, ["quote"]);
        let mut unrelated = crate::symbols_from_text(Path::new("other.py"), &altered).unwrap();
        tools.append(&mut unrelated);
        let design = design();
        assert_eq!(
            manual_visibility(&tools, FILE, &design),
            BTreeSet::from([TOOL.into()])
        );
        let saved = plan(&tools, "# keep\n", FILE, &design).unwrap();
        assert_eq!(describe(&tools, &saved, FILE).unwrap().design, design);
        assert!(saved.starts_with("# keep\n"));
        assert!(describe(&writer, &saved, FILE)
            .unwrap_err()
            .contains("visibility"));
        let mut hidden = design.clone();
        hidden.members = Some(vec![TOOL.into()]);
        assert!(plan(&writer, "", FILE, &hidden).is_err());
        let mut passive = writer;
        let rows = passive[1].visual_list.as_mut().unwrap();
        rows.passive_after = std::mem::take(&mut rows.after);
        assert!(manual_visibility(&passive, FILE, &design).is_empty());
    }

    #[test]
    fn no_visibility_on_coupled_or_non_scalar_controls() {
        let design = design();
        for input in [
            "",
            "name: Task",
            "name: list[str]",
            "name: str, _actor: str = 'private'",
            "api_key: str",
            "key: int",
            "name: list[Task]",
        ] {
            let changed = CODE.replace("name: str", input);
            assert!(
                manual_visibility(&symbols(&changed), FILE, &design).is_empty(),
                "{input}"
            );
        }
        let mut tools = symbols(CODE);
        tools[0].fields[0].reference = true;
        assert!(manual_visibility(&tools, FILE, &design).is_empty());
        let conditional = symbols("import hug\n@hug.requires_positive('minutes',field='alarm',message='Enter minutes')\ndef quote(minutes: int, alarm: bool=False): pass");
        assert!(conditional[0].fields[1].requires_positive.is_some());
        assert!(manual_visibility(&conditional, FILE, &design).is_empty());
    }

    #[test]
    fn visibility_cannot_interrupt_interaction_or_change_navigation() {
        let tools = symbols(CODE);
        let mut change = design();
        change.forms.insert(
            TOOL.into(),
            FormOptions {
                confirmation: Some("Submit?".into()),
                ..Default::default()
            },
        );
        assert!(plan(&tools, "", FILE, &change).is_err());
        change.forms.clear();
        change.prefills.insert(
            "app.py:tasks".into(),
            Prefill {
                target: TOOL.into(),
                fields: Default::default(),
            },
        );
        assert!(manual_visibility(&tools, FILE, &change).is_empty());
        change.prefills.clear();
        assert!(plan(&tools, "[project]\nlayout='sidebar'\n", FILE, &change).is_err());
        change.blocks = serde_json::from_value(json!([{"kind":"tabs","id":"tabs","children":[
            {"kind":"column","id":"inside","children":change.blocks}
        ]}]))
        .unwrap();
        assert!(plan(&tools, "", FILE, &change).is_err());
        change.blocks[0].children[0].children[0].variants.clear();
        assert!(plan(&tools, "", FILE, &change).is_ok());
    }
}
