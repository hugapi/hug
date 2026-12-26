use super::{check_scope, package_path, parse, scoped_with_settings, Settings, Symbol};
use toml::Spanned;

pub fn plan(
    symbols: &[Symbol],
    text: &str,
    layout: Option<&str>,
    order: &[String],
) -> Result<String, String> {
    plan_scope(symbols, text, "project", layout, order)
}

fn header(scope: &str) -> String {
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
    check_scope(scope)?;
    let document = parse(text)?;
    let defaults = Settings::default();
    let old = document
        .section(scope)
        .map(Spanned::get_ref)
        .unwrap_or(&defaults);
    let layout = if scope == "project" && old.layout.is_some() {
        Some(layout.unwrap_or("auto"))
    } else {
        layout
    };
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
            let end = span.end + usize::from(text[span.end..].starts_with(newline)) * newline.len();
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
    scoped_with_settings(symbols, &candidate, scope)?;
    Ok(candidate)
}
