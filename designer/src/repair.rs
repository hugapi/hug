//! Repair only names that hug previously accepted for this exact companion.
//! A failed open can offer choices, never a proposed edit or a save.

use crate::storage::Snapshot;
use hug_render::preview;
use hug_source::Symbol;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::PathBuf,
};

const UNAVAILABLE: &str =
    "Reopen the form. If the saved settings no longer match, repair the companion in a text editor.";
const CHOICES: &str = "Remap or discard each stale field exactly once.";
const COLLISION: &str = "Choose distinct public fields without saved settings.";
const ORDER: &str = "Remap the saved order, list each current field once, or restore source order.";

/// Keep this in memory on one discovered target. Never deserialize a baseline
/// from the client or construct one from a failing presentation.
pub struct Baseline {
    source: PathBuf,
    function: String,
    companion: [u8; 32],
    overrides: Value,
    order: Option<Vec<String>>,
    issued: Option<(String, String)>,
}

/// Only previously public names and property identifiers. Never echo content
/// from the invalid file, other functions, labels, hints or comments.
#[derive(Serialize)]
pub struct Notice {
    stale: BTreeMap<String, Vec<&'static str>>,
    fields: Vec<String>,
    candidates: Vec<String>,
    order: Option<Vec<String>>,
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    Review,
    Save,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Plan {
    // A present null explicitly discards a field. An omitted key is an error.
    #[serde(deserialize_with = "choices")]
    fields: BTreeMap<String, Option<String>>,
    order: Option<Order>,
}

// A duplicate JSON name must not silently replace a remap with a discard.
fn choices<'de, D: serde::Deserializer<'de>>(
    input: D,
) -> Result<BTreeMap<String, Option<String>>, D::Error> {
    struct Choices;
    impl<'de> serde::de::Visitor<'de> for Choices {
        type Value = BTreeMap<String, Option<String>>;

        fn expecting(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            formatter.write_str(CHOICES)
        }

        fn visit_map<M: serde::de::MapAccess<'de>>(
            self,
            mut map: M,
        ) -> Result<Self::Value, M::Error> {
            let mut choices = BTreeMap::new();
            while let Some((key, value)) = map.next_entry()? {
                if choices.insert(key, value).is_some() {
                    return Err(serde::de::Error::custom(CHOICES));
                }
            }
            Ok(choices)
        }
    }
    input.deserialize_map(Choices)
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Order {
    Remap,
    Reset,
    Replace(Vec<String>),
}

impl Baseline {
    /// Call after a successful open, including hug validation, rendering and
    /// a revision recheck. Require the separately loaded sparse overrides to
    /// reproduce exactly the text we validated, even during an external edit.
    pub fn remember(symbol: &Symbol, snapshot: &Snapshot, overrides: &Value) -> Option<Self> {
        if overrides.get("fields").is_none() && overrides.get("order").is_none() {
            return None;
        }
        preview::candidate(symbol, snapshot.toml()).ok()?;
        if let Some(fields) = overrides.get("fields") {
            if fields
                .as_object()?
                .values()
                .any(|props| !props.as_object().is_some_and(|v| !v.is_empty()))
            {
                return None;
            }
        }
        if snapshot.edit(&symbol.name, overrides).ok()? != snapshot.toml() {
            return None;
        }
        let order = overrides
            .get("order")
            .map(|v| serde_json::from_value(v.clone()))
            .transpose()
            .ok()?;
        Some(Self {
            source: symbol.path.clone(),
            function: symbol.name.clone(),
            companion: Sha256::digest(snapshot.toml()).into(),
            overrides: overrides.clone(),
            order,
            issued: None,
        })
    }

    /// Reopening the same warning in a second window shares its revision.
    /// Replacing this baseline invalidates the warning, even if someone
    /// later restores the same on-disk bytes.
    pub fn issue(&mut self, snapshot: &Snapshot) -> Result<&str, String> {
        if self.issued_revision(snapshot).is_none() {
            let mut nonce = [0; 16];
            getrandom::fill(&mut nonce).map_err(|_| UNAVAILABLE)?;
            let token = format!("repair-{:032x}", u128::from_be_bytes(nonce));
            self.issued = Some((snapshot.revision().to_owned(), token));
        }
        self.issued_revision(snapshot)
            .ok_or_else(|| UNAVAILABLE.into())
    }

    pub fn issued_revision(&self, snapshot: &Snapshot) -> Option<&str> {
        let (revision, token) = self.issued.as_ref()?;
        (revision == snapshot.revision()).then_some(token)
    }

    /// A failed open does not attempt a fallback validation against guessed
    /// names. Compare the old, validated keys to the new public field set.
    pub fn notice(&self, symbol: &Symbol, snapshot: &Snapshot) -> Option<Notice> {
        if !symbol.public
            || self.source != symbol.path
            || self.function != symbol.name
            || self.companion != <[u8; 32]>::from(Sha256::digest(snapshot.toml()))
        {
            return None;
        }
        let fields: Vec<_> = symbol.fields.iter().map(|f| f.name.clone()).collect();
        let current: BTreeSet<_> = fields.iter().collect();
        let mut saved = BTreeMap::<String, Vec<_>>::new();
        if let Some(captions) = self.overrides.get("fields") {
            for (name, options) in captions.as_object()? {
                let keys = saved.entry(name.clone()).or_default();
                for property in ["label", "hint", "rows"] {
                    if options.get(property).is_some() {
                        keys.push(property);
                    }
                }
            }
        }
        if let Some(order) = &self.order {
            for name in order {
                saved.entry(name.clone()).or_default().push("order");
            }
        }
        let candidates = fields
            .iter()
            .filter(|name| !saved.contains_key(*name))
            .cloned()
            .collect::<Vec<_>>();
        saved.retain(|name, _| !current.contains(name));
        // A previous public string may now be a choice or a number. Keep
        // the label, hint and order. Offer removal of the height alone.
        for field in &symbol.fields {
            if !matches!(field.control, Some("text" | "nullable_text"))
                && self.overrides["fields"][&field.name].get("rows").is_some()
            {
                saved.insert(field.name.clone(), vec!["rows"]);
            }
        }
        if saved.is_empty() && (self.order.is_none() || candidates.is_empty()) {
            return None;
        }
        Some(Notice {
            stale: saved,
            fields,
            candidates,
            order: self.order.clone(),
        })
    }

    /// Build a reviewed candidate in memory. The editor still checks both
    /// revisions and the review digest before invoking Snapshot::save.
    pub fn apply(
        &self,
        symbol: &Symbol,
        snapshot: &Snapshot,
        plan: &Plan,
    ) -> Result<(String, String, Value), String> {
        let notice = self.notice(symbol, snapshot).ok_or(UNAVAILABLE)?;
        if !notice.stale.keys().eq(plan.fields.keys()) {
            return Err(CHOICES.into());
        }
        let mut candidates: BTreeSet<_> = notice.candidates.iter().collect();
        let mut draft = self.overrides.clone();
        for (old, target) in &plan.fields {
            if notice.fields.contains(old) {
                if target.is_some() {
                    return Err(CHOICES.into());
                }
                let fields = draft
                    .get_mut("fields")
                    .and_then(Value::as_object_mut)
                    .ok_or(UNAVAILABLE)?;
                let options = fields
                    .get_mut(old)
                    .and_then(Value::as_object_mut)
                    .ok_or(UNAVAILABLE)?;
                options.remove("rows").ok_or(UNAVAILABLE)?;
                if options.is_empty() {
                    fields.remove(old);
                }
                continue;
            }
            if target.as_ref().is_some_and(|name| !candidates.remove(name)) {
                return Err(COLLISION.into());
            }
            if let Some(fields) = draft.get_mut("fields").and_then(Value::as_object_mut) {
                if let (Some(options), Some(name)) = (fields.remove(old), target) {
                    fields.insert(name.clone(), options);
                }
            }
        }
        match (&self.order, &plan.order) {
            (None, None) => {}
            (Some(_), Some(Order::Reset)) => {
                draft.as_object_mut().ok_or(UNAVAILABLE)?.remove("order");
            }
            (Some(previous), Some(Order::Remap)) => {
                draft["order"] = previous
                    .iter()
                    .filter_map(|name| {
                        if notice.fields.contains(name) {
                            Some(name)
                        } else {
                            plan.fields.get(name).map_or(Some(name), Option::as_ref)
                        }
                    })
                    .cloned()
                    .map(Value::String)
                    .collect();
            }
            (Some(_), Some(Order::Replace(order))) => {
                draft["order"] = Value::from(order.clone());
            }
            _ => return Err(ORDER.into()),
        }
        if draft
            .get("fields")
            .and_then(Value::as_object)
            .is_some_and(|fields| fields.is_empty())
        {
            draft.as_object_mut().ok_or(UNAVAILABLE)?.remove("fields");
        }
        let text = snapshot.edit(&self.function, &draft)?;
        let validated = preview::candidate(symbol, &text).map_err(|_| ORDER)?;
        let html = preview::render(symbol, &validated)?;
        Ok((text, html, draft))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use hug_render::load_presentation;
    use serde_json::json;
    use std::fs;

    const SOURCE: &str = "weight: float, international: bool, _actor: str";
    const RENAMED: &str = "mass: float, international: bool, _actor: str";
    const SETTINGS: &str = r#"[quote]
button = 'Keep'
order = ['international', 'weight'] # keep order note
[quote.fields.weight]
label = 'Mass <kg>'
hint = 'Add packaging' # retain note
[other]
button = 'sibling-canary'
"#;

    struct Project {
        _dir: tempfile::TempDir,
        path: PathBuf,
    }

    impl Project {
        fn new(settings: &str) -> Self {
            let dir = tempfile::tempdir().unwrap();
            let path = dir.path().canonicalize().unwrap().join("board.py");
            fs::write(path.with_extension("hug.toml"), settings).unwrap();
            Self { _dir: dir, path }
        }

        fn source(&self, parameters: &str) -> (Symbol, Snapshot) {
            let source = format!("raise RuntimeError('never import')\ndef quote({parameters}):\n    raise RuntimeError('never run')\n");
            fs::write(&self.path, source).unwrap();
            let symbol = hug_source::resolve(self.path.parent().unwrap(), "quote").unwrap();
            (symbol, Snapshot::read(&self.path).unwrap())
        }

        fn baseline(&self) -> Baseline {
            let (symbol, before) = self.source(SOURCE);
            let names = symbol
                .fields
                .iter()
                .map(|f| f.name.clone())
                .collect::<Vec<_>>();
            let saved = load_presentation(&self.path, &symbol.name, &names).unwrap();
            let validated = preview::candidate(&symbol, before.toml()).unwrap();
            preview::render(&symbol, &validated).unwrap();
            let baseline = Baseline::remember(&symbol, &before, &saved).unwrap();
            assert!(baseline.notice(&symbol, &before).is_none());
            baseline
        }

        fn settings(&self) -> String {
            fs::read_to_string(self.path.with_extension("hug.toml")).unwrap()
        }
    }

    fn plan(value: Value) -> Plan {
        serde_json::from_value(value).unwrap()
    }

    #[test]
    fn new_numeric_type_can_drop_only_rows_while_retaining_label_and_order() {
        let initial = "[quote]\nwrap_result=false\norder=['other','item']\n[quote.fields.item]\nlabel='Details'\nrows=8\n";
        let project = Project::new(initial);
        let (symbol, old) = project.source("item: str, other: int");
        let options =
            hug_render::load_presentation(&symbol.path, "quote", &["item".into(), "other".into()])
                .unwrap();
        let baseline = Baseline::remember(&symbol, &old, &options).unwrap();
        let (symbol, current) = project.source("item: int, other: int");
        assert!(preview::candidate(&symbol, current.toml()).is_err());
        let notice = baseline.notice(&symbol, &current).unwrap();
        assert_eq!(notice.stale["item"], ["rows"]);
        assert!(baseline
            .apply(
                &symbol,
                &current,
                &plan(json!({"fields":{"item":"other"},"order":"remap"}))
            )
            .is_err());
        let (updated, _, _) = baseline
            .apply(
                &symbol,
                &current,
                &plan(json!({"fields":{"item":null},"order":"remap"})),
            )
            .unwrap();
        assert_eq!(updated, initial.replace("rows=8\n", ""));
        assert_eq!(project.settings(), initial);
    }

    #[test]
    fn source_only_rename_offers_names_then_previews_exact_repair_without_writing() {
        let project = Project::new(SETTINGS);
        let baseline = project.baseline();
        let (symbol, snapshot) = project.source(RENAMED);
        let python = fs::read(&project.path).unwrap();
        assert!(preview::candidate(&symbol, snapshot.toml()).is_err());
        let notice = baseline.notice(&symbol, &snapshot).unwrap();
        assert_eq!(
            json!(notice),
            json!({
                "stale": {"weight":["label","hint","order"]},
                "fields": ["mass","international"], "candidates":["mass"],
                "order": ["international","weight"]
            })
        );
        let choice = plan(json!({"fields":{"weight":"mass"},"order":"remap"}));
        let (text, html, _) = baseline.apply(&symbol, &snapshot, &choice).unwrap();
        assert!(text.contains("order = ['international', \"mass\"] # keep order note"));
        assert!(text.contains("[quote.fields.mass]"));
        assert!(text.contains("# retain note"));
        assert!(text.contains("[other]\nbutton = 'sibling-canary'\n"));
        assert!(html.contains("Mass &lt;kg&gt;") && html.contains("Add packaging"));
        assert!(html.contains("Keep") && !html.contains("sibling-canary"));
        assert!(!html.contains(r#"name="weight""#) && !html.contains("_actor"));
        assert!(
            html.find(r#"name="international""#).unwrap() < html.find(r#"name="mass""#).unwrap()
        );
        assert_eq!(project.settings(), SETTINGS);
        assert_eq!(fs::read(&project.path).unwrap(), python);
        // Only the caller can commit a reviewed change.
        snapshot.save(&text).unwrap();
        let saved = preview::candidate(&symbol, &project.settings()).unwrap();
        assert_eq!(preview::render(&symbol, &saved).unwrap(), html);
        assert!(baseline
            .notice(&symbol, &Snapshot::read(&project.path).unwrap())
            .is_none());
    }

    #[test]
    fn explicitly_discard_a_caption_and_restore_order_or_remove_last_table() {
        for settings in [SETTINGS, "[quote.fields.weight]\nlabel = 'Mass <kg>'\n"] {
            let project = Project::new(settings);
            let baseline = project.baseline();
            let (symbol, snapshot) = project.source(RENAMED);
            let mut request = json!({"fields":{"weight":null}});
            if settings == SETTINGS {
                request["order"] = json!("reset");
            }
            let (text, html, _) = baseline.apply(&symbol, &snapshot, &plan(request)).unwrap();
            assert!(!text.contains("[quote.fields.") && !text.contains("order ="));
            assert!(!html.contains("&lt;kg&gt;") && html.contains("name=\"mass\""));
            if settings == SETTINGS {
                assert!(text.contains("button = 'Keep'") && text.contains("# retain note"));
            } else {
                assert_eq!(text, "");
            }
            assert_eq!(project.settings(), settings);
        }
    }

    #[test]
    fn order_only_additions_and_removals_need_an_explicit_complete_order() {
        let settings = "[quote]\norder = ['international','weight']\n";
        let project = Project::new(settings);
        let base = project.baseline();
        let (symbol, snapshot) = project.source("weight: float, international: bool, gift: bool");
        let notice = base.notice(&symbol, &snapshot).unwrap();
        assert!(notice.stale.is_empty());
        for bad in [
            json!({"fields":{}}),
            json!({"fields":{}, "order":"remap"}),
            json!({"fields":{}, "order":{"replace":["international","gift","gift"]}}),
            json!({"fields":{}, "order":{"replace":["international","gift","_canary"]}}),
        ] {
            assert_eq!(
                base.apply(&symbol, &snapshot, &plan(bad)).unwrap_err(),
                ORDER
            );
        }
        let choice =
            plan(json!({"fields":{}, "order":{"replace":["gift","international","weight"]}}));
        let (text, _, _) = base.apply(&symbol, &snapshot, &choice).unwrap();
        assert!(text.contains(r#"["gift", "international", "weight"]"#));
        let (symbol, snapshot) = project.source("international: bool");
        assert_eq!(
            json!(base.notice(&symbol, &snapshot).unwrap())["stale"],
            json!({"weight":["order"]})
        );
        let choice = plan(json!({"fields":{"weight":null}, "order":"remap"}));
        let (text, _, _) = base.apply(&symbol, &snapshot, &choice).unwrap();
        assert!(!text.contains("weight") && text.contains("international"));
        assert_eq!(project.settings(), settings);
    }

    #[test]
    fn reject_implicit_discard_collisions_untrusted_properties_and_unknown_names() {
        let project = Project::new(SETTINGS);
        let base = project.baseline();
        let (symbol, snapshot) = project.source(RENAMED);
        for bad in [
            json!({"fields":{}, "order":"reset"}),
            json!({"fields":{"weight":"mass"}}),
            json!({"fields":{"weight":"international"}, "order":"reset"}),
            json!({"fields":{"weight":"_actor"}, "order":"reset"}),
            json!({"fields":{"weight":"canary"}, "order":"remap"}),
            json!({"fields":{"weight":"mass","foo":null}, "order":"remap"}),
        ] {
            let error = base.apply(&symbol, &snapshot, &plan(bad)).unwrap_err();
            assert!(!error.contains("canary") && !error.contains("_actor"));
        }
        let (symbol, snapshot) = project.source("mass: float");
        let choice =
            plan(json!({"fields":{"weight":"mass", "international":"mass"}, "order":"reset"}));
        assert_eq!(
            base.apply(&symbol, &snapshot, &choice).unwrap_err(),
            COLLISION
        );
        assert!(serde_json::from_str::<Plan>(
            r#"{"fields":{"weight":"mass","weight":null},"order":"reset"}"#
        )
        .is_err());
        for bad in [
            json!({"fields":{}, "button":"run"}),
            json!({"fields":{"weight":{"label":"mine"}}}),
            json!({"fields":{}, "order":"implicit"}),
        ] {
            assert!(serde_json::from_value::<Plan>(bad).is_err());
        }
        assert_eq!(project.settings(), SETTINGS);
    }

    #[test]
    fn cold_invalid_changed_private_or_wrong_target_never_unlock_a_repair() {
        let project = Project::new(SETTINGS);
        let base = project.baseline();
        let (mut symbol, snapshot) = project.source(RENAMED);
        let choice = plan(json!({"fields":{"weight":"mass"}, "order":"remap"}));
        let forged = json!({"fields":{"weight":{"label":"canary"}}});
        assert!(Baseline::remember(&symbol, &snapshot, &forged).is_none());
        symbol.public = false;
        assert!(base.notice(&symbol, &snapshot).is_none());
        symbol.public = true;
        symbol.name = "other".into();
        assert!(base.notice(&symbol, &snapshot).is_none());
        symbol.name = "quote".into();
        let other = Project::new(SETTINGS);
        let (other_symbol, other_snapshot) = other.source(RENAMED);
        assert!(base.notice(&other_symbol, &other_snapshot).is_none());
        for changed in [
            format!("{SETTINGS}# External note\n"),
            "[quote.fields._canary]\nlabel='canary'".into(),
            "[quote]\ncredential='canary'".into(),
            "broken = ['canary'".into(),
        ] {
            fs::write(project.path.with_extension("hug.toml"), &changed).unwrap();
            let current = Snapshot::read(&project.path).unwrap();
            assert!(base.notice(&symbol, &current).is_none());
            assert_eq!(
                base.apply(&symbol, &current, &choice).unwrap_err(),
                UNAVAILABLE
            );
            assert!(Baseline::remember(&symbol, &current, &forged).is_none());
            assert_eq!(project.settings(), changed);
        }
    }
}
