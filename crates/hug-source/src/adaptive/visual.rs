//! Import-free presentation of one module. A placement can reference an
//! existing eligible tool, never enroll another callable in the application.
use super::{settings, Symbol};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

mod edit;
mod shape;
pub use edit::plan;

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Description {
    pub version: u8,
    pub design: Design,
    pub results: BTreeMap<String, ResultShape>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ResultShape {
    pub columns: Vec<String>,
    pub fields: Vec<Field>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Field {
    pub name: String,
    pub kind: String,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Design {
    pub blocks: Vec<Block>,
    pub results: BTreeMap<String, Views>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Block {
    pub id: String,
    pub kind: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub text: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub target: Option<String>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Views {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub shared: Option<View>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub narrow: Option<View>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub wide: Option<View>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct View {
    pub kind: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub fields: Option<Vec<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub title: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub subtitle: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub time: Option<String>,
}

impl Views {
    fn check(&self, shape: &ResultShape) -> Result<(), String> {
        if self == &Self::default() {
            return Err("Choose a result view or remove this override.".into());
        }
        for view in [&self.shared, &self.narrow, &self.wide]
            .into_iter()
            .flatten()
        {
            if !matches!(
                view.kind.as_str(),
                "auto" | "table" | "cards" | "list" | "grid" | "timeline"
            ) {
                return Err("Choose auto, table, cards, list, grid or timeline.".into());
            }
            let base = self.shared.as_ref();
            let fields = view
                .fields
                .as_ref()
                .or_else(|| base?.fields.as_ref())
                .unwrap_or(&shape.columns);
            let mut seen = BTreeSet::new();
            if fields.is_empty()
                || fields
                    .iter()
                    .any(|f| !shape.columns.contains(f) || !seen.insert(f))
            {
                return Err(
                    "Select each current public result field at most once and keep at least one."
                        .into(),
                );
            }
            let title = view.title.as_ref().or_else(|| base?.title.as_ref());
            let subtitle = view.subtitle.as_ref().or_else(|| base?.subtitle.as_ref());
            if view.kind == "timeline" || view.time.is_some() {
                let time = view
                    .time
                    .as_ref()
                    .or_else(|| base?.time.as_ref())
                    .ok_or("Choose a date or datetime for the timeline.")?;
                if !fields.contains(time)
                    || title == Some(time)
                    || subtitle == Some(time)
                    || !shape
                        .fields
                        .iter()
                        .any(|f| f.name == *time && matches!(f.kind.as_str(), "datetime" | "date"))
                {
                    return Err(
                        "Select a distinct date or datetime field from the visible columns.".into(),
                    );
                }
            }
            if title
                .into_iter()
                .chain(subtitle)
                .any(|f| !fields.contains(f))
                || title.is_some() && title == subtitle
            {
                return Err(
                    "Choose distinct title and subtitle fields from the selected columns.".into(),
                );
            }
        }
        Ok(())
    }
}

/// Describe only public source facts. Keep hidden tools available for
/// restoration in the editor. A live client must still intersect the
/// placements with the reviewed, visible, runtime-eligible functions.
pub fn describe(symbols: &[Symbol], text: &str, scope: &str) -> Result<Description, String> {
    let design = edit::read(text, scope)?;
    describe_design(symbols, text, scope, design)
}

fn describe_design(
    symbols: &[Symbol],
    text: &str,
    scope: &str,
    design: Design,
) -> Result<Description, String> {
    let model = settings::module_with_settings(symbols, text, scope)?;
    let mut eligible = BTreeSet::new();
    let mut names = BTreeSet::new();
    for entry in &model.entries {
        if !names.insert(&entry.name) {
            return Err("Resolve duplicate tool names before designing this module.".into());
        }
        if entry.eligible {
            eligible.insert(format!("{scope}:{}", entry.name));
        }
    }
    let mut results = BTreeMap::new();
    for symbol in symbols.iter().filter(|s| {
        s.path
            .to_str()
            .is_some_and(|p| p.replace(std::path::MAIN_SEPARATOR, "/") == scope)
    }) {
        let target = format!("{scope}:{}", symbol.name);
        if eligible.contains(&target) {
            if let Some(result) = shape::result(symbol) {
                results.insert(target, result);
            }
        }
    }
    let mut ids = BTreeSet::new();
    let mut placed = BTreeSet::new();
    for (i, block) in design.blocks.iter().enumerate() {
        let valid = match (
            block.kind.as_str(),
            block.text.as_deref(),
            block.target.as_ref(),
        ) {
            ("heading" | "text", Some(value), None) => {
                !value.trim().is_empty()
                    && value.len() <= 4096
                    && value.lines().all(crate::printable)
            }
            ("spacer", None, None) => true,
            ("tool", None, Some(target)) => eligible.contains(target) && placed.insert(target),
            _ => false,
        };
        if !valid
            || block.id.is_empty()
            || block.id.len() > 80
            || !block
                .id
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
            || !ids.insert(&block.id)
        {
            return Err(format!("Check block {} in {scope}. Use a unique ID and a heading, text, spacer or distinct eligible tool.",i+1));
        }
    }
    for (target, views) in &design.results {
        let shape=results.get(target).ok_or("Choose an eligible local tool with a known public record list or reset its result mapping.")?;
        views.check(shape).map_err(|e| format!("{target} — {e}"))?;
    }
    Ok(Description {
        version: 1,
        design,
        results,
    })
}
