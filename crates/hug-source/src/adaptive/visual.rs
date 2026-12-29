//! Import-free presentation of one module. A placement can reference an
//! existing eligible tool, never enroll another callable in the application.
use super::{settings, Symbol};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

mod blocks;
mod edit;
mod prefill;
mod shape;
mod snapshot;
mod sources;
mod visibility;
pub(super) use edit::inline;
pub use edit::plan;
pub use prefill::{copyable_text, draft_inputs, Prefill};
pub use sources::{propose_result_unlinks, ResultUnlink};
pub use visibility::manual_visibility;

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Description {
    pub version: u8,
    pub curated: bool,
    pub nested: bool,
    pub form_options: bool,
    pub snapshots: bool,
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
    /// None follows discovery. An explicitly empty set never becomes automatic.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub members: Option<Vec<String>>,
    pub blocks: Vec<Block>,
    pub results: BTreeMap<String, Views>,
    /// Destination to source, both qualified module-local tool IDs. Share
    /// presentation only, never a reader, its data, or a selection.
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub result_sources: BTreeMap<String, String>,
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub forms: BTreeMap<String, FormOptions>,
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub prefills: BTreeMap<String, Prefill>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct FormOptions {
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub clear_on_success: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub focus_on_success: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub confirmation: Option<String>,
}

/// A target replaces both bounds of an axis together. Omit the axis to
/// inherit it, use "auto" to release it, or specify a fixed size or range.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(untagged, deny_unknown_fields)]
pub enum AxisSize {
    Keyword(String),
    Fixed(u16),
    Range {
        #[serde(
            default,
            deserialize_with = "supplied",
            skip_serializing_if = "Option::is_none"
        )]
        min: Option<u16>,
        #[serde(
            default,
            deserialize_with = "supplied",
            skip_serializing_if = "Option::is_none"
        )]
        max: Option<u16>,
    },
}

// Only omission inherits. An explicit JSON null is not a size or bound.
fn supplied<'de, T: Deserialize<'de>, D: serde::Deserializer<'de>>(
    d: D,
) -> Result<Option<T>, D::Error> {
    T::deserialize(d).map(Some)
}

/// Presentation differences only. A breakpoint cannot rebind or execute a tool.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Variant {
    /// Rearrange the same ordered children without changing the shared block kind.
    #[serde(
        default,
        deserialize_with = "supplied",
        skip_serializing_if = "Option::is_none"
    )]
    pub layout: Option<String>,
    /// Direct child IDs to place first. Unlisted children follow in shared order.
    #[serde(
        default,
        deserialize_with = "supplied",
        skip_serializing_if = "Option::is_none"
    )]
    pub order: Option<Vec<String>>,
    #[serde(
        default,
        deserialize_with = "supplied",
        skip_serializing_if = "Option::is_none"
    )]
    pub width: Option<AxisSize>,
    #[serde(
        default,
        deserialize_with = "supplied",
        skip_serializing_if = "Option::is_none"
    )]
    pub height: Option<AxisSize>,
    /// A display leaf or an independent manual form may be hidden on one target.
    /// Membership and runtime permissions remain unchanged.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub visible: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub text: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub padding: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub flex: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub gap: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub wrap: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub align: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub icon: Option<String>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InputStyle {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hint: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub rows: Option<u8>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Block {
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub inputs: BTreeMap<String, BTreeMap<String, InputStyle>>,
    pub id: String,
    pub kind: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub text: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub target: Option<String>,
    /// Snapshot presentation only. Projection and data belong to the reader.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub view: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub children: Vec<Block>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub style: super::appearance::Rules,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub variants: BTreeMap<String, Variant>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub icon: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub align: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub padding: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub gap: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub flex: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub min_width: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub max_width: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub min_height: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub max_height: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub wrap: Option<bool>,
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
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub targets: BTreeMap<String, View>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct View {
    /// Empty internally when omitted. Explicit "auto" overrides a parent.
    #[serde(
        default,
        skip_serializing_if = "String::is_empty",
        deserialize_with = "explicit_kind"
    )]
    pub kind: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub fields: Option<Vec<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub title: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub subtitle: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub time: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub clock: Option<String>,
    /// A completed interval freezes the elapsed value. Null means ongoing.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub end: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub metric: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub badge: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub group: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub icon: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub format: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub companion: Option<String>,
    /// Display precision by numeric field. Omission inherits the entire map.
    /// An explicit empty map restores the original display strings.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub decimals: Option<BTreeMap<String, u8>>,
    /// Filter the current display rows locally, using only projected fields.
    /// Omission inherits the parent setting. Explicit false switches it off.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub search: Option<bool>,
}

fn explicit_kind<'de, D: serde::Deserializer<'de>>(d: D) -> Result<String, D::Error> {
    let kind = String::deserialize(d)?;
    if kind.is_empty() {
        return Err(serde::de::Error::custom(
            "Omit kind to inherit the result view.",
        ));
    }
    Ok(kind)
}

impl Block {
    fn check_inputs(&self, symbol: &Symbol) -> Result<(), String> {
        for (name, rules) in &self.inputs {
            let field=symbol.adaptive_fields().find(|field| field.name==*name && field.control.is_some() && !name.split('.').any(|part|part.starts_with('_')))
                .ok_or_else(||format!("{} — a mapped input changed. Choose a public input or reset its appearance.",symbol.name))?;
            if rules.is_empty() || rules.len() > 96 || rules.contains_key("shared") {
                return Err("Edit shared input settings on the function. Use up to 96 specific targets per field.".into());
            }
            super::appearance::check_targets(rules)?;
            for rule in rules.values() {
                if rule == &InputStyle::default()
                    || [&rule.label, &rule.hint].into_iter().flatten().any(|s| {
                        s.trim().is_empty() || s.chars().count() > 256 || !crate::printable(s)
                    })
                {
                    return Err(format!("{}.{name} — provide plain field text up to 256 characters or reset the target.",symbol.name));
                }
                if rule.rows.is_some_and(|n| {
                    !(2..=40).contains(&n)
                        || !matches!(
                            field.control,
                            Some("text" | "nullable_text" | "textarea" | "nullable_textarea")
                        )
                }) {
                    return Err(format!(
                        "{}.{name} — choose 2 to 40 rows for a text field.",
                        symbol.name
                    ));
                }
            }
        }
        Ok(())
    }
}

impl FormOptions {
    fn check(&self, symbol: &Symbol) -> Result<(), &'static str> {
        if self == &Self::default() {
            return Err("Choose a form behavior or remove this override.");
        }
        if symbol.display_rows().is_some_and(|r| r.page_size.is_some())
            || (symbol.fields.is_empty() && shape::result(symbol).is_some())
        {
            return Err("Choose an action instead of a record reader.");
        }
        if self.confirmation.as_ref().is_some_and(|text| {
            text.trim().is_empty() || text.chars().count() > 256 || !crate::printable(text)
        }) {
            return Err("Choose a plain confirmation question of at most 256 characters.");
        }
        let inputs = symbol
            .fields
            .iter()
            .filter(|f| f.control.is_some())
            .map(|f| &f.name)
            .collect::<BTreeSet<_>>();
        let mut seen = BTreeSet::new();
        if self
            .clear_on_success
            .iter()
            .any(|name| !inputs.contains(name) || !seen.insert(name))
            || self
                .focus_on_success
                .as_ref()
                .is_some_and(|name| !inputs.contains(name))
        {
            return Err(
                "Choose distinct public input fields for clearing and a public input for focus.",
            );
        }
        Ok(())
    }
}

impl Views {
    pub(super) fn check(&self, shape: &ResultShape) -> Result<(), String> {
        if self == &Self::default() {
            return Err("Choose a result view or remove this override.".into());
        }
        if self.targets.is_empty() {
            for view in [&self.shared, &self.narrow, &self.wide]
                .into_iter()
                .flatten()
            {
                Self::check_view(shape, view, self.shared.as_ref())?;
            }
            return Ok(());
        }
        let mut rules = self.targets.clone();
        if rules.len() > 48
            || ["shared", "narrow", "wide"]
                .iter()
                .any(|name| rules.contains_key(*name))
        {
            return Err(
                "Keep width and shared settings outside targets and use at most 48 result targets."
                    .into(),
            );
        }
        for (key, view) in [
            ("shared", &self.shared),
            ("narrow", &self.narrow),
            ("wide", &self.wide),
        ] {
            if let Some(view) = view {
                rules.insert(key.into(), view.clone());
            }
        }
        super::appearance::check_targets(&rules)?;
        // Every intersection must remain valid, including less specific
        // properties inherited across different axes (web vs narrow+dark).
        let mut combinations = BTreeSet::new();
        let mut candidates = vec![BTreeSet::<&str>::new()];
        for axis in [
            &["native", "web"][..],
            &["narrow", "wide"],
            &["light", "dark"],
            &["linux", "android", "ios", "macos", "windows"],
        ] {
            let old = candidates.clone();
            for token in axis {
                for base in &old {
                    let mut axes = base.clone();
                    axes.insert(*token);
                    candidates.push(axes);
                }
            }
        }
        for axes in candidates {
            let mut matching: Vec<_> = rules
                .keys()
                .filter(|key| *key == "shared" || key.split('+').all(|a| axes.contains(a)))
                .collect();
            matching.sort_by_key(|key| {
                if *key == "shared" {
                    0
                } else {
                    key.split('+').count()
                }
            });
            if matching.is_empty() || !combinations.insert(matching.clone()) {
                continue;
            }
            let view = &rules[matching.pop().unwrap()];
            let mut inherited = serde_json::Map::new();
            for key in matching {
                inherited.extend(
                    serde_json::to_value(&rules[key])
                        .unwrap()
                        .as_object()
                        .unwrap()
                        .clone(),
                );
            }
            let parent = if inherited.is_empty() {
                None
            } else {
                Some(
                    serde_json::from_value::<View>(serde_json::Value::Object(inherited))
                        .map_err(|_| "Check inherited result settings.")?,
                )
            };
            Self::check_view(shape, view, parent.as_ref())?;
        }
        Ok(())
    }
    fn check_view(shape: &ResultShape, view: &View, base: Option<&View>) -> Result<(), String> {
        {
            if view == &View::default() {
                return Err("Choose a result property or remove this override.".into());
            }
            let kind = if view.kind.is_empty() {
                base.map(|v| v.kind.as_str())
                    .filter(|s| !s.is_empty())
                    .unwrap_or("auto")
            } else {
                view.kind.as_str()
            };
            if !matches!(
                kind,
                "auto"
                    | "table"
                    | "cards"
                    | "list"
                    | "grid"
                    | "timeline"
                    | "calendar"
                    | "summary"
                    | "chart"
                    | "json"
                    | "selection"
                    | "custom"
            ) {
                return Err("Choose a supported result view.".into());
            }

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
            let numeric = |name: &String| {
                fields.contains(name)
                    && shape
                        .fields
                        .iter()
                        .any(|f| f.name == *name && matches!(f.kind.as_str(), "int" | "float"))
            };
            if matches!(kind, "auto" | "table" | "list" | "cards" | "grid") {
                if let Some(decimals) = view.decimals.as_ref().or_else(|| base?.decimals.as_ref()) {
                    for (name, places) in decimals {
                        if *places > 6 {
                            return Err("Choose 0 to 6 decimal places.".into());
                        }
                        if !numeric(name) {
                            return Err("A decimal mapping needs a visible integer or float field. Restore the field or reset decimal formatting for this view.".into());
                        }
                    }
                }
            } else if view.decimals.is_some() {
                return Err(
                    "Use decimal formatting only on Automatic, table, list, cards or grid views."
                        .into(),
                );
            }
            let title = view.title.as_ref().or_else(|| base?.title.as_ref());
            let subtitle = view.subtitle.as_ref().or_else(|| base?.subtitle.as_ref());
            if kind == "custom" {
                if title.is_none() {
                    return Err("Choose a visible title field for the custom view.".into());
                }
                for field in [
                    view.badge.as_ref().or_else(|| base?.badge.as_ref()),
                    view.group.as_ref().or_else(|| base?.group.as_ref()),
                ]
                .into_iter()
                .flatten()
                {
                    if !fields.contains(field) {
                        return Err("Choose visible fields for grouping and badges.".into());
                    }
                }
                if view
                    .icon
                    .as_deref()
                    .is_some_and(|i| !matches!(i, "note" | "event" | "person" | "place" | "task"))
                    || view
                        .format
                        .as_deref()
                        .is_some_and(|f| !matches!(f, "plain" | "uppercase" | "lowercase"))
                    || view
                        .companion
                        .as_deref()
                        .is_some_and(|c| !matches!(c, "table" | "cards" | "list"))
                {
                    return Err("Choose a supported icon, title format and companion view.".into());
                }
            } else if view.badge.is_some()
                || view.group.is_some()
                || view.icon.is_some()
                || view.format.is_some()
                || view.companion.is_some()
            {
                return Err(
                    "Only custom views support badge, group, icon, format and companion.".into(),
                );
            }
            if kind == "selection" && title.is_none() {
                return Err("Select a visible title field for the local choice.".into());
            }
            if matches!(kind, "chart" | "summary") {
                let metric = view.metric.as_ref().or_else(|| base?.metric.as_ref());
                if kind == "chart" && metric.is_none() {
                    return Err("Choose a numeric field for the chart.".into());
                }
                if let Some(name) = metric {
                    if !numeric(name) || title == metric || subtitle == metric {
                        return Err(
                            "Choose a distinct visible integer or float field for the metric."
                                .into(),
                        );
                    }
                }
            } else if view.metric.is_some() {
                return Err("Only charts and summaries can specify a metric.".into());
            }
            let clock = view.clock.as_deref().or_else(|| base?.clock.as_deref());
            if view.end.is_some() && clock != Some("elapsed") {
                return Err("An end field requires an elapsed clock.".into());
            }
            let running=match clock {
                None | Some("absolute")=>false,
                Some("relative"|"elapsed"|"upcoming") if matches!(kind,"auto"|"table"|"list"|"cards"|"grid"|"timeline")=>true,
                _=>return Err("Choose relative, elapsed or upcoming for a record view, or absolute to reset the clock.".into())
            };
            if running || matches!(kind, "timeline" | "calendar") || view.time.is_some() {
                let time = view
                    .time
                    .as_ref()
                    .or_else(|| base?.time.as_ref())
                    .ok_or("Choose a date or datetime for this view.")?;
                if clock == Some("elapsed") {
                    if let Some(end) = view.end.as_ref().or_else(|| base?.end.as_ref()) {
                        if time == end
                            || !fields.contains(end)
                            || title == Some(end)
                            || subtitle == Some(end)
                            || !shape
                                .fields
                                .iter()
                                .any(|field| field.name == *end && field.kind == "datetime")
                        {
                            return Err(
                                "Choose a second visible datetime for the end of the interval."
                                    .into(),
                            );
                        }
                    }
                }
                if !fields.contains(time)
                    || title == Some(time)
                    || subtitle == Some(time)
                    || !shape.fields.iter().any(|f| {
                        f.name == *time && (f.kind == "datetime" || (!running && f.kind == "date"))
                    })
                {
                    if running {
                        return Err("Choose a distinct visible datetime for a live clock.".into());
                    }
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
    let (model, origins) =
        settings::resolve_design(super::project(symbols), text, scope, true, Some(&design))?;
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
    if let Some(members) = &design.members {
        let mut seen = BTreeSet::new();
        if members
            .iter()
            .any(|id| !eligible.contains(id) || !seen.insert(id))
        {
            return Err(
                "Review curated members. Include only distinct eligible tools from this module."
                    .into(),
            );
        }
    }
    if !design.forms.keys().all(|id| eligible.contains(id)) {
        return Err("Choose eligible forms from this module or reset stale form options.".into());
    }
    let mut results = BTreeMap::new();
    let mut bound = BTreeMap::new();
    for symbol in symbols.iter().filter(|s| {
        s.path
            .to_str()
            .is_some_and(|p| p.replace(std::path::MAIN_SEPARATOR, "/") == scope)
    }) {
        let target = format!("{scope}:{}", symbol.name);
        if eligible.contains(&target) {
            bound.insert(target.clone(), symbol);
            if let Some(options) = design.forms.get(&target) {
                options
                    .check(symbol)
                    .map_err(|e| format!("{target} — {e}"))?;
            }
            if let Some(result) = shape::result(symbol) {
                results.insert(target, result);
            }
        }
    }
    let manual = if model.layout == "sidebar" {
        BTreeSet::new()
    } else {
        manual_visibility(symbols, scope, &design)
    };
    blocks::check(&design.blocks, &eligible, scope, &manual)?;
    let hidden = &origins.organization.hidden;
    let visible = |id: &String| {
        bound.contains_key(id)
            && !hidden.contains(id)
            && design.members.as_ref().is_none_or(|ids| ids.contains(id))
    };
    let mut pending = design.blocks.iter().collect::<Vec<_>>();
    while let Some(block) = pending.pop() {
        pending.extend(&block.children);
        if let ("snapshot", Some(id)) = (block.kind.as_str(), &block.target) {
            snapshot::check(id, &design, &results, &bound, visible, scope)
                .map_err(|reason| format!("{scope} placement {} — {reason}", block.id))?;
        }
        if block.inputs.is_empty() {
            continue;
        }
        let symbol = block
            .target
            .as_ref()
            .and_then(|target| bound.get(target))
            .filter(|_| block.kind == "tool")
            .ok_or("Attach input presentation to a form placement.")?;
        block.check_inputs(symbol)?;
    }
    for (target, views) in &design.results {
        let shape=results.get(target).ok_or("Choose an eligible local tool with a known public record list or reset its result mapping.")?;
        views.check(shape).map_err(|e| format!("{target} — {e}"))?;
    }
    for (destination, source) in &design.result_sources {
        sources::check(&design, &results, hidden, destination, source)?;
    }
    let mut paged = bound
        .iter()
        .filter_map(|(id, symbol)| {
            let rows = symbol.display_rows()?;
            rows.page_size.map(|_| (id, &rows.after))
        })
        .peekable();
    if !design.prefills.is_empty() || paged.peek().is_some() {
        for (id, writers) in paged {
            if visible(id)
                && !writers
                    .iter()
                    .any(|name| visible(&format!("{scope}:{name}")))
            {
                return Err(format!(
                    "{id} — keep a linked writer visible or hide the paged history too."
                ));
            }
        }
        prefill::check(&design, &results, &bound, visible, scope)?;
    }
    Ok(Description {
        version: 1,
        curated: CURATED,
        nested: true,
        form_options: true,
        snapshots: true,
        design,
        results,
    })
}

pub const CURATED: bool = true;

/// Filter after inherited ordering and explicit hiding, never before.
pub fn visible(
    description: &Description,
    scope: &str,
    sections: &[super::Section],
) -> Vec<super::Section> {
    let allowed = description
        .design
        .members
        .as_ref()
        .map(|ids| ids.iter().collect::<BTreeSet<_>>());
    sections
        .iter()
        .filter_map(|section| {
            let names: Vec<_> = section
                .names
                .iter()
                .filter(|name| {
                    allowed
                        .as_ref()
                        .is_none_or(|set| set.contains(&format!("{scope}:{name}")))
                })
                .cloned()
                .collect();
            (!names.is_empty()).then(|| super::Section {
                label: section.label.clone(),
                names,
            })
        })
        .collect()
}

/// A proposed editor draft only. Runtime discovery still rejects stale designs.
/// Reset a single broken width, never membership, permissions or another tool.
/// Ambiguous repairs and custom target cascades require manual review.
pub fn propose_result_reset(
    symbols: &[Symbol],
    text: &str,
    scope: &str,
) -> Option<(String, String, &'static str)> {
    let draft = propose_result_resets(symbols, text, scope)?;
    let [(target, width)] = draft.resets.try_into().ok()?;
    Some((draft.proposal, target, width))
}

pub struct ResultRepair {
    pub proposal: String,
    pub resets: Vec<(String, &'static str)>,
}

/// Offer only the unique least removal. A valid alternative that keeps a
/// particular override means we cannot assume that override is stale.
/// The three built-in scopes have only eight subsets. Never enumerate a
/// cross-product of renderer, platform or custom target settings.
pub fn propose_result_resets(symbols: &[Symbol], text: &str, scope: &str) -> Option<ResultRepair> {
    let mut design = edit::read(text, scope).ok()?;
    let mappings = std::mem::take(&mut design.results);
    // Prefills depend on the projected columns. Revalidate every connection
    // with its view restored before returning a proposed change.
    let prefills = std::mem::take(&mut design.prefills);
    let result_sources = std::mem::take(&mut design.result_sources);
    let mut draft = describe_design(symbols, text, scope, design).ok()?;
    let mut resets = Vec::new();
    for (id, views) in mappings {
        let shape = draft.results.get(&id)?;
        if views.check(shape).is_ok() {
            draft.design.results.insert(id, views);
            continue;
        }
        if !views.targets.is_empty() || views == Views::default() {
            return None;
        }
        let mut required = 0b111;
        let mut alternatives = Vec::new();
        for mask in 1..=0b111 {
            let mut next = views.clone();
            let mut removed = Vec::new();
            for (bit, name, slot) in [
                (1, "shared", &mut next.shared),
                (2, "narrow", &mut next.narrow),
                (4, "wide", &mut next.wide),
            ] {
                if mask & bit != 0 && slot.take().is_some() {
                    removed.push(name);
                }
            }
            if next == Views::default() || next.check(shape).is_ok() {
                required &= mask;
                alternatives.push((mask, next, removed));
            }
        }
        let (_, next, removed) = alternatives
            .into_iter()
            .find(|(mask, _, _)| *mask == required)?;
        resets.extend(removed.into_iter().map(|width| (id.clone(), width)));
        if next != Views::default() {
            draft.design.results.insert(id, next);
        }
    }
    if resets.is_empty() {
        return None;
    }
    draft.design.prefills = prefills;
    draft.design.result_sources = result_sources;
    // The regular writer refuses rewrites that would discard manual comments.
    let proposal = plan(symbols, text, scope, &draft.design).ok()?;
    Some(ResultRepair { proposal, resets })
}

#[cfg(test)]
mod result_tests {
    use super::*;

    #[test]
    fn property_only_views_inherit_kind_and_validate_combined_mappings() {
        const FILE: &str = "activities.py";
        const ID: &str = "activities.py:activities";
        let source = include_str!("../../tests/fixtures/activities.py")
            .replace("author: str", "minutes: float");
        let symbols = crate::symbols_from_text(std::path::Path::new(FILE), &source).unwrap();
        let draft = |views| {
            serde_json::from_value::<Design>(serde_json::json!({"results":{ID:views}})).unwrap()
        };
        let base = "# retained\r\n";
        let mut design = draft(serde_json::json!({
            "shared":{"kind":"list"},
            "narrow":{"search":true, "decimals":{"minutes":2}},
            "targets":{"web":{"clock":"relative","time":"timestamp"}}
        }));
        let saved = plan(&symbols, base, FILE, &design).unwrap();
        assert_eq!(saved.matches("kind =").count(), 1);
        assert_eq!(describe(&symbols, &saved, FILE).unwrap().design, design);
        let shared = |design: &mut Design, kind: &str| {
            design
                .results
                .get_mut(ID)
                .unwrap()
                .shared
                .as_mut()
                .unwrap()
                .kind = kind.into()
        };
        shared(&mut design, "cards");
        let updated = plan(&symbols, &saved, FILE, &design).unwrap();
        assert_eq!(updated.matches("kind =").count(), 1);
        assert_eq!(describe(&symbols, &updated, FILE).unwrap().design, design);
        assert_eq!(
            plan(&symbols, &updated, FILE, &Design::default()).unwrap(),
            base
        );
        shared(&mut design, "json");
        assert!(plan(&symbols, &updated, FILE, &design).is_err());
        design.results.get_mut(ID).unwrap().targets.clear();
        design
            .results
            .get_mut(ID)
            .unwrap()
            .narrow
            .as_mut()
            .unwrap()
            .kind = "auto".into();
        let reset = plan(&symbols, &updated, FILE, &design).unwrap();
        assert_eq!(describe(&symbols, &reset, FILE).unwrap().design, design);
        let crossed = draft(
            serde_json::json!({"narrow":{"fields":["title"]},"targets":{"web":{"kind":"chart","metric":"minutes"}}}),
        );
        assert!(plan(&symbols, base, FILE, &crossed).is_err());
        for value in ["", "bogus"] {
            assert!(describe(&symbols, &saved.replace("list", value), FILE).is_err());
        }
        let empty = draft(serde_json::json!({"shared":{}}));
        assert!(plan(&symbols, base, FILE, &empty).is_err());
    }
    #[test]
    fn local_search_round_trips_without_expanding_the_projection() {
        const FILE: &str = "activities.py";
        const ID: &str = "activities.py:activities";
        let symbols = crate::symbols_from_text(
            std::path::Path::new(FILE),
            include_str!("../../tests/fixtures/activities.py"),
        )
        .unwrap();
        let base = "# keep\r\n";
        let mut design: Design = serde_json::from_value(serde_json::json!({
            "results": {ID: {
                "shared": {"kind":"table", "fields":["title"], "search":true},
                "narrow": {"kind":"cards", "search":false},
                "wide": {"kind":"list"},
                "targets": {"web+narrow": {"kind":"grid", "search":true}}
            }}
        }))
        .unwrap();
        let saved = plan(&symbols, base, FILE, &design).unwrap();
        assert_eq!(saved.matches("search = true").count(), 2);
        assert_eq!(saved.matches("search = false").count(), 1);
        let reopened = describe(&symbols, &saved, FILE).unwrap();
        assert_eq!(reopened.design, design);
        let views = &reopened.design.results[ID];
        assert_eq!(views.wide.as_ref().unwrap().search, None);
        assert_eq!(views.narrow.as_ref().unwrap().search, Some(false));
        assert_eq!(views.targets["web+narrow"].search, Some(true));

        let edit = design.results.get_mut(ID).unwrap();
        edit.targets.get_mut("web+narrow").unwrap().search = None;
        let reset = plan(&symbols, &saved, FILE, &design).unwrap();
        assert_eq!(reset.matches("search = true").count(), 1);
        assert_eq!(describe(&symbols, &reset, FILE).unwrap().design, design);
        assert_eq!(
            plan(&symbols, &reset, FILE, &Design::default()).unwrap(),
            base
        );

        let tied = saved.replace("web+narrow", "web");
        assert!(describe(&symbols, &tied, FILE).unwrap_err().contains("tie"));
        for invalid in [
            saved.replace("search = true", "search = 'true'"),
            saved.replace("title", "_internal"),
        ] {
            assert!(describe(&symbols, &invalid, FILE).is_err(), "{invalid}");
        }
    }

    #[test]
    fn decimal_maps_inherit_replace_or_clear_as_one_property() {
        let shape = ResultShape {
            columns: ["label", "count", "price"].map(String::from).to_vec(),
            fields: [("label", "str"), ("count", "int"), ("price", "float")]
                .map(|(name, kind)| Field {
                    name: name.into(),
                    kind: kind.into(),
                })
                .to_vec(),
        };
        let check = |text: &str| serde_json::from_str::<Views>(text).unwrap().check(&shape);
        check(
            r#"{
            "shared":{"kind":"auto","decimals":{"count":0,"price":6}},
            "narrow":{"kind":"cards","fields":["count"],"decimals":{"count":1}},
            "wide":{"kind":"list","fields":["label"],"decimals":{}},
            "targets":{"web+narrow":{"kind":"grid"},"web+wide":{"kind":"table"}}
        }"#,
        )
        .unwrap();
        check(r#"{"shared":{"kind":"cards","decimals":{"price":2}},"wide":{"kind":"json","fields":["label"]}}"#).unwrap();
        for text in [
            r#"{"shared":{"kind":"table","decimals":{"count":7}}}"#,
            r#"{"shared":{"kind":"cards","decimals":{"label":1}}}"#,
            r#"{"shared":{"kind":"list","decimals":{"_private":1}}}"#,
            r#"{"shared":{"kind":"auto","decimals":{"price":2}},"wide":{"kind":"list","fields":["label"]}}"#,
            r#"{"targets":{"web":{"kind":"auto","decimals":{"count":2}},"narrow+dark":{"kind":"cards","fields":["price"]}}}"#,
            r#"{"shared":{"kind":"json","decimals":{}}}"#,
            r#"{"shared":{"kind":"summary","metric":"price","decimals":{"price":2}}}"#,
            r#"{"shared":{"kind":"custom","title":"label","decimals":{"count":0}}}"#,
        ] {
            assert!(check(text).unwrap_err().contains("decimal"), "{text}");
        }
        let tie = r#"{"wide":{"kind":"grid","decimals":{"price":2}},"targets":{"web":{"kind":"table","decimals":{}}}}"#;
        assert!(check(tie).unwrap_err().contains("tie"));
    }

    #[test]
    fn decimal_precision_round_trips_and_stale_repair_keeps_other_settings() {
        const FILE: &str = "activities.py";
        const ID: &str = "activities.py:activities";
        let module = include_str!("../../tests/fixtures/activities.py")
            .replace("author: str", "minutes: float");
        let symbols = crate::symbols_from_text(std::path::Path::new(FILE), &module).unwrap();
        let base = "# keep\r\n[visual.\"activities.py\"]\r\nversion = 1\r\n[visual.\"activities.py\".results.\"activities.py:activities\"]\r\nwide = {kind='table'} # desktop\r\n";
        let mut design = describe(&symbols, base, FILE).unwrap().design;
        let view = design.results.get_mut(ID).unwrap();
        view.narrow = Some(View {
            kind: "cards".into(),
            decimals: Some(BTreeMap::from([("minutes".into(), 2)])),
            ..Default::default()
        });
        let saved = plan(&symbols, base, FILE, &design).unwrap();
        assert!(saved.contains("decimals = { minutes = 2 }"));
        assert_eq!(describe(&symbols, &saved, FILE).unwrap().design, design);
        let reset = saved.replace("{ minutes = 2 }", "{}");
        let parsed = describe(&symbols, &reset, FILE).unwrap();
        let json = serde_json::to_value(&parsed.design.results[ID]).unwrap();
        assert_eq!(json["narrow"]["decimals"], serde_json::json!({}));
        assert!(json["wide"].get("decimals").is_none());
        let annotated = saved.replace("narrow = ", "# phone\r\nnarrow = ");
        let cleared = plan(&symbols, &annotated, FILE, &parsed.design).unwrap();
        assert_eq!(cleared, annotated.replace("{ minutes = 2 }", "{  }"));
        assert_eq!(
            describe(&symbols, &cleared, FILE).unwrap().design,
            parsed.design
        );
        for value in ["-1", "1.5", "256", "true"] {
            assert!(describe(
                &symbols,
                &saved.replace("minutes = 2", &format!("minutes = {value}")),
                FILE
            )
            .is_err());
        }
        let changed = crate::symbols_from_text(
            std::path::Path::new(FILE),
            &module.replace("minutes: float", "minutes: str"),
        )
        .unwrap();
        let error = describe(&changed, &saved, FILE).unwrap_err();
        assert!(error.contains(ID) && error.contains("decimal"));
        let (proposal, target, layer) = propose_result_reset(&changed, &saved, FILE).unwrap();
        assert_eq!(
            (proposal.as_str(), target.as_str(), layer),
            (base, ID, "narrow")
        );
    }

    #[test]
    fn inherited_roles_use_only_selected_typed_columns() {
        let shape = ResultShape {
            columns: ["name", "amount", "at"].map(String::from).to_vec(),
            fields: [("name", "str"), ("amount", "int"), ("at", "datetime")]
                .map(|(name, kind)| Field {
                    name: name.into(),
                    kind: kind.into(),
                })
                .to_vec(),
        };
        let check = |text: &str| serde_json::from_str::<Views>(text).unwrap().check(&shape);
        for text in [
            r#"{"shared":{"kind":"summary","metric":"amount"},"wide":{"kind":"chart","title":"name"}}"#,
            r#"{"shared":{"kind":"calendar","time":"at"},"narrow":{"kind":"timeline"}}"#,
            r#"{"shared":{"kind":"json"},"wide":{"kind":"selection","title":"name"}}"#,
            r#"{"wide":{"kind":"summary"}}"#,
            r#"{"narrow":{"kind":"cards","title":"name"},"targets":{"web+narrow":{"kind":"selection"}}}"#,
            r#"{"shared":{"kind":"custom","title":"name","badge":"amount","group":"at","format":"uppercase","icon":"task","companion":"table"},"narrow":{"kind":"cards","fields":["name"]}}"#,
        ] {
            check(text).unwrap();
        }
        for text in [
            r#"{"wide":{"kind":"chart"}}"#,
            r#"{"wide":{"kind":"table"},"targets":{"web":{"kind":"cards"}}}"#,
            r#"{"targets":{"native":{"kind":"list","fields":["amount"]},"narrow+dark":{"kind":"cards","title":"name"}}}"#,
            r#"{"targets":{"narrow":{"kind":"cards"}}}"#,
            r#"{"wide":{"kind":"custom"}}"#,
            r#"{"shared":{"kind":"custom","title":"name","badge":"amount"},"wide":{"kind":"custom","fields":["name"]}}"#,
            r#"{"wide":{"kind":"custom","title":"name","group":"_private"}}"#,
            r#"{"wide":{"kind":"custom","title":"name","icon":"https://example.org"}}"#,
            r#"{"wide":{"kind":"custom","title":"name","companion":"custom"}}"#,
            r#"{"wide":{"kind":"chart","metric":"name"}}"#,
            r#"{"wide":{"kind":"summary","metric":"_secret"}}"#,
            r#"{"wide":{"kind":"calendar","time":"amount"}}"#,
            r#"{"wide":{"kind":"selection"}}"#,
            r#"{"shared":{"kind":"chart","metric":"amount"},"wide":{"kind":"summary","fields":["name"]}}"#,
        ] {
            assert!(check(text).is_err(), "{text}");
        }
    }
}
