//! Project preferences change presentation only. A saved identity cannot make
//! an excluded function eligible or hide a newly discovered public tool.
use super::{project, Model, Symbol};
use serde::Deserialize;
use std::collections::BTreeMap;
use toml::Spanned;

#[derive(Deserialize)]
struct Document {
    project: Option<Spanned<Settings>>,
}

#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields)]
struct Settings {
    layout: Option<Spanned<String>>,
    order: Option<Spanned<Vec<String>>>,
}

fn parse(text: &str) -> Result<Document, String> {
    if text.len() > 65_536 {
        return Err("Keep hug.layout.toml at most 64 KiB.".into());
    }
    toml::from_str(text).map_err(|_| {
        "Check hug.layout.toml. Use [project] with a layout string and an order array of strings.".into()
    })
}

impl Settings {
    fn layout(&self) -> &str {
        self.layout
            .as_ref()
            .map(Spanned::get_ref)
            .map_or("auto", String::as_str)
    }

    fn order(&self) -> &[String] {
        self.order
            .as_ref()
            .map(Spanned::get_ref)
            .map_or(&[], Vec::as_slice)
    }
}

fn invalid(position: usize) -> String {
    format!(
        "Check [project].order item {}. Use each eligible file.py:name once or reset the order.",
        position + 1
    )
}

fn public_id(id: &str) -> bool {
    let Some((path, name)) = id.split_once(':') else {
        return false;
    };
    path.ends_with(".py")
        && !path.contains('\\')
        && crate::printable(id)
        && !path
            .split('/')
            .any(|segment| matches!(segment, "" | "." | ".."))
        && name.starts_with(char::is_alphabetic)
        && name.chars().all(|c| c == '_' || c.is_alphanumeric())
}

/// Read explicit public identifiers only. Validate against the same revision
/// using project_with_settings before displaying or using the saved choices.
pub fn preferences(text: &str) -> Result<(Option<String>, Vec<String>), String> {
    let Some(settings) = parse(text)?.project.map(Spanned::into_inner) else {
        return Ok((None, vec![]));
    };
    let layout = match settings.layout() {
        "auto" => None,
        layout @ ("grid" | "stack" | "sidebar") => Some(layout.to_owned()),
        _ => return Err("Choose auto, grid, stack or sidebar for [project].layout.".into()),
    };
    let order = settings.order.map(Spanned::into_inner).unwrap_or_default();
    let mut seen = std::collections::BTreeSet::new();
    for (position, id) in order.iter().enumerate() {
        if !public_id(id) || !seen.insert(id) {
            return Err(invalid(position));
        }
    }
    Ok((layout, order))
}

/// Pin the requested eligible prefix and keep discovery order for everything else.
pub fn project_with_settings(symbols: &[Symbol], text: &str) -> Result<Model, String> {
    let (layout, order) = preferences(text)?;
    let mut model = project(symbols);
    if let Some(layout) = layout {
        model.layout = layout;
    }
    if order.is_empty() {
        return Ok(model);
    }
    let mut eligible = BTreeMap::new();
    for (index, entry) in model.entries.iter().enumerate().filter(|(_, e)| e.eligible) {
        let Some(path) = entry.path.to_str() else {
            continue;
        };
        let identity = format!(
            "{}:{}",
            path.replace(std::path::MAIN_SEPARATOR, "/"),
            entry.name
        );
        if eligible.insert(identity, index).is_some() {
            return Err("The project has duplicate function identities.".into());
        }
    }
    let mut rank = vec![usize::MAX; model.entries.len()];
    for (position, id) in order.iter().enumerate() {
        let index = eligible.remove(id).ok_or_else(|| invalid(position))?;
        rank[index] = position;
    }
    let mut ranked: Vec<_> = rank.into_iter().zip(model.entries).collect();
    ranked.sort_by_key(|(position, _)| *position);
    model.entries = ranked.into_iter().map(|(_, entry)| entry).collect();
    Ok(model)
}

/// Return candidate TOML only. Reset existing preferences in place to retain
/// comments and preserve unrelated tables. Verify the resulting projection.
pub fn plan(
    symbols: &[Symbol],
    text: &str,
    layout: Option<&str>,
    order: &[String],
) -> Result<String, String> {
    let document = parse(text)?;
    let defaults = Settings::default();
    let old = document
        .project
        .as_ref()
        .map(Spanned::get_ref)
        .unwrap_or(&defaults);
    let layout = layout.unwrap_or("auto");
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
        set(
            "layout",
            old.layout.as_ref().map(Spanned::span),
            serde_json::to_string(layout).unwrap(),
        );
    }
    if old.order() != order {
        let span = old.order.as_ref().map(Spanned::span);
        if span.clone().is_some_and(|range| text[range].contains('#')) {
            return Err(
                "Edit [project].order manually to preserve comments inside the list.".into(),
            );
        }
        set("order", span, serde_json::to_string(order).unwrap());
    }
    let mut candidate = text.to_owned();
    edits.sort_by_key(|(range, _)| std::cmp::Reverse(range.start));
    for (range, value) in edits {
        candidate.replace_range(range, &value);
    }
    if !missing.is_empty() {
        if let Some(section) = document.project {
            let header = section.span();
            if !text[header.clone()].starts_with('[') {
                return Err("Use a [project] table before adding layout preferences.".into());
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
            candidate.push_str(&format!("[project]{newline}{missing}"));
        }
    }
    project_with_settings(symbols, &candidate)?;
    Ok(candidate)
}
