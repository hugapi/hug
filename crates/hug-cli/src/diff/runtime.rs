//! Compare named registrations, without assuming a provider is an access check.
use super::Report;
use hug_core::route;
use hug_source::literal_route;
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const INVALID: &str =
    "Invalid runtime snapshot. Export it with hug inspect --runtime app.py --json.";
const SCOPE: &str = "Runtime registrations only. Provider counts and actor bindings do not establish equivalent protection. Access rules, side effects and actual response bytes remain unverified.";

#[derive(Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Input {
    items: Option<Vec<Input>>,
    name: String,
    #[serde(rename = "type")]
    kind: String,
    required: bool,
    // Null means unknown. A missing key means this is not the versioned format.
    #[serde(deserialize_with = "Deserialize::deserialize")]
    default: Option<String>,
    #[serde(deserialize_with = "Deserialize::deserialize")]
    choices: Option<Vec<String>>,
    bounds: Option<BTreeMap<String, serde_json::Number>>,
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
    output_bounds: Option<BTreeMap<String, serde_json::Number>>,
    preconditions: Option<Vec<Vec<String>>>,
    postconditions: Option<Vec<Vec<String>>>,
    output_types: Option<BTreeMap<String, String>>,
    providers: u64,
    // Older snapshots omit these declarations. An explicit null is invalid.
    #[serde(default, deserialize_with = "declaration")]
    actor: Option<bool>,
    #[serde(default, deserialize_with = "declaration")]
    cli_output: Option<String>,
    #[serde(default, deserialize_with = "declaration")]
    stream_format: Option<String>,
    #[serde(default)]
    sse_metadata: bool,
    #[serde(default, deserialize_with = "declaration")]
    heartbeat: Option<f64>,
    timeout_ms: Option<i32>,
    #[serde(default, deserialize_with = "declaration")]
    max_body_size: Option<u32>,
    #[serde(default)]
    aliases: Vec<String>,
    #[serde(default)]
    locations: BTreeMap<String, (String, String)>,
    validation_status: Option<u16>,
    #[serde(default)]
    statuses: Vec<u16>,
    #[serde(default)]
    security_schemes: Vec<String>,
    #[serde(default)]
    security_scopes: BTreeMap<String, Vec<String>>,
}

fn declaration<'de, D: serde::Deserializer<'de>, T: Deserialize<'de>>(
    input: D,
) -> Result<Option<T>, D::Error> {
    T::deserialize(input).map(Some)
}

fn output_type(mut kind: &str) -> bool {
    while let Some(inner) = kind
        .strip_prefix("optional[")
        .or_else(|| kind.strip_prefix("list["))
    {
        let Some(item) = inner.strip_suffix(']') else {
            return false;
        };
        kind = item;
    }
    matches!(
        kind,
        "str"
            | "int"
            | "float"
            | "bool"
            | "date"
            | "time"
            | "datetime"
            | "NoneType"
            | "record"
            | "union"
    )
}

fn public_path(path: &str) -> bool {
    path.split('.').all(|part| {
        part.starts_with(char::is_alphabetic)
            && part.chars().all(|c| c == '_' || c.is_alphanumeric())
    })
}

// Reject control characters and invisible direction overrides before a
// snapshot label can become part of a diagnostic or terminal report.
fn safe_label(name: &str) -> bool {
    !name.is_empty()
        && name
            .chars()
            .all(|c| c.is_alphanumeric() || c.is_ascii_graphic())
}

fn command_name(name: &str) -> bool {
    name.split(' ').all(safe_label)
}

fn unique<T: Ord>(items: &[T]) -> bool {
    items.iter().collect::<BTreeSet<_>>().len() == items.len()
}

type Bindings = BTreeMap<(String, String), Binding>;

fn parse(snapshot: &Value) -> Result<(Bindings, u64), String> {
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
    let lifespans = match snapshot.get("lifespans") {
        None => 0,
        Some(value) => value.as_u64().ok_or(INVALID)?,
    };
    let mut bindings = Bindings::new();
    for item in snapshot["bindings"].as_array().ok_or(INVALID)? {
        let b: Binding = serde_json::from_value(item.clone()).map_err(|_| INVALID)?;
        if !b.valid() {
            return Err(INVALID.into());
        }
        if bindings
            .insert((b.kind.clone(), b.name.clone()), b)
            .is_some()
        {
            return Err(INVALID.into());
        }
    }
    // Distinct report labels can still claim the same HTTP method. The
    // Python registry never permits both a GET and a stream at one path.
    let mut occupied = BTreeSet::new();
    for (kind, name) in bindings.keys() {
        let methods: &[&str] = match kind.as_str() {
            "get" | "stream" => &["GET"],
            "post" | "stream_post" => &["POST"],
            "put" => &["PUT"],
            "patch" => &["PATCH"],
            "delete" => &["DELETE"],
            "head" => &["HEAD"],
            "options" => &["OPTIONS"],
            "page" | "ui" => &["GET", "POST"],
            _ => continue,
        };
        if methods
            .iter()
            .any(|method| !occupied.insert((*method, name)))
        {
            return Err(INVALID.into());
        }
    }
    // Apply the same specificity and surface rules as live registration.
    for (kind, path) in bindings
        .keys()
        .filter(|(kind, path)| kind != "cli" && path.contains('{'))
    {
        if bindings.keys().any(|(other_kind, other)| {
            other_kind != "cli" && path != other && route::conflicts(path, kind, other, other_kind)
        }) {
            return Err(INVALID.into());
        }
    }
    Ok((bindings, lifespans))
}

impl Input {
    fn path_scalar(&self) -> bool {
        if !self.required || self.default.is_some() {
            return false;
        }
        match self.kind.as_str() {
            "str" | "int" | "float" | "bool" | "date" | "time" | "datetime" => {
                self.choices.as_ref().is_some_and(Vec::is_empty)
            }
            "choices" => self.choices.as_ref().is_some_and(|values| {
                !values.is_empty() && values.iter().all(|value| route::valid_segment(value))
            }),
            _ => false,
        }
    }

    // optional[T] allows null. Omission is a separate decision in required.
    fn shape(&self) -> (&str, bool) {
        match self
            .kind
            .strip_prefix("optional[")
            .and_then(|s| s.strip_suffix(']'))
        {
            Some(inner) => (inner, true),
            None => (&self.kind, false),
        }
    }

    fn unknown(&self) -> bool {
        (!self.required && self.default.is_none())
            || self.choices.is_none()
            || matches!(self.shape().0, "unknown" | "unresolved")
    }

    fn compare(&self, old: &Self, report: &mut Report) {
        let name = Some(self.name.as_str());
        let (old_type, old_nullable) = old.shape();
        let (new_type, new_nullable) = self.shape();
        if old.items != self.items {
            report.add(
                "row_shape",
                name,
                "record list fields changed, review inputs and examples",
                true,
            );
        }
        if old.bounds != self.bounds {
            report.add(
                "bounds",
                name,
                "input bounds changed, review defaults and examples",
                true,
            );
        }
        if old_type != new_type {
            report.add("type", name, "accepted input type changed", true);
        }
        if old_nullable != new_nullable {
            report.add(
                "nullability",
                name,
                if new_nullable {
                    "now accepts null"
                } else {
                    "no longer accepts null"
                },
                true,
            );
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
    fn actor_binding(&self) -> Option<bool> {
        self.actor.or((self.providers == 0).then_some(false))
    }

    fn valid(&self) -> bool {
        let target = match self.kind.as_str() {
            "get" | "stream" | "stream_post" | "post" | "page" | "put" | "patch" | "delete"
            | "head" | "options" => route::parameters(&self.name).is_ok_and(|names| {
                names.into_iter().all(|name| {
                    self.inputs
                        .iter()
                        .any(|input| input.name == name && input.path_scalar())
                })
            }),
            "ui" => {
                literal_route(&self.name)
                    && (self.providers == 0 || (self.providers == 1 && self.actor != Some(false)))
            }
            "cli" | "desktop" | "web" | "tui" | "mcp" => command_name(&self.name),
            _ => false,
        };
        if !target
            || (!self.aliases.is_empty() && self.kind != "cli")
            || !unique(&self.aliases)
            || self
                .aliases
                .iter()
                .any(|a| a == &self.name || !command_name(a))
            || self
                .validation_status
                .is_some_and(|s| !matches!(s, 400 | 422))
            || self.locations.iter().any(|(key, (source, wire))| {
                !self.inputs.iter().any(|i| {
                    i.name == *key
                        || (matches!(source.as_str(), "body" | "embedded")
                            && i.name.split_once('.').is_some_and(|(root, _)| root == key))
                }) || !(matches!(source.as_str(), "header" | "cookie" | "query")
                    && safe_label(wire)
                    || matches!(source.as_str(), "body" | "embedded" | "form")
                        && wire.is_empty()
                        && matches!(self.kind.as_str(), "post" | "stream_post" | "put" | "patch"))
            })
            || self.statuses.iter().any(|code| !(200..=599).contains(code))
            || self.max_body_size.is_some_and(|bytes| {
                !matches!(self.kind.as_str(), "post" | "stream_post" | "put" | "patch")
                    || !(1..=64 * 1024 * 1024).contains(&bytes)
            })
            || self.security_schemes.iter().any(|label| !safe_label(label))
            || self.security_scopes.iter().any(|(scheme, scopes)| {
                !self.security_schemes.contains(scheme)
                    || !unique(scopes)
                    || scopes.iter().any(|scope| !safe_label(scope))
            })
            || self.stream_format.as_deref().is_some_and(|mode| {
                !matches!(self.kind.as_str(), "stream" | "stream_post")
                    || !matches!(mode, "ndjson" | "sse" | "binary")
            })
            || ((self.sse_metadata || self.heartbeat.is_some())
                && self.stream_format.as_deref() != Some("sse"))
            || self
                .heartbeat
                .is_some_and(|seconds| !(0.001..=86400.).contains(&seconds))
            || self.cli_output.as_deref().is_some_and(|mode| {
                self.kind != "cli" || !matches!(mode, "auto" | "json" | "custom")
            })
            || self.line == 0
            || !safe_label(&self.function)
            || (self.providers == 0 && self.actor == Some(true))
        {
            return false;
        }
        if self.timeout_ms.is_some_and(|ms| {
            ms <= 0
                || !matches!(
                    self.kind.as_str(),
                    "get" | "post" | "put" | "patch" | "delete" | "head" | "options"
                )
        }) {
            return false;
        }
        let mut names = BTreeSet::new();
        for field in &self.inputs {
            if let Some(items) = &field.items {
                let mut children = BTreeSet::new();
                if field.kind != "records"
                    || !(1..=hug_core::MAX_COLUMNS).contains(&items.len())
                    || items.iter().any(|child| {
                        child.items.is_some()
                            || child.name.contains('.')
                            || !public_path(&child.name)
                            || !children.insert(child.name.as_str())
                            || !public_path(child.shape().0)
                            || child.choices.as_ref().is_some_and(|v| !unique(v))
                    })
                {
                    return false;
                }
            }
            if !public_path(&field.name)
                || !names.insert(field.name.as_str())
                || !public_path(field.shape().0)
                || field.choices.as_ref().is_some_and(|v| !unique(v))
            {
                return false;
            }
        }
        if self.postconditions.as_ref().is_some_and(|rules| {
            rules.is_empty()
                || rules.iter().any(|names_used| {
                    !unique(names_used)
                        || names_used.first().map(String::as_str) != Some("result")
                        || names_used
                            .iter()
                            .skip(1)
                            .any(|field| field.contains('.') || !names.contains(field.as_str()))
                })
        }) {
            return false;
        }
        // An input cannot be both a scalar and the parent of another input.
        if names.iter().any(|path| {
            path.match_indices('.')
                .any(|(i, _)| names.contains(&path[..i]))
        }) {
            return false;
        }
        if self.stream_format.as_deref() == Some("binary") {
            if self.output_kind.as_deref() != Some("bytes") || self.output.as_deref() != Some(&[]) {
                return false;
            }
        } else if self
            .output_kind
            .as_deref()
            .is_some_and(|kind| !output_type(kind))
        {
            return false;
        }
        if let Some(types) = &self.output_types {
            let Some(paths) = &self.output else {
                return false;
            };
            if types.len() != paths.len()
                || !paths
                    .iter()
                    .all(|path| types.get(path).is_some_and(|kind| output_type(kind)))
            {
                return false;
            }
        }
        self.output
            .as_ref()
            .is_none_or(|v| unique(v) && v.iter().all(|path| public_path(path)))
    }

    fn compare(&self, old: Option<&Self>, report: &mut Report) {
        if let Some(old) = old {
            if self.postconditions.is_some() || old.postconditions.is_some() {
                report.add(
                    "postcondition",
                    None,
                    "review opaque Python output guarantees in source",
                    true,
                );
            }
            if self.preconditions.is_some() || old.preconditions.is_some() {
                report.add(
                    "precondition",
                    None,
                    "review opaque Python preconditions in source",
                    true,
                );
            }
            if self.output_bounds != old.output_bounds {
                report.add("output_bounds", None, "output guarantee changed", true);
            }
            if self.function != old.function {
                report.add("function", None, "registered function name changed", true);
            }
            // Snapshots before SSE only supported NDJSON.
            if self.stream_format.as_deref().unwrap_or("ndjson")
                != old.stream_format.as_deref().unwrap_or("ndjson")
            {
                report.add("stream_format", None, "stream format changed", true);
            }
            if self.sse_metadata != old.sse_metadata {
                report.add("sse_metadata", None, "public SSE metadata changed", true);
            }
            if self.heartbeat != old.heartbeat {
                report.add("heartbeat", None, "SSE heartbeat changed", true);
            }
            if self.validation_status.unwrap_or(400) != old.validation_status.unwrap_or(400) {
                report.add(
                    "validation_status",
                    None,
                    "HTTP validation response changed",
                    true,
                );
            }
            if self.locations != old.locations {
                report.add(
                    "locations",
                    None,
                    "HTTP input source or wire name changed",
                    true,
                );
            }
            if self.statuses != old.statuses {
                report.add(
                    "statuses",
                    None,
                    "declared HTTP response statuses changed",
                    true,
                );
            }
            if self.aliases != old.aliases {
                report.add("aliases", None, "command aliases changed", true);
            }
            if self.security_schemes != old.security_schemes {
                report.add(
                    "security_schemes",
                    None,
                    "documented authentication schemes changed",
                    true,
                );
            }
            if self.security_scopes != old.security_scopes {
                report.add(
                    "security_scopes",
                    None,
                    "documented OAuth2 scope requirements changed",
                    true,
                );
            }
            if self.timeout_ms != old.timeout_ms {
                let label = |ms: Option<i32>| {
                    ms.map_or_else(|| "no deadline".into(), |value| format!("{value} ms"))
                };
                let message = format!(
                    "request timeout changed from {} to {}",
                    label(old.timeout_ms),
                    label(self.timeout_ms)
                );
                report.add("timeout_ms", None, &message, true);
            }
            if self.max_body_size != old.max_body_size {
                let message = match (old.max_body_size, self.max_body_size) {
                    (Some(before), Some(after)) => {
                        format!("request body limit changed from {before} bytes to {after} bytes")
                    }
                    _ => "request body limit unknown in one snapshot. Re-export both revisions."
                        .into(),
                };
                report.add("max_body_size", None, &message, true);
            }
            self.compare_providers(old, report);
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

    fn compare_providers(&self, old: &Self, report: &mut Report) {
        if self.providers == 0 && old.providers == 0 {
            return;
        }
        let (kind, declaration) = match (old.actor_binding(), self.actor_binding()) {
            (Some(true), Some(false)) => ("actor_removed", "actor binding removed"),
            (Some(false), Some(true)) => ("actor_added", "actor binding added"),
            (Some(true), Some(true)) => ("providers_unknown", "actor binding retained"),
            (Some(false), Some(false)) => ("providers_unknown", "no actor binding declared"),
            _ => (
                "providers_unknown",
                "actor binding unknown. Re-export both snapshots",
            ),
        };
        let (kind, count) = if self.providers == old.providers {
            (kind, "provider count unchanged".to_owned())
        } else {
            let kind = if self.providers < old.providers {
                "providers_removed"
            } else {
                "providers_added"
            };
            (
                kind,
                format!(
                    "provider count changed from {} to {}",
                    old.providers, self.providers
                ),
            )
        };
        let message = format!("{count}, {declaration}. Review provider behavior and test access rules in the application.");
        report.add(kind, None, &message, true);
    }

    fn outputs(&self, old: Option<&Self>, report: &mut Report) {
        let before_unknown = old.is_some_and(|previous| previous.output.is_none());
        if before_unknown || self.output.is_none() {
            let missing = if !before_unknown {
                "the after snapshot"
            } else if self.output.is_some() {
                "the before snapshot"
            } else {
                "both snapshots"
            };
            let message =
                format!("public output fields unknown in {missing}. Check actual responses.");
            report.add("unknown", None, &message, true);
            return;
        }
        let Some(old) = old else { return };
        if old.output_kind.is_none() || self.output_kind.is_none() {
            report.add("unknown", None, "declared output type missing", true);
        } else if old.output_kind != self.output_kind {
            report.add("output_kind", None, "declared output type changed", true);
        }
        let before: BTreeSet<_> = old.output.iter().flatten().collect();
        let after: BTreeSet<_> = self.output.iter().flatten().collect();
        for field in before.intersection(&after) {
            match (&old.output_types, &self.output_types) {
                (Some(left), Some(right)) if left[*field] != right[*field] => {
                    let message = format!(
                        "public output type changed from {} to {}",
                        left[*field], right[*field]
                    );
                    report.add("output_type", Some(field), &message, true);
                }
                (Some(_), Some(_)) => {}
                _ => report.add("unknown", Some(field), "public field type missing", true),
            }
        }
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

fn compare_cli_output(old: Option<&Binding>, new: Option<&Binding>, report: &mut Report) {
    if let (Some(before), Some(after)) = (
        old.and_then(|b| b.cli_output.as_deref()),
        new.and_then(|b| b.cli_output.as_deref()),
    ) {
        if before != after {
            let message = format!("CLI output mode changed from {before} to {after}");
            report.add("cli_output", None, &message, true);
        }
    }
    let mut modes = [old, new]
        .into_iter()
        .flatten()
        .map(|b| b.cli_output.as_deref());
    if modes.clone().any(|mode| mode.is_none()) {
        report.add(
            "unknown",
            None,
            "CLI output mode missing. Re-export both snapshots.",
            true,
        );
    }
    if modes.any(|mode| mode == Some("custom")) {
        report.add(
            "unknown",
            None,
            "Custom CLI formatter behavior unknown. Check the command output.",
            true,
        );
    }
}

fn navigation(snapshot: &Value, bindings: &Bindings) -> Result<Vec<(String, String)>, String> {
    let Some(value) = snapshot.get("navigation") else {
        return Ok(Vec::new());
    };
    let site = hug_render::Site {
        navigation: serde_json::from_value(value.clone()).map_err(|_| INVALID)?,
        ..Default::default()
    };
    site.validate().map_err(|_| INVALID)?;
    if site
        .navigation
        .iter()
        .any(|(_, path)| !bindings.contains_key(&("page".into(), path.clone())))
    {
        return Err(INVALID.into());
    }
    Ok(site.navigation)
}

// Missing evidence in older snapshots is distinct from an empty mount list.
// Never open a path from either snapshot or print a directory in a finding.
type Mounts<'a> = BTreeMap<&'a str, Option<&'a str>>;

fn mounts<'a>(snapshot: &'a Value, bindings: &Bindings) -> Result<Option<Mounts<'a>>, String> {
    if let Some(selection) = snapshot.get("selection") {
        let name = selection.as_str().ok_or(INVALID)?;
        if snapshot.get("assets").is_some()
            || bindings.is_empty()
            || bindings.values().any(|b| b.function != name)
        {
            return Err(INVALID.into());
        }
        return Ok(None);
    }
    let Some(items) = snapshot.get("assets") else {
        return Ok(None);
    };
    let mut mounts = Mounts::new();
    for item in items.as_array().ok_or(INVALID)? {
        let [prefix, directory] = item.as_array().ok_or(INVALID)?.as_slice() else {
            return Err(INVALID.into());
        };
        let prefix = prefix.as_str().ok_or(INVALID)?;
        let directory = if directory.is_null() {
            None
        } else {
            let path = directory.as_str().ok_or(INVALID)?;
            if path.split('/').any(|part| {
                part.is_empty()
                    || part.starts_with('.')
                    || part.ends_with(['.', ' '])
                    || !part
                        .chars()
                        .all(|c| c.is_alphanumeric() || "-_. ".contains(c))
            }) {
                return Err(INVALID.into());
            }
            Some(path)
        };
        if !literal_route(prefix)
            || prefix[1..]
                .split('/')
                .any(|p| p.is_empty() || p.starts_with('.') || p.ends_with('.'))
            || mounts.insert(prefix, directory).is_some()
        {
            return Err(INVALID.into());
        }
    }
    // The live router reserves the prefix itself and every descendant.
    let overlaps = |path: &str| {
        path.match_indices('/')
            .any(|(i, _)| mounts.contains_key(&path[..i]))
    };
    if mounts.keys().any(|path| overlaps(path))
        || bindings.keys().any(|(kind, path)| {
            !matches!(kind.as_str(), "cli" | "desktop" | "web" | "tui" | "mcp")
                && if path.contains('{') {
                    mounts
                        .keys()
                        .any(|prefix| route::touches_mount(path, prefix))
                } else {
                    mounts.contains_key(path.as_str()) || overlaps(path)
                }
        })
    {
        return Err(INVALID.into());
    }
    Ok(Some(mounts))
}

fn compare_mounts(old: &Mounts<'_>, new: &Mounts<'_>, report: &mut Report) {
    let prefixes: BTreeSet<_> = old.keys().chain(new.keys()).collect();
    for prefix in prefixes {
        let (kind, message) = match (old.get(prefix), new.get(prefix)) {
            (None, Some(_)) => ("asset_added", "new public asset mount"),
            (Some(_), None) => ("asset_removed", "public asset mount removed"),
            (Some(None), _) | (_, Some(None)) => ("unknown", "asset directory unknown"),
            (a, b) if a != b => ("asset_directory", "public asset directory changed"),
            _ => continue,
        };
        report.binding = Some(json!({"kind":"assets", "name":prefix}));
        report.add(kind, None, message, true);
    }
    report.binding = None;
}

pub(super) fn compare(
    before: &Value,
    after: &Value,
    strict: bool,
    json: bool,
) -> Result<u8, String> {
    let (old, old_lifespans) = parse(before)?;
    let (new, new_lifespans) = parse(after)?;
    let mut report = Report::default();
    match (mounts(before, &old)?, mounts(after, &new)?) {
        (Some(left), Some(right)) => compare_mounts(&left, &right, &mut report),
        (None, None)
            if before.get("selection").is_some() && before["selection"] == after["selection"] => {}
        _ => report.add(
            "unknown",
            None,
            "asset registrations unknown or scopes differ. Re-export both whole applications.",
            true,
        ),
    }
    let previous = navigation(before, &old)?;
    let current = navigation(after, &new)?;
    if previous != current {
        let message = format!(
            "navigation changed ({} to {} links), review visible labels, order and destinations",
            previous.len(),
            current.len()
        );
        report.add("navigation", None, &message, true);
    }
    if old_lifespans != new_lifespans {
        let message = format!(
            "lifespan count changed from {old_lifespans} to {new_lifespans}, review startup and cleanup"
        );
        report.add("lifespans", None, &message, true);
    }
    let keys: BTreeSet<_> = old.keys().chain(new.keys()).collect();
    for key in keys {
        report.binding = Some(json!({"kind":key.0,"name":key.1}));
        if key.0 == "cli" {
            compare_cli_output(old.get(key), new.get(key), &mut report);
        }
        if let Some(current) = new.get(key) {
            current.compare(old.get(key), &mut report);
        } else if old[key].actor_binding().is_none() {
            report.add(
                "binding_removed",
                None,
                "registration removed with unknown actor binding. Re-export the earlier snapshot.",
                true,
            );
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
            let Some(binding) = item.get("binding") else {
                println!("Application: {}", item["message"].as_str().unwrap());
                continue;
            };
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
