//! Compare two snapshots offline. Never load either project.
mod runtime;
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
};

const HELP: &str = "Usage: hug diff [--strict] [--json] BEFORE.json AFTER.json
Save both snapshots with hug inspect TARGET --json (source) or
hug inspect --runtime app.py --json (trusted application registrations).
--strict exits 1 for expanded public exposure or incomplete comparisons.";
const INVALID: &str = "Invalid function snapshot. Export it with hug inspect TARGET --json.";
const SCOPE: &str = "Source only. Runtime registrations, access rules, actual output fields and business behavior are unverified.";

pub fn run(args: impl Iterator<Item = String>) -> Result<u8, String> {
    let (mut strict, mut json) = (false, false);
    let mut files = Vec::new();
    for arg in args {
        match arg.as_str() {
            "-h" | "--help" => {
                println!("{HELP}");
                return Ok(0);
            }
            "--json" if !json => json = true,
            "--strict" if !strict => strict = true,
            s if !s.starts_with('-') => files.push(arg),
            _ => return Err(HELP.into()),
        }
    }
    let [before, after] = files.as_slice() else {
        return Err(HELP.into());
    };
    against(Path::new(before), &read(Path::new(after))?, strict, json)
}

fn read(path: &Path) -> Result<Value, String> {
    let bytes = fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    serde_json::from_slice(&bytes).map_err(|_| format!("{}: {INVALID}", path.display()))
}

type Fields<'a> = BTreeMap<&'a str, &'a Value>;

// The source picker deduplicates direct spellings. No claim about how many
// routes are active, their paths or the policy applied to any of them.
fn surfaces(snapshot: &Value) -> Result<BTreeSet<&str>, String> {
    let mut result = BTreeSet::new();
    if let Some(items) = snapshot.get("authored_surfaces") {
        for item in items.as_array().ok_or(INVALID)? {
            let name = item.as_str().ok_or(INVALID)?;
            if !hug_source::AUTHORED_SURFACES.contains(&name) || !result.insert(name) {
                return Err(INVALID.into());
            }
        }
    }
    Ok(result)
}

type OutputPaths<'a> = BTreeMap<String, &'a str>;

fn collect_output<'a>(
    fields: &'a Value,
    prefix: &str,
    depth: usize,
    paths: &mut OutputPaths<'a>,
    budget: &mut usize,
) -> Result<(), String> {
    if depth > 8 {
        return Err(INVALID.into());
    }
    for field in fields.as_array().ok_or(INVALID)? {
        let name = field["name"].as_str().ok_or(INVALID)?;
        let kind = field["type"].as_str().ok_or(INVALID)?;
        if !hug_render::public_identifier(name) || paths.len() >= 512 {
            return Err(INVALID.into());
        }
        // Bound the aggregate expanded path size as well as the node count.
        *budget = budget
            .checked_sub(prefix.len() + name.len())
            .ok_or(INVALID)?;
        let path = format!("{prefix}{name}");
        if paths.insert(path.clone(), kind).is_some() {
            return Err(INVALID.into());
        }
        match (kind, field.get("fields")) {
            ("record", Some(children)) => {
                collect_output(children, &format!("{path}."), depth + 1, paths, budget)?
            }
            ("str" | "bool" | "int" | "float" | "datetime", None) => (),
            _ => return Err(INVALID.into()),
        }
    }
    Ok(())
}

fn outputs(snapshot: &Value) -> Result<Option<OutputPaths<'_>>, String> {
    let Some(fields) = snapshot.get("output_fields") else {
        return Ok(None);
    };
    let ty = snapshot["return_type"].as_str().ok_or(INVALID)?;
    let record = ty
        .strip_prefix("hug.Page[")
        .or_else(|| ty.strip_prefix("list["))
        .and_then(|s| s.strip_suffix(']'))
        .unwrap_or(ty);
    if !hug_render::public_identifier(record)
        || matches!(record, "None" | "str" | "bool" | "int" | "float")
    {
        return Err(INVALID.into());
    }
    let mut result = OutputPaths::new();
    let mut budget = 4 * 1024 * 1024;
    collect_output(fields, "", 1, &mut result, &mut budget)?;
    Ok(Some(result))
}

fn valid_file(field: &Value) -> bool {
    use hug_source::FileMetadata;
    let Some(file) = field.get("file") else {
        return field["control"] != "file";
    };
    field["type"] == "bytes"
        && (field["control"] == "file" || field["control"].is_null())
        && file.as_object().is_some_and(|object| object.len() == 2)
        && file["max_bytes"]
            .as_u64()
            .is_some_and(|n| (1..=FileMetadata::MAX_BYTES).contains(&n))
        && file
            .get("accept")
            .is_some_and(|v| v.is_null() || v.as_str().is_some_and(FileMetadata::valid_mime))
}

fn valid_validation(field: &Value) -> bool {
    let Some(rule) = field.get("validation") else {
        return true; // Old snapshots have no text validation evidence.
    };
    text_input(field)
        && match field["control"].as_str() {
            Some("email" | "nullable_email") => rule == "email",
            Some("text" | "nullable_text" | "textarea" | "nullable_textarea") => {
                matches!(rule.as_str(), Some("plain" | "nonempty"))
            }
            _ => false,
        }
}

fn text_input(field: &Value) -> bool {
    matches!(field["type"].as_str(), Some("str" | "str | None"))
}

fn fields(snapshot: &Value) -> Result<Fields<'_>, String> {
    if snapshot["version"] != 1 {
        return Err(
            "Unsupported snapshot version. Export both snapshots with the same Hug version.".into(),
        );
    }
    if snapshot["evidence"] != "source" {
        return Err(
            "Expected source evidence. Export both snapshots with hug inspect TARGET --json."
                .into(),
        );
    }
    if !snapshot["target"]
        .as_str()
        .is_some_and(|s| s.contains(".py:"))
        || snapshot.get("doc").is_some_and(|doc| !doc.is_string())
        || !snapshot["public"].is_boolean()
        || !snapshot["is_async"].is_boolean()
        || !snapshot["warnings"].is_array()
        || !snapshot
            .get("return_type")
            .is_some_and(|v| v.is_string() || v.is_null())
    {
        return Err(INVALID.into());
    }
    let mut result = Fields::new();
    for field in snapshot["fields"].as_array().ok_or(INVALID)? {
        let name = field["name"].as_str().ok_or(INVALID)?;
        if name.is_empty()
            || name.starts_with('_')
            || name.chars().any(char::is_control)
            || result.insert(name, field).is_some()
            || !field["binding"].is_string()
            || !field["required"].is_boolean()
            || !valid_file(field)
            || !valid_validation(field)
            || !field["choices"]
                .as_array()
                .is_some_and(|items| items.iter().all(Value::is_string))
            || ["type", "control", "default"]
                .iter()
                .any(|k| !field.get(k).is_some_and(|v| v.is_null() || v.is_string()))
        {
            return Err(INVALID.into());
        }
    }
    Ok(result)
}

#[derive(Default)]
struct Report {
    changes: Vec<Value>,
    review: bool,
    binding: Option<Value>,
}

impl Report {
    // Snapshot values may be opaque or sensitive. Only report the public
    // parameter name and what changed, never raw defaults or expressions.
    fn add(&mut self, kind: &str, field: Option<&str>, message: &str, review: bool) {
        self.review |= review;
        let mut item = json!({"kind":kind,"field":field,"message":message,"review":review});
        if let Some(binding) = &self.binding {
            item["binding"] = binding.clone();
        }
        self.changes.push(item);
    }

    fn compare(&mut self, name: &str, old: &Value, new: &Value) {
        let field = Some(name);
        if old.get("item_fields") != new.get("item_fields") {
            self.add(
                "row_shape",
                field,
                "record list fields changed, review inputs and examples",
                true,
            );
        }
        if old.get("requirement") != new.get("requirement")
            || old.get("requires_positive") != new.get("requires_positive")
        {
            self.add(
                "precondition",
                field,
                "field relationship changed, review defaults and examples",
                true,
            );
        }
        if old.get("bounds") != new.get("bounds") {
            self.add(
                "bounds",
                field,
                "input bounds changed, review defaults and examples",
                true,
            );
        }
        match (old.get("file"), new.get("file")) {
            (Some(before), Some(after)) => {
                if before["max_bytes"] != after["max_bytes"] {
                    self.add("file_limit", field, "file size limit changed", true);
                }
                if before["accept"] != after["accept"] {
                    self.add("file_accept", field, "file chooser MIME hint changed", true);
                }
            }
            (None, Some(_)) => self.add("file_added", field, "file input declared", true),
            (Some(_), None) => self.add(
                "file_removed",
                field,
                "file input declaration removed",
                true,
            ),
            (None, None) => {}
        }
        let validation = match (old["validation"].as_str(), new["validation"].as_str()) {
            (Some(before), Some(after)) if before != after => {
                Some(format!("text validation changed from {before} to {after}"))
            }
            (Some(rule @ ("nonempty" | "email")), None) if !text_input(new) => {
                Some(format!("{rule} text validation no longer detected"))
            }
            (None, Some(rule @ ("nonempty" | "email"))) if !text_input(old) => {
                Some(format!("{rule} text validation detected"))
            }
            _ => None,
        };
        if let Some(message) = validation {
            self.add("validation", field, &message, true);
        }
        for key in ["binding", "required", "control"] {
            if old[key] != new[key] {
                let message = match key {
                    "binding" => "parameter binding changed",
                    "required" if new[key] == true => "now required",
                    "required" => "now optional",
                    _ => "inferred control changed",
                };
                self.add(key, field, message, false);
            }
        }
        let before = old["choices"].as_array().unwrap();
        let after = new["choices"].as_array().unwrap();
        if before.is_empty() || after.is_empty() {
            if old["type"] != new["type"] {
                self.add("type", field, "input type changed", !before.is_empty());
            }
        } else if before != after {
            let removed = before.iter().any(|v| !after.contains(v));
            let added = after.iter().any(|v| !before.contains(v));
            if removed {
                self.add("choices_removed", field, "previous choices removed", false);
            }
            if added {
                self.add("choices_added", field, "new choices accepted", true);
            }
            if !removed && !added {
                self.add("choices_order", field, "choice order changed", false);
            }
        }
        if !old["default"].is_null()
            && !new["default"].is_null()
            && old["default"] != new["default"]
        {
            self.add(
                "default",
                field,
                "default changed for callers omitting this input",
                false,
            );
        }
    }
}

fn unknown(field: &Value) -> bool {
    field["control"].is_null()
        || field["type"].is_null()
        || (text_input(field) && field.get("validation").is_none())
        || (field["required"] == false && field["default"].is_null())
}

fn addition(name: &str, field: &Value) -> String {
    let mut message = if field["required"] == true {
        "required input added".to_string()
    } else {
        format!("optional input added (--{})", name.replace('_', "-"))
    };
    match field["control"].as_str() {
        Some("select") => message.push_str(", selector"),
        Some("checkbox") => message.push_str(", checkbox"),
        Some("number") => message.push_str(", numeric field"),
        Some("text") => message.push_str(", text input"),
        _ => {}
    }
    if let Some(choices) = field["choices"].as_array().filter(|v| !v.is_empty()) {
        message.push_str(&format!(" with {} choices", choices.len()));
    }
    message
}

pub fn against(before: &Path, after: &Value, strict: bool, json: bool) -> Result<u8, String> {
    let before = read(before)?;
    if before["evidence"] == "runtime" || after["evidence"] == "runtime" {
        return runtime::compare(&before, after, strict, json);
    }
    let old = fields(&before)?;
    let new = fields(after)?;
    if before["target"] != after["target"] {
        return Err(
            "Different snapshot targets. Select the same file and function for both snapshots."
                .into(),
        );
    }
    let mut report = Report::default();
    let previous = surfaces(&before)?;
    let current = surfaces(after)?;
    for name in previous.difference(&current) {
        report.add(
            "surface_removed",
            None,
            &format!(
                "direct hug.{name} declaration no longer detected, verify runtime registrations"
            ),
            true,
        );
    }
    for name in current.difference(&previous) {
        report.add(
            "surface_added",
            None,
            &format!("direct hug.{name} declaration detected, verify runtime registrations"),
            true,
        );
    }
    if before["authored_security"] != after["authored_security"] {
        report.add(
            "authored_security",
            None,
            "declared authentication requirements changed, verify runtime registrations",
            true,
        );
    }
    if before["doc"] != after["doc"] {
        report.add("summary", None, "function summary changed", false);
    }
    if before["public"] != after["public"] {
        let exposed = after["public"] == true;
        report.add(
            "visibility",
            None,
            if exposed {
                "function became public"
            } else {
                "function no longer public"
            },
            exposed,
        );
    }
    match (outputs(&before)?, outputs(after)?) {
        (Some(previous), Some(current)) => {
            for name in previous.keys().filter(|n| !current.contains_key(*n)) {
                report.add(
                    "output_removed",
                    Some(name),
                    "public output field removed",
                    false,
                );
            }
            for (name, kind) in current {
                match previous.get(&name) {
                    None => report.add(
                        "output_added",
                        Some(&name),
                        "public output field added, check bindings and column selections",
                        true,
                    ),
                    Some(old) if *old != kind => report.add(
                        "output_type",
                        Some(&name),
                        "output field type changed",
                        true,
                    ),
                    _ => (),
                }
            }
        }
        (None, Some(_)) | (Some(_), None) => report.add(
            "unknown",
            None,
            "declared output fields available in only one snapshot",
            true,
        ),
        _ => (),
    }
    if before["return_type"] != after["return_type"] {
        report.add(
            "return_type",
            None,
            "return annotation changed, review output exposure",
            true,
        );
    }
    if before["is_async"] != after["is_async"] {
        report.add("async", None, "async declaration changed", false);
    }
    if [&before, after].iter().any(|s| {
        let unresolved = s.get("output_fields").is_none()
            && s["return_type"].as_str().is_some_and(|ty| {
                !matches!(ty, "bool" | "float" | "int" | "str" | "None")
                    && !ty.starts_with("Literal[")
            });
        unresolved || !s["warnings"].as_array().unwrap().is_empty()
    }) {
        report.add(
            "unknown",
            None,
            "unresolved return annotation or discovery warnings",
            true,
        );
    }

    for name in old.keys().filter(|name| !new.contains_key(**name)) {
        report.add("removed", Some(name), "input removed", false);
    }
    for (name, current) in &new {
        if let Some(previous) = old.get(name) {
            report.compare(name, previous, current);
        } else {
            report.add("added", Some(name), &addition(name, current), true);
        }
        if unknown(current) || old.get(name).is_some_and(|v| unknown(v)) {
            report.add(
                "unknown",
                Some(name),
                "type, validation, control or default unresolved or redacted",
                true,
            );
        }
    }
    let common = |snapshot: &Value| {
        snapshot["fields"]
            .as_array()
            .unwrap()
            .iter()
            .filter_map(|f| f["name"].as_str())
            .filter(|n| old.contains_key(n) && new.contains_key(n))
            .map(str::to_owned)
            .collect::<Vec<_>>()
    };
    if common(&before) != common(after) {
        report.add("order", None, "input order changed", false);
    }
    if json {
        println!(
            "{}",
            json!({"version":1,"evidence":"source","scope":SCOPE,"review":report.review,"changes":report.changes})
        );
    } else {
        println!("{SCOPE}");
        if report.changes.is_empty() {
            println!("No changes detected in compared source facts.")
        }
        for item in report.changes {
            let name = item["field"].as_str().unwrap_or("function");
            println!("{name}: {}", item["message"].as_str().unwrap());
        }
    }
    Ok(u8::from(strict && report.review))
}
