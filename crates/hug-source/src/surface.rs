//! A public, inert projection of named source inspection. Never pass through
//! source objects: even apparently harmless metadata can contain private values.
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const INVALID: &str = "Select a public source function with presentation evidence.";

fn identifier(value: &Value) -> Result<&str, String> {
    value
        .as_str()
        .filter(|s| {
            s.starts_with(|c: char| c.is_ascii_alphabetic())
                && s.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
        })
        .ok_or_else(|| "Choose public ASCII function and field names for a portable form.".into())
}

fn caption(setting: &Value) -> Result<&str, String> {
    setting["value"]
        .as_str()
        .filter(|s| !s.trim().is_empty())
        .ok_or_else(|| INVALID.into())
}

// Printable Unicode includes combining marks and visually empty fillers.
// Preserve accents and variation selectors when a base character exists.
fn visible_choice(text: &str) -> bool {
    use icu_properties::props::{GeneralCategory, GeneralCategoryGroup as Group};
    use icu_properties::CodePointMapData;
    let categories = CodePointMapData::<GeneralCategory>::new();
    crate::printable(text)
        && !text.contains(char::REPLACEMENT_CHARACTER)
        && text.chars().any(|c| {
            !matches!(
                c,
                ' ' | '\u{115f}' | '\u{1160}' | '\u{2800}' | '\u{3164}' | '\u{ffa0}'
            ) && !Group::Mark.contains(categories.get(c))
        })
}

// Compile only public scalar bounds. Never forward arbitrary inspection
// metadata or accept endpoints that lose integer precision on the web.
fn project_bounds(name: &str, kind: &str, bounds: &Value) -> Result<Value, String> {
    let invalid = "Choose portable public scalar bounds for this field.";
    if crate::hide_default(name)
        || bounds["scalar"] != kind
        || bounds.as_object().is_none_or(|obj| obj.len() != 2)
    {
        return Err(invalid.into());
    }
    let limits: BTreeMap<String, serde_json::Number> =
        serde_json::from_value(bounds["limits"].clone()).map_err(|_| invalid)?;
    if limits
        .values()
        .any(|value| !value.is_f64() && value.as_i64().is_none_or(|n| n.unsigned_abs() >= 1 << 53))
    {
        return Err(invalid.into());
    }
    let rule = hug_core::Bounds::new(kind, limits)?;
    let mut normalized = serde_json::to_value(&rule).map_err(|_| invalid)?;
    normalized["requirement"] = rule.requirement().into();
    Ok(normalized)
}

/// Project the same JSON evidence for the standalone CLI and hug.surface.
pub fn project(facts: &Value) -> Result<Value, String> {
    if facts["version"] != 1 || facts["evidence"] != "source" || facts["public"] != true {
        return Err(INVALID.into());
    }
    if facts["requires_private_input"] == true {
        return Err(crate::PRIVATE_INPUT_GUIDANCE.into());
    }
    let function = identifier(&facts["name"])?;
    let presentation = &facts["presentation"];
    let button = caption(&presentation["button"])?;
    let title = if presentation["title"].is_null() {
        button
    } else {
        caption(&presentation["title"])?
    };
    let mut fields = BTreeMap::new();
    for field in facts["fields"].as_array().ok_or(INVALID)? {
        if fields.insert(identifier(&field["name"])?, field).is_some() {
            return Err("Choose distinct field names.".into());
        }
    }
    if fields.is_empty() {
        return Err("Choose a form with at least one public input.".into());
    }
    let mut controls = vec![];
    for name in presentation["order"]["value"].as_array().ok_or(INVALID)? {
        let name = identifier(name)?;
        let field = fields.remove(name).ok_or(INVALID)?;
        let style = &presentation["fields"][name];
        if !field["requirement"].is_null()
            || !field["requires_positive"].is_null()
            || field["reference"] == true
            || !field["duration_unit"].is_null()
            || field["validation"]
                .as_str()
                .is_some_and(|rule| rule != "plain")
        {
            return Err(
                "Use an explicit interface for dependencies, references, units or validation rules.".into(),
            );
        }
        let required = field["required"].as_bool().ok_or(INVALID)?;
        let rows = &style["rows"]["value"];
        let choices = match &field["choices"] {
            Value::Null => &[][..],
            Value::Array(a) => a.as_slice(),
            _ => return Err(INVALID.into()),
        };
        // Null is a value, independent of whether Python permits omission.
        // Require both pieces of source evidence before enabling that choice.
        let (ty, input, nullable) = match (field["type"].as_str(), field["control"].as_str()) {
            (Some(ty), Some(input)) => {
                match (ty.strip_suffix(" | None"), input.strip_prefix("nullable_")) {
                    (Some(base), Some(control)) => (Some(base), Some(control), true),
                    (None, None) => (Some(ty), Some(input), false),
                    _ => return Err(INVALID.into()),
                }
            }
            (ty, input) => (ty, input, false),
        };
        if !choices.is_empty() {
            let mut seen = BTreeSet::new();
            if crate::hide_default(name)
                || input != Some("select")
                || !field["type"].is_string()
                || ty == Some("bool")
                || choices.iter().any(|v| {
                    !v.as_str()
                        .is_some_and(|s| visible_choice(s) && seen.insert(s))
                })
            {
                return Err(
                    "Choose distinct nonblank public text options on a select field.".into(),
                );
            }
        }
        let (kind, control) = match (ty, input) {
            (Some(_), Some("select")) if !choices.is_empty() => ("choice", "select"),
            (Some("str"), Some("text")) if !rows.is_null() => ("str", "textarea"),
            (Some("str"), Some(control @ ("text" | "textarea"))) => ("str", control),
            (Some("date"), Some("date")) => ("date", "date"),
            (Some("time"), Some("time")) => ("time", "time"),
            (Some("datetime"), Some("datetime-local")) => ("datetime", "datetime-local"),
            (Some("int"), Some("number")) => ("int", "number"),
            (Some("float"), Some("number")) => ("float", "number"),
            (Some("bool"), Some("select" | "checkbox")) => ("bool", "select"),
            (None, None)
                if field["type"].is_null()
                    && field["control"].is_null()
                    && facts["selected_text"]
                        .as_array()
                        .is_some_and(|names| names.iter().any(|v| v == name)) =>
            {
                ("str", if rows.is_null() { "text" } else { "textarea" })
            }
            _ => {
                return Err(concat!(
                    "Portable forms require public text, choice, number, boolean or local date and time controls. ",
                    "Use an explicit interface for other inputs."
                )
                .into());
            }
        };
        let mut item = json!({"name":name, "type":kind, "control":control,
            "label":caption(&style["label"])?, "required":required});
        if nullable {
            item["nullable"] = true.into();
        }
        if !field["bounds"].is_null() {
            item["bounds"] = project_bounds(name, kind, &field["bounds"])?;
        }
        if kind == "choice" {
            item["choices"] = field["choices"].clone();
        }
        if !rows.is_null() {
            if control != "textarea" || !rows.as_u64().is_some_and(|n| (2..=40).contains(&n)) {
                return Err("Use two to forty rows on a text area.".into());
            }
            item["rows"] = rows.clone();
        }
        if let Some(hint) = style["hint"]["value"].as_str() {
            item["hint"] = hint.into();
        }
        if kind == "int" && !required && !crate::hide_default(name) {
            if let Some(default) = field["default"]
                .as_str()
                .and_then(|raw| raw.parse::<i64>().ok())
                .filter(|n| n.unsigned_abs() < 1 << 53)
            {
                item["numericHint"] = default.into();
            }
        }
        controls.push(item);
    }
    if !fields.is_empty() {
        return Err("Include each public field once in presentation order.".into());
    }
    let app = function.replace('_', "-").to_ascii_lowercase();
    if app.len() > 63 {
        return Err("Choose a name of up to 63 characters for a portable form.".into());
    }
    Ok(json!({
        "version":"hug.surface/1", "name":app, "title":title, "description":"", "tokens":{},
        "root":{"kind":"column","key":null,"children":[
            {"kind":"heading","level":1,"value":title,"children":[]},
            {"kind":"form","key":function,"fields":controls,"button":button,"action":null,"children":[]}
        ]}
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn facts() -> Value {
        json!({
            "name":"print_run","public":true,"version":1,"evidence":"source",
            "doc":"hidden","target":"/private/source.py",
            "fields":[{"name":"text","type":"str","control":"text","required":false,"default":"hidden"}],
            "presentation":{"button":{"value":"Review"},"order":{"value":["text"]},
                "fields":{"text":{"label":{"value":"Notes"},"rows":{"value":4}}}}
        })
    }

    #[test]
    fn projects_only_public_display_facts() {
        let doc = project(&facts()).unwrap();
        assert_eq!(doc["name"], "print-run");
        assert!(!doc.to_string().contains("hidden"));
        assert!(!doc.to_string().contains("source.py"));
        let form = &doc["root"]["children"][1];
        assert_eq!(form["action"], Value::Null);
        assert_eq!(form["fields"][0]["control"], "textarea");
        assert_eq!(form["fields"][0]["rows"], 4);
    }

    #[test]
    fn scalar_bounds_are_recompiled_and_checked_before_projection() {
        let mut input = facts();
        input["fields"][0]["bounds"] = json!({"scalar":"str","limits":{"min":2,"max":8}});
        let doc = project(&input).unwrap();
        assert_eq!(
            doc["root"]["children"][1]["fields"][0]["bounds"]["requirement"],
            "at least 2 and at most 8 characters long"
        );
        for bad in [
            json!({"scalar":"int","limits":{"lt":6}}),
            json!({"scalar":"str","limits":{"min":9,"max":8}}),
            json!({"scalar":"str","limits":{"max":9007199254740992_u64}}),
            json!({"scalar":"str","limits":{"max":2},"private":"hidden"}),
        ] {
            input["fields"][0]["bounds"] = bad;
            assert!(project(&input).is_err());
        }
    }

    #[test]
    fn nullable_is_independent_of_omission_and_requires_matching_evidence() {
        let mut input = facts();
        input["fields"][0]["type"] = json!("str | None");
        assert!(project(&input).is_err());
        input["fields"][0]["control"] = json!("nullable_text");
        for required in [false, true] {
            input["fields"][0]["required"] = json!(required);
            let doc = project(&input).unwrap();
            let field = &doc["root"]["children"][1]["fields"][0];
            assert_eq!(field["required"], required);
            assert_eq!(field["nullable"], true);
            assert_eq!(field["control"], "textarea");
            assert!(field.get("default").is_none());
        }
        input["fields"][0]["type"] = json!("str");
        assert!(project(&input).is_err());
    }

    #[test]
    fn local_temporal_fields_keep_their_wire_type_and_hide_defaults() {
        for (kind, control) in [
            ("date", "date"),
            ("time", "time"),
            ("datetime", "datetime-local"),
        ] {
            let mut input = facts();
            input["presentation"]["fields"]["text"]["rows"] = Value::Null;
            input["fields"][0]["type"] = json!(kind);
            input["fields"][0]["control"] = json!(control);
            let doc = project(&input).unwrap();
            let field = &doc["root"]["children"][1]["fields"][0];
            assert_eq!(field["type"], kind);
            assert_eq!(field["control"], control);
            assert!(field.get("default").is_none());
            input["fields"][0]["control"] = json!("text");
            assert!(project(&input).is_err());
        }
    }

    #[test]
    fn choice_needs_a_visible_base_character() {
        for value in [
            " ", "\u{0301}", "\u{115f}", "\u{1160}", "\u{2800}", "\u{3164}", "\u{ffa0}",
        ] {
            assert!(!visible_choice(value));
        }
        assert!(visible_choice("e\u{0301}"));
    }

    #[test]
    fn incomplete_order_secret_control_and_runtime_are_rejected() {
        let mut input = facts();
        input["presentation"]["order"]["value"] = json!([]);
        assert!(project(&input).is_err());
        let mut input = facts();
        input["fields"][0]["control"] = Value::Null;
        assert!(project(&input).is_err());
        let mut input = facts();
        input["evidence"] = json!("runtime");
        assert!(project(&input).is_err());
    }
}
