//! Inert display facts only. An eligible shape does not establish a passive
//! reader, a matching writer, or authority to call either one.
use super::{Field, ResultShape};
use crate::{hide_default, Symbol};

pub(super) fn result(symbol: &Symbol) -> Option<ResultShape> {
    if !symbol.public || crate::adaptive::exclusion(symbol).is_some() {
        return None;
    }
    let row = match &symbol.visual_list {
        Some(columns) => columns,
        None if symbol.return_type.as_deref()?.starts_with("list[") => {
            symbol.output_fields.as_ref()?
        }
        _ => return None,
    };
    if row.is_empty()
        || row
            .iter()
            .any(|f| f.name.starts_with('_') || hide_default(&f.name) || f.fields.is_some())
    {
        return None;
    }
    Some(ResultShape {
        columns: row.iter().map(|f| f.name.clone()).collect(),
        fields: row
            .iter()
            .map(|f| Field {
                name: f.name.clone(),
                kind: f.kind.clone(),
            })
            .collect(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;

    const MODULE: &str = r#"
from dataclasses import dataclass, field
from datetime import datetime

@dataclass
class Activity:
    title: str
    author: str
    timestamp: datetime = field(default_factory=datetime.now, init=False)
    _internal: str = field(default="private-example", init=False)

_activities: list[Activity] = []

def create_activity(activity: Activity):
    _activities.append(activity)

def activities() -> list[Activity]:
    return _activities

def export_activity(title: str) -> str:
    return title.upper()

raise RuntimeError("never import")
"#;

    fn inspect(text: &str) -> Vec<Symbol> {
        crate::symbols_from_text(Path::new("activities.py"), text).unwrap()
    }

    #[test]
    fn generated_time_is_a_column_only_and_private_defaults_stay_private() {
        for source in [
            MODULE.to_owned(),
            MODULE.replace("default_factory=datetime.now, ", "")
                .replace("_activities: list", "    def __post_init__(self):\n        self.timestamp = datetime.now()\n\n_activities: list"),
        ] {
            let tools = inspect(&source);
            assert_eq!(tools.len(), 3);
            assert!(crate::adaptive::exclusion(&tools[0]).is_none());
            let inputs: Vec<_> = tools[0].fields.iter().map(|f| f.name.as_str()).collect();
            assert_eq!(inputs, ["activity.title", "activity.author"]);
            assert!(result(&tools[0]).is_none() && result(&tools[2]).is_none());
            let shape = result(&tools[1]).unwrap();
            assert_eq!(shape.columns, ["title", "author", "timestamp"]);
            assert_eq!(shape.fields[2].kind, "datetime");
            assert!(!serde_json::to_string(&tools).unwrap().contains("private-example"));
        }
    }

    #[test]
    fn display_kinds_do_not_forge_api_snapshots_or_reveal_choice_values() {
        let code = MODULE
            .replace(
                "@dataclass",
                "from typing import Literal\nMember = Literal['Alex', 'Sam']\n@dataclass",
            )
            .replace("author: str", "author: Member\n    minutes: int = 0");
        let tools = inspect(&code);
        let reader = &tools[1];
        assert!(reader.output_fields.is_none());
        let shape = result(reader).unwrap();
        assert_eq!(shape.columns, ["title", "author", "minutes", "timestamp"]);
        assert_eq!(shape.fields[1].kind, "str");
        assert_eq!(shape.fields[2].kind, "int");
    }

    #[test]
    fn unsupported_projections_never_return_partial_columns() {
        for source in [
            MODULE.replace("list[Activity]", "Activity"),
            MODULE.replace(
                "field(default_factory=datetime.now",
                "field(default_factory=probe",
            ),
            MODULE.replace("author: str", "secret: str"),
            MODULE.replace("author: str", "author: Unknown"),
            MODULE.replace("default=\"private-example\"", "default=probe()"),
            MODULE.to_owned() + "list = replacement\n",
            MODULE.to_owned() + "datetime = replacement\n",
            MODULE.to_owned() + "field = replacement\n",
        ] {
            assert!(result(&inspect(&source)[1]).is_none(), "{source}");
        }
    }

    #[test]
    fn simple_list_uses_existing_public_output_evidence() {
        let code = "from dataclasses import dataclass\n@dataclass\nclass Row:\n    name: str\n    _note: str\ndef read() -> list[Row]: return []";
        assert_eq!(result(&inspect(code)[0]).unwrap().columns, ["name"]);
    }
}
