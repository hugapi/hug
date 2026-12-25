//! Compare named registrations, without assuming a provider is an access check.
use super::Report;
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const INVALID: &str =
    "Invalid runtime snapshot. Export it with hug inspect --runtime app.py --json.";
const SCOPE: &str = "Runtime registrations only. Provider counts do not establish equivalent protection. Access rules, side effects and actual response bytes remain unverified.";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    name: String,
    #[serde(rename = "type")]
    kind: String,
    required: bool,
    // Null means unknown. A missing key means this is not the versioned format.
    #[serde(deserialize_with = "Deserialize::deserialize")]
    default: Option<String>,
    #[serde(deserialize_with = "Deserialize::deserialize")]
    choices: Option<Vec<String>>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Binding {
    kind: String,
    name: String,
    function: String,
    line: u64,
    inputs: Vec<Input>,
    #[serde(deserialize_with = "Deserialize::deserialize")]
    output: Option<Vec<String>>,
    output_kind: Option<String>,
    providers: u64,
}

fn public(name: &str) -> bool {
    name.starts_with(char::is_alphabetic) && name.chars().all(|c| c == '_' || c.is_alphanumeric())
}

fn unique<T: Ord>(items: &[T]) -> bool {
    items.iter().collect::<BTreeSet<_>>().len() == items.len()
}

type Bindings = BTreeMap<(String, String), Binding>;

fn parse(snapshot: &Value) -> Result<Bindings, String> {
    if snapshot["version"] != 1 {
        return Err(
            "Unsupported snapshot version. Export both snapshots with the same Hug version.".into(),
        );
    }
    if snapshot["evidence"] != "runtime" {
        return Err(
            "Evidence mismatch. Compare two runtime snapshots or two source snapshots.".into(),
        );
    }
    let mut bindings = Bindings::new();
    for item in snapshot["bindings"].as_array().ok_or(INVALID)? {
        let b: Binding = serde_json::from_value(item.clone()).map_err(|_| INVALID)?;
        let mut names = BTreeSet::new();
        if !matches!(b.kind.as_str(), "get" | "post" | "page" | "ui" | "cli")
            || b.name.is_empty()
            || (b.kind != "cli" && !b.name.starts_with('/'))
            || !b
                .name
                .chars()
                .all(|c| c.is_alphanumeric() || c.is_ascii_graphic())
            || b.line == 0
            || b.function.is_empty()
            || b.inputs.iter().any(|f| {
                !public(&f.name)
                    || !names.insert(&f.name)
                    || f.kind.is_empty()
                    || f.choices.as_ref().is_some_and(|v| !unique(v))
            })
            || b.output
                .as_ref()
                .is_some_and(|v| !unique(v) || v.iter().any(|p| !p.split('.').all(public)))
        {
            return Err(INVALID.into());
        }
        if bindings
            .insert((b.kind.clone(), b.name.clone()), b)
            .is_some()
        {
            return Err(INVALID.into());
        }
    }
    Ok(bindings)
}

impl Input {
    fn unknown(&self) -> bool {
        (!self.required && self.default.is_none())
            || self.choices.is_none()
            || matches!(self.kind.as_str(), "unknown" | "unresolved")
    }

    fn compare(&self, old: &Self, report: &mut Report) {
        let name = Some(self.name.as_str());
        if old.kind != self.kind {
            report.add("type", name, "accepted input type changed", true);
        }
        if old.required != self.required {
            report.add(
                "required",
                name,
                if self.required {
                    "now required"
                } else {
                    "now optional"
                },
                !self.required,
            );
        }
        if !self.required
            && !old.required
            && self.default.is_some()
            && old.default.is_some()
            && self.default != old.default
        {
            report.add(
                "default",
                name,
                "default changed for callers omitting this input",
                false,
            );
        }
        if let (Some(before), Some(after)) = (&old.choices, &self.choices) {
            let left: BTreeSet<_> = before.iter().collect();
            let right: BTreeSet<_> = after.iter().collect();
            if !left.is_subset(&right) {
                report.add("choices_removed", name, "previous choices removed", false);
            }
            if !right.is_subset(&left) {
                report.add("choices_added", name, "new choices accepted", true);
            }
            if left == right && before != after {
                report.add("choices_order", name, "choice order changed", false);
            }
        }
    }
}

impl Binding {
    fn compare(&self, old: Option<&Self>, report: &mut Report) {
        if let Some(old) = old {
            if self.function != old.function {
                report.add("function", None, "registered function name changed", true);
            }
            if self.providers < old.providers {
                report.add(
                    "providers_removed",
                    None,
                    "fewer providers, verify access rules",
                    true,
                );
            } else if self.providers > old.providers {
                report.add(
                    "providers_added",
                    None,
                    "more providers, verify access rules",
                    false,
                );
            }
            let current = |name: &str| self.inputs.iter().any(|f| f.name == name);
            for field in old.inputs.iter().filter(|f| !current(&f.name)) {
                report.add("input_removed", Some(&field.name), "input removed", false);
            }
            let before = old
                .inputs
                .iter()
                .filter(|f| current(&f.name))
                .map(|f| &f.name);
            let after = self
                .inputs
                .iter()
                .filter(|f| old.inputs.iter().any(|p| p.name == f.name))
                .map(|f| &f.name);
            if !before.eq(after) {
                report.add("order", None, "input order changed", false);
            }
        } else {
            report.add("binding_added", None, "registration added", true);
        }
        for input in &self.inputs {
            let previous = old.and_then(|b| b.inputs.iter().find(|f| f.name == input.name));
            if let Some(previous) = previous {
                input.compare(previous, report);
            } else if old.is_some() {
                report.add(
                    "input_added",
                    Some(&input.name),
                    if input.required {
                        "required input added"
                    } else {
                        "optional input added"
                    },
                    true,
                );
            }
            if input.unknown() || previous.is_some_and(Input::unknown) {
                report.add(
                    "unknown",
                    Some(&input.name),
                    "input type, choices or default unknown or redacted",
                    true,
                );
            }
        }

        self.outputs(old, report);
    }

    fn outputs(&self, old: Option<&Self>, report: &mut Report) {
        if self.output.is_none() || old.is_some_and(|previous| previous.output.is_none()) {
            report.add("unknown", None, "public output fields unknown", true);
            return;
        }
        let Some(old) = old else { return };
        if old.output_kind != self.output_kind {
            if old.output_kind.is_none() || self.output_kind.is_none() {
                report.add(
                    "unknown",
                    None,
                    "output type missing from one snapshot",
                    true,
                );
            } else {
                report.add("output_kind", None, "declared output type changed", true);
            }
        }
        let before: BTreeSet<_> = old.output.iter().flatten().collect();
        let after: BTreeSet<_> = self.output.iter().flatten().collect();
        for field in before.difference(&after) {
            report.add(
                "output_removed",
                Some(field),
                "public output field removed",
                false,
            );
        }
        for field in after.difference(&before) {
            report.add("output_added", Some(field), "new public output field", true);
        }
    }
}

pub(super) fn compare(
    before: &Value,
    after: &Value,
    strict: bool,
    json: bool,
) -> Result<u8, String> {
    let old = parse(before)?;
    let new = parse(after)?;
    let mut report = Report::default();
    let keys: BTreeSet<_> = old.keys().chain(new.keys()).collect();
    for key in keys {
        report.binding = Some(json!({"kind":key.0,"name":key.1}));
        if let Some(current) = new.get(key) {
            current.compare(old.get(key), &mut report);
        } else {
            report.add("binding_removed", None, "registration removed", false);
        }
    }
    if json {
        println!(
            "{}",
            json!({"version":1,"evidence":"runtime","scope":SCOPE,"review":report.review,"changes":report.changes})
        );
    } else {
        println!("{SCOPE}");
        if report.changes.is_empty() {
            println!("No changes detected in compared runtime registrations.");
        }
        for item in report.changes {
            let binding = &item["binding"];
            let kind = binding["kind"].as_str().unwrap().to_ascii_uppercase();
            let name = binding["name"].as_str().unwrap();
            let field = item["field"]
                .as_str()
                .map(|s| format!(" {s}"))
                .unwrap_or_default();
            println!(
                "{kind} {name}{field}: {}",
                item["message"].as_str().unwrap()
            );
        }
    }
    Ok(u8::from(strict && report.review))
}
