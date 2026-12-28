use super::{
    check_scope, package_path, parse, scoped_with_settings, Organization, Settings, Symbol,
};
use toml::Spanned;

pub fn plan(
    symbols: &[Symbol],
    text: &str,
    layout: Option<&str>,
    order: &[String],
) -> Result<String, String> {
    plan_scope(symbols, text, "project", layout, order)
}

pub(super) fn header(scope: &str) -> String {
    if scope == "project" {
        return "[project]".into();
    }
    let group = if scope.ends_with(".py") {
        "modules"
    } else {
        "packages"
    };
    format!(
        "[{group}.{}]",
        serde_json::to_string(package_path(scope)).unwrap()
    )
}

/// Return candidate TOML only. Reset existing preferences in place to retain
/// comments and preserve unrelated tables. Verify the resulting projection.
pub fn plan_scope(
    symbols: &[Symbol],
    text: &str,
    scope: &str,
    layout: Option<&str>,
    order: &[String],
) -> Result<String, String> {
    update(symbols, text, scope, Some((layout, order)), None, false)
}

/// Plan a module organization edit without altering order or inherited layout.
/// Empty selections restore the automatic presentation.
pub fn plan_organization(
    symbols: &[Symbol],
    text: &str,
    scope: &str,
    org: &Organization,
) -> Result<String, String> {
    update(symbols, text, scope, None, Some(org), false)
}

/// Plan one complete module edit, checking the final identities together so
/// a rename can be repaired in order, hidden and groups in the same diff.
/// Use `None` to inherit layout, `Some("auto")` to override an inherited layout.
/// Returns candidate TOML only. No files are read or written.
pub fn plan_module(
    symbols: &[Symbol],
    text: &str,
    scope: &str,
    layout: Option<&str>,
    order: &[String],
    org: &Organization,
) -> Result<String, String> {
    update(
        symbols,
        text,
        scope,
        Some((layout, order)),
        Some(org),
        false,
    )
}

/// Apply a module edit with only this file loaded. Parent order entries
/// referring to siblings are preserved without reading those siblings.
pub fn plan_file(
    symbols: &[Symbol],
    text: &str,
    scope: &str,
    layout: Option<&str>,
    order: &[String],
    org: &Organization,
) -> Result<String, String> {
    update(symbols, text, scope, Some((layout, order)), Some(org), true)
}

fn update(
    symbols: &[Symbol],
    text: &str,
    scope: &str,
    arrangement: Option<(Option<&str>, &[String])>,
    organization: Option<&Organization>,
    module_only: bool,
) -> Result<String, String> {
    check_scope(scope)?;
    if let Some(org) = organization {
        if !scope.ends_with(".py") {
            return Err("Select a Python module.".into());
        }
        org.check(scope)?;
    }
    let document = parse(text)?;
    let defaults = Settings::default();
    let old = document
        .section(scope)
        .map(Spanned::get_ref)
        .unwrap_or(&defaults);
    let newline = if text.contains("\r\n") { "\r\n" } else { "\n" };
    let mut edits = Vec::new();
    let mut missing = String::new();
    let mut set = |key: &str, span: Option<std::ops::Range<usize>>, value: String| {
        if let Some(range) = span {
            edits.push((range, value));
        } else {
            missing.push_str(&format!("{key} = {value}{newline}"));
        }
    };
    if let Some((layout, order)) = arrangement {
        let layout = if scope == "project" && old.layout.is_some() {
            Some(layout.unwrap_or("auto"))
        } else {
            layout
        };
        if old.layout() != layout {
            if let Some(layout) = layout {
                set(
                    "layout",
                    old.layout.as_ref().map(Spanned::span),
                    serde_json::to_string(layout).unwrap(),
                );
            } else if let Some(field) = &old.layout {
                let span = field.span();
                let start = text[..span.start].rfind('\n').map_or(0, |i| i + 1);
                if text[start..span.start]
                    .trim_end()
                    .strip_suffix('=')
                    .map(str::trim)
                    != Some("layout")
                {
                    return Err("Reset layout manually to preserve this declaration.".into());
                }
                let end =
                    span.end + usize::from(text[span.end..].starts_with(newline)) * newline.len();
                set("layout", Some(start..end), String::new());
            }
        }
        if old.order() != order {
            let span = old.order.as_ref().map(Spanned::span);
            if span.clone().is_some_and(|range| text[range].contains('#')) {
                return Err("Edit order manually to preserve comments inside the list.".into());
            }
            set("order", span, serde_json::to_string(order).unwrap());
        }
    }
    if let Some(org) = organization {
        let saved = old.organization();
        if org.hidden != saved.hidden {
            let span = old.hidden.as_ref().map(Spanned::span);
            if span.clone().is_some_and(|range| {
                text[range.clone()].contains('\n') && text[range].contains('#')
            }) {
                return Err("Edit hidden manually to preserve comments inside the list.".into());
            }
            set("hidden", span, serde_json::to_string(&org.hidden).unwrap());
        }
        if org.groups != saved.groups {
            let span = old.groups.as_ref().map(Spanned::span);
            if span.clone().is_some_and(|range| {
                let raw = &text[range];
                !raw.starts_with('{') || !raw.ends_with('}') || raw.contains('\n')
            }) {
                return Err("Use a single inline groups table to preserve manual edits.".into());
            }
            let values = org
                .groups
                .iter()
                .map(|(id, label)| {
                    format!(
                        "{} = {}",
                        serde_json::to_string(id).unwrap(),
                        serde_json::to_string(label).unwrap()
                    )
                })
                .collect::<Vec<_>>();
            let value = if values.is_empty() {
                "{}".into()
            } else {
                format!("{{ {} }}", values.join(", "))
            };
            set("groups", span, value);
        }
    }
    let mut candidate = text.to_owned();
    edits.sort_by_key(|(range, _)| std::cmp::Reverse(range.start));
    for (range, value) in edits {
        candidate.replace_range(range, &value);
    }
    if !missing.is_empty() {
        if let Some(section) = document.section(scope) {
            let header = section.span();
            if !text[header.clone()].starts_with('[') {
                return Err("Use a separate table before adding layout preferences.".into());
            }
            if let Some(end) = text[header.end..].find('\n') {
                candidate.insert_str(header.end + end + 1, &missing);
            } else {
                candidate.push_str(newline);
                candidate.push_str(&missing);
            }
        } else {
            if !candidate.is_empty() && !candidate.ends_with('\n') {
                candidate.push_str(newline);
            }
            candidate.push_str(&format!("{}{newline}{missing}", header(scope)));
        }
    }
    if module_only {
        super::module_with_settings(symbols, &candidate, scope)?;
    } else {
        scoped_with_settings(symbols, &candidate, scope)?;
    }
    Ok(candidate)
}
