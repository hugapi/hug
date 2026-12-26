//! Display-only changes for one sibling Python function. Keep diagnostics
//! scoped to table paths: parser errors may include user-provided values.

use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File};
use std::io::{self, Read};
use std::path::Path;
use toml::{Table, Value as Setting};

const LIMIT: u64 = 64 * 1024;

#[cfg(unix)]
fn open(path: &Path) -> io::Result<File> {
    use rustix::fs::{open, Mode, OFlags};
    let flags = OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::NONBLOCK | OFlags::CLOEXEC;
    Ok(open(path, flags, Mode::empty())?.into())
}

#[cfg(not(unix))]
fn open(path: &Path) -> io::Result<File> {
    let mut options = File::options();
    options.read(true);
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        options.custom_flags(0x0020_0000); // FILE_FLAG_OPEN_REPARSE_POINT
    }
    options.open(path)
}

fn read(path: &Path, file: &str) -> Result<Option<Vec<u8>>, String> {
    let unreadable = |_| format!("{file}: cannot read presentation settings.");
    let irregular = || format!("{file}: use a regular file beside the Python file.");
    match fs::symlink_metadata(path) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(unreadable(error)),
        Ok(info) if !info.is_file() => return Err(irregular()),
        Ok(_) => {}
    }
    let handle = open(path).map_err(unreadable)?;
    if !handle.metadata().map_err(unreadable)?.is_file() {
        return Err(irregular());
    }
    let mut raw = Vec::new();
    handle
        .take(LIMIT + 1)
        .read_to_end(&mut raw)
        .map_err(unreadable)?;
    if raw.len() as u64 > LIMIT {
        return Err(format!("{file}: limit presentation settings to 64 KiB."));
    }
    Ok(Some(raw))
}

/// Snapshot the same bounded regular file used at launch for disposable UI tests.
pub fn presentation_source(source: &Path) -> Result<Option<Vec<u8>>, String> {
    let path = source.with_extension("hug.toml");
    read(&path, &display_name(&path))
}

fn display_name(path: &Path) -> String {
    path.file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .escape_debug()
        .to_string()
}

fn parse_bytes(raw: &[u8], file: &str) -> Result<Table, String> {
    if raw.len() as u64 > LIMIT {
        return Err(format!("{file}: limit presentation settings to 64 KiB."));
    }
    let malformed = || format!("{file}: check UTF-8, TOML syntax and duplicate keys.");
    let text = std::str::from_utf8(raw).map_err(|_| malformed())?;
    toml::from_str(text).map_err(|_| malformed())
}

fn python_continue(c: char) -> bool {
    unicode_ident::is_xid_continue(c) && !matches!(c, '\u{200c}' | '\u{200d}')
}

/// A public Python identifier, excluding join controls.
pub fn public_identifier(name: &str) -> bool {
    let mut chars = name.chars();
    chars.next().is_some_and(unicode_ident::is_xid_start) && chars.all(python_continue)
}

fn table<'a>(value: &'a Setting, location: &str, allowed: &[&str]) -> Result<&'a Table, String> {
    let data = value
        .as_table()
        .ok_or_else(|| format!("{location}: expected a table."))?;
    if let Some(key) = data
        .keys()
        .find(|k| !allowed.is_empty() && !allowed.contains(&k.as_str()))
    {
        return Err(format!(
            "{location}: unsupported setting '{}'.",
            key.escape_debug()
        ));
    }
    Ok(data)
}

fn display(value: &Setting, location: &str) -> Result<(), String> {
    if value.as_str().is_some_and(printable) {
        return Ok(());
    }
    Err(format!(
        "{location}: use nonempty, single-line display text."
    ))
}

fn check_order(order: &Setting, location: &str, fields: &BTreeSet<&str>) -> Result<(), String> {
    let names = order
        .as_array()
        .and_then(|items| {
            items
                .iter()
                .map(Setting::as_str)
                .collect::<Option<Vec<_>>>()
        })
        .ok_or_else(|| format!("{location}: expected a list of field names."))?;
    let mut seen = BTreeSet::new();
    let mut next_index = BTreeMap::new();
    for (index, name) in names.iter().copied().enumerate() {
        if !fields.contains(name) {
            return Err(format!(
                "{location}: rename or remove unknown field '{}'.",
                name.escape_debug()
            ));
        }
        if !seen.insert(name) {
            break;
        }
        // Each record becomes one fieldset. Its descendants must be adjacent
        // at every nesting level, even when the leaves themselves move.
        for (dot, _) in name.match_indices('.') {
            let group = &name[..dot];
            if next_index
                .insert(group, index + 1)
                .is_some_and(|next| next != index)
            {
                return Err(format!(
                    "{location}: keep fields of record '{group}' together."
                ));
            }
        }
    }
    if names.len() != fields.len() || seen.len() != fields.len() {
        return Err(format!("{location}: list each public field exactly once."));
    }
    Ok(())
}

/// Return only the explicit settings of the selected target. The original
/// input order and the Python source are never changed.
pub fn load_presentation(source: &Path, name: &str, fields: &[String]) -> Result<Value, String> {
    let path = source.with_extension("hug.toml");
    let file = display_name(&path);
    let Some(raw) = read(&path, &file)? else {
        return Ok(serde_json::json!({}));
    };
    selected(parse_bytes(&raw, &file)?, &file, name, fields)
}

#[cfg(feature = "preview")]
pub(super) fn candidate(raw: &str, name: &str, fields: &[String]) -> Result<Value, String> {
    let file = "Draft";
    selected(parse_bytes(raw.as_bytes(), file)?, file, name, fields)
}

fn selected(data: Table, file: &str, name: &str, fields: &[String]) -> Result<Value, String> {
    if data
        .iter()
        .any(|(target, value)| !public_identifier(target) || !value.is_table())
    {
        return Err(format!("{file}: use one table per public function."));
    }
    let Some(entry) = data.get(name) else {
        return Ok(serde_json::json!({}));
    };
    let location = format!("{file} [{name}]");
    let settings = table(
        entry,
        &location,
        &[
            "title",
            "button",
            "order",
            "fields",
            "wrap_result",
            "result_label",
            "result_hint",
        ],
    )?;
    if settings.get("wrap_result").is_some_and(|v| !v.is_bool()) {
        return Err(format!("{location} wrap_result: use true or false."));
    }
    for key in ["title", "button", "result_label", "result_hint"] {
        if let Some(text) = settings.get(key) {
            display(text, &format!("{location} {key}"))?;
        }
    }
    let visible: BTreeSet<_> = fields
        .iter()
        .map(String::as_str)
        .filter(|s| s.split('.').all(public_identifier))
        .collect();
    if let Some(overrides) = settings.get("fields") {
        for (key, options) in table(overrides, &format!("{location} fields"), &[])? {
            let section = format!("{file} [{name}.fields.{}]", key.escape_debug());
            if !visible.contains(key.as_str()) {
                return Err(format!(
                    "{section}: unknown public field. Rename or remove this table."
                ));
            }
            for (prop, value) in table(options, &section, &["label", "hint", "rows"])? {
                if prop == "rows" {
                    if !matches!(value.as_integer(), Some(2..=40)) {
                        return Err(format!("{section} rows: use an integer from 2 to 40."));
                    }
                } else {
                    display(value, &format!("{section} {prop}"))?;
                }
            }
        }
    }
    if let Some(order) = settings.get("order") {
        check_order(order, &format!("{location} order"), &visible)?;
    }
    serde_json::to_value(settings)
        .map_err(|_| format!("{location}: invalid presentation settings."))
}

pub(crate) fn printable(text: &str) -> bool {
    // Debug escaping catches controls, separators, format and unassigned
    // characters, but also escapes printable combining marks in names.
    !text.trim().is_empty()
        && text.chars().all(|c| {
            matches!(c, '\\' | '"' | '\'') || c.escape_debug().count() == 1 || python_continue(c)
        })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn parse(raw: &str, fields: &[&str]) -> Result<Value, String> {
        let dir = tempfile::tempdir().unwrap();
        fs::write(dir.path().join("quote.hug.toml"), raw).unwrap();
        let fields: Vec<String> = fields.iter().map(|s| (*s).into()).collect();
        load_presentation(&dir.path().join("quote.py"), "quote", &fields)
    }

    #[test]
    fn unicode_names_and_dotted_leaf_overrides_preserve_only_explicit_settings() {
        let value = parse(
            r#"["配送"]
button = "注文"
[quote]
order = ["colis.poids", "colis.長さ", "pays"]
[quote.fields."colis.長さ"]
label = "長さ (cm)"
"#,
            &["pays", "colis.長さ", "colis.poids", "colis._id", "_actor"],
        )
        .unwrap();
        assert_eq!(
            value,
            json!({
                "order": ["colis.poids", "colis.長さ", "pays"],
                "fields": {"colis.長さ": {"label": "長さ (cm)"}}
            })
        );
        assert_eq!(parse("[other]", &[]).unwrap(), json!({}));
    }

    #[test]
    fn rows_and_wrapping_preserve_explicit_types_and_reject_unsafe_dimensions() {
        for rows in [2, 40] {
            let raw = format!("[quote]\nwrap_result=false\n[quote.fields.text]\nrows={rows}");
            assert_eq!(
                parse(&raw, &["text"]).unwrap(),
                json!({"wrap_result":false,"fields":{"text":{"rows":rows}}})
            );
        }
        for invalid in ["-1", "0", "1", "41", "8.0", "false", "'8'", "'secret'"] {
            let raw = format!("[quote.fields.text]\nrows={invalid}");
            let error = parse(&raw, &["text"]).unwrap_err();
            assert!(error.contains("[quote.fields.text] rows"));
            assert!(!error.contains("secret"));
        }
        for invalid in ["0", "1", "'false'", "[]"] {
            let raw = format!("[quote]\nwrap_result={invalid}");
            assert!(parse(&raw, &[])
                .unwrap_err()
                .contains("[quote] wrap_result"));
        }
    }

    #[test]
    fn reject_split_nested_records_and_incomplete_permutations() {
        let fields = ["a.b.c", "a.b.d", "a.e", "f"];
        for order in [
            "['a.b.c','a.e','a.b.d','f']",
            "['a.b.c','a.b.d','f','a.e']",
            "['f','a.e','a.b.d','a.b.d']",
            "['a.b.c','a.b.d','a.e']",
            "['a.b.c','a.b.d','a.e','_private']",
        ] {
            let problem = parse(&format!("[quote]\norder = {order}"), &fields).unwrap_err();
            assert!(
                problem.contains("quote.hug.toml [quote] order"),
                "{problem}"
            );
        }
        assert!(parse("[quote]\norder = ['f','a.e','a.b.d','a.b.c']", &fields).is_ok());
    }

    #[test]
    fn reject_hidden_segments_and_unsafe_display_values() {
        for path in ["_private", "a._private", "unknown"] {
            let err = parse(
                &format!(
                    r#"[quote.fields."{path}"]
label = "secret""#
                ),
                &["_private", "a._private"],
            )
            .unwrap_err();
            assert!(err.contains(&format!("[quote.fields.{path}]")));
            assert!(!err.contains("secret"));
        }
        for mark in [
            "\\u000a", "\\u001b", "\\u200b", "\\u200d", "\\u202e", "\\u2066", "\\u2028", "\\u00a0",
            "\\ue000",
        ] {
            let err = parse(&format!("[quote]\nbutton = \"secret{mark}\""), &[]).unwrap_err();
            assert!(err.contains("[quote] button"), "{mark}");
            assert!(!err.contains("secret"));
        }
        assert!(printable("Coût de l'envoi • e\u{301} \"長さ\" \\"));
    }

    #[test]
    fn reject_nonfiles_invalid_utf8_duplicates_and_oversize_without_leaking_values() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("quote.hug.toml");
        let load = || load_presentation(&dir.path().join("quote.py"), "quote", &[]);
        assert_eq!(load().unwrap(), json!({}));
        fs::write(&path, [0xff]).unwrap();
        assert!(load().unwrap_err().contains("UTF-8"));
        fs::write(&path, "[quote]\nbutton='secret'\nbutton='secret'").unwrap();
        assert!(!load().unwrap_err().contains("secret"));
        fs::write(&path, vec![b' '; LIMIT as usize + 1]).unwrap();
        assert!(load().unwrap_err().contains("64 KiB"));
        fs::remove_file(&path).unwrap();
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink("missing", &path).unwrap();
            assert!(load().unwrap_err().contains("regular file"));
            fs::remove_file(&path).unwrap();
        }
        fs::create_dir(&path).unwrap();
        assert!(load().unwrap_err().contains("regular file"));
    }
}
