use super::{Block, Design, FormOptions, Prefill, Symbol, Views};
use serde::Deserialize;
use std::collections::BTreeMap;
use toml::Spanned;

#[derive(Deserialize)]
struct Document {
    #[serde(default)]
    visual: BTreeMap<String, Spanned<Section>>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Section {
    version: Spanned<u8>,
    members: Option<Spanned<Vec<String>>>,
    blocks: Option<Spanned<Vec<Block>>>,
    prefills: Option<Spanned<BTreeMap<String, Prefill>>>,
    forms: Option<Spanned<BTreeMap<String, FormOptions>>>,
    results: Option<Spanned<BTreeMap<String, Views>>>,
    result_sources: Option<Spanned<BTreeMap<String, String>>>,
}

fn parse(text: &str, scope: &str) -> Result<Option<Spanned<Section>>, String> {
    if text.len() > 65536 {
        return Err("Keep hug.layout.toml at most 64 KiB.".into());
    }
    let mut doc: Document = toml::from_str(text).map_err(|e| {
        format!(
            "Check the visual layout in hug.layout.toml near byte {}.",
            e.span().map_or(0, |s| s.start)
        )
    })?;
    let section = doc.visual.remove(scope);
    if section
        .as_ref()
        .is_some_and(|s| *s.get_ref().version.get_ref() != 1)
    {
        return Err("Unsupported visual layout version. Use version 1 or update hug.".into());
    }
    Ok(section)
}

pub(super) fn read(text: &str, scope: &str) -> Result<Design, String> {
    let Some(section) = parse(text, scope)? else {
        return Ok(Design::default());
    };
    let section = section.into_inner();
    Ok(Design {
        members: section.members.map(Spanned::into_inner),
        blocks: section.blocks.map(Spanned::into_inner).unwrap_or_default(),
        prefills: section
            .prefills
            .map(Spanned::into_inner)
            .unwrap_or_default(),
        forms: section.forms.map(Spanned::into_inner).unwrap_or_default(),
        results: section.results.map(Spanned::into_inner).unwrap_or_default(),
        result_sources: section
            .result_sources
            .map(Spanned::into_inner)
            .unwrap_or_default(),
    })
}

fn quote(text: &str) -> String {
    serde_json::to_string(text).unwrap()
}

// Block children are arrays of inline tables, not JSON objects.
pub(crate) fn inline(value: &serde_json::Value, newline: &str, indent: usize) -> String {
    match value {
        serde_json::Value::Object(map) => format!(
            "{{ {} }}",
            map.iter()
                .map(|(key, value)| {
                    let key = if key.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_') {
                        key.clone()
                    } else {
                        quote(key)
                    };
                    format!("{key} = {}", inline(value, newline, indent))
                })
                .collect::<Vec<_>>()
                .join(", ")
        ),
        serde_json::Value::Array(items) if items.iter().any(serde_json::Value::is_object) => {
            let pad = " ".repeat(indent);
            let mut value = String::from("[");
            for item in items {
                value.push_str(&format!(
                    "{newline}{pad}  {},",
                    inline(item, newline, indent + 2)
                ));
            }
            format!("{value}{newline}{pad}]")
        }
        _ => value.to_string(),
    }
}

fn may_have_comment(text: &str) -> bool {
    if !text.contains('#') {
        return false;
    }
    let mut chars = text.chars();
    let mut quoted = false;
    while let Some(c) = chars.next() {
        match c {
            '"' => quoted = !quoted,
            '\\' if quoted => {
                chars.next();
            }
            '#' | '\'' if !quoted => return true,
            _ => {}
        }
    }
    quoted || text.contains("\"\"\"")
}

pub fn plan(
    symbols: &[Symbol],
    text: &str,
    scope: &str,
    design: &Design,
) -> Result<String, String> {
    super::describe_design(symbols, text, scope, design.clone())?;
    let original = read(text, scope)?;
    if original == *design {
        return Ok(text.to_owned());
    }
    let newline = if text.contains("\r\n") { "\r\n" } else { "\n" };
    let mut candidate = text.to_owned();
    let mut edits = Vec::new();
    let mut missing = String::new();
    let header = format!("[visual.{}]", quote(scope));
    let (section, position) = if let Some(span) = parse(text, scope)? {
        let range = span.span();
        if !text[range.clone()].starts_with('[') {
            return Err("Use a separate visual table to preserve manual settings.".into());
        }
        let position = text[range.end..]
            .find('\n')
            .map_or(text.len(), |idx| range.end + idx + 1);
        (span.into_inner(), position)
    } else {
        missing.push_str(&format!("{header}{newline}version = 1{newline}"));
        (
            Section {
                version: Spanned::new(0..0, 1),
                members: None,
                blocks: None,
                prefills: None,
                forms: None,
                results: None,
                result_sources: None,
            },
            text.len(),
        )
    };
    let mut change =
        |key: &str, span: Option<std::ops::Range<usize>>, value: String| -> Result<(), String> {
            if let Some(span) = span {
                let old = &text[span.clone()];
                if (old.contains('\n') && may_have_comment(old))
                    || (matches!(key, "results" | "forms" | "prefills" | "result_sources")
                        && !old.starts_with('{'))
                {
                    return Err(format!(
                        "Edit {key} manually to preserve custom TOML or comments."
                    ));
                }
                edits.push((span, value));
            } else {
                missing.push_str(&format!("{key} = {value}{newline}"));
            }
            Ok(())
        };
    if design.blocks != original.blocks {
        let mut value = String::from("[");
        for block in &design.blocks {
            value.push_str(&format!(
                "{newline}  {},",
                inline(&serde_json::to_value(block).unwrap(), newline, 2)
            ));
        }
        if !design.blocks.is_empty() {
            value.push_str(newline)
        }
        value.push(']');
        change("blocks", section.blocks.as_ref().map(Spanned::span), value)?;
    }
    if design.prefills != original.prefills {
        change(
            "prefills",
            section.prefills.as_ref().map(Spanned::span),
            inline(&serde_json::to_value(&design.prefills).unwrap(), newline, 0),
        )?;
    }
    if design.forms != original.forms {
        change(
            "forms",
            section.forms.as_ref().map(Spanned::span),
            inline(&serde_json::to_value(&design.forms).unwrap(), newline, 0),
        )?;
    }
    let separate = section
        .results
        .as_ref()
        .is_some_and(|item| !text[item.span()].starts_with('{'));
    if design.results != original.results && !separate {
        change(
            "results",
            section.results.as_ref().map(Spanned::span),
            inline(&serde_json::to_value(&design.results).unwrap(), newline, 0),
        )?;
    }
    if design.result_sources != original.result_sources && !design.result_sources.is_empty() {
        change(
            "result_sources",
            section.result_sources.as_ref().map(Spanned::span),
            inline(
                &serde_json::to_value(&design.result_sources).unwrap(),
                newline,
                0,
            ),
        )?;
    }
    if design.members != original.members {
        if let Some(members) = &design.members {
            change(
                "members",
                section.members.as_ref().map(Spanned::span),
                serde_json::to_string(members).unwrap(),
            )?;
        } else if let Some(previous) = &section.members {
            let span = previous.span();
            let start = text[..span.start].rfind('\n').map_or(0, |i| i + 1);
            if text[start..span.start]
                .trim_end()
                .strip_suffix('=')
                .map(str::trim)
                != Some("members")
                || text[span.clone()].contains('#')
            {
                return Err("Review the members declaration manually before returning to automatic membership.".into());
            }
            let end = span.end + usize::from(text[span.end..].starts_with(newline)) * newline.len();
            edits.push((start..end, String::new()));
        }
    }
    if design.result_sources.is_empty() && !original.result_sources.is_empty() {
        let span = section.result_sources.as_ref().ok_or(MANUAL)?.span();
        let line = text[..span.start].rfind('\n').map_or(0, |i| i + 1);
        let key = text[line..span.start]
            .trim_end()
            .strip_suffix('=')
            .map(str::trim);
        if key != Some("result_sources")
            || !text[span.clone()].starts_with('{')
            || may_have_comment(&text[span.clone()])
        {
            return Err(MANUAL.into());
        }
        let end = span.end + usize::from(text[span.end..].starts_with(newline)) * newline.len();
        edits.push((line..end, String::new()));
    }
    if design.results != original.results && separate {
        edits.extend(table_results(
            text,
            scope,
            &original.results,
            &design.results,
            newline,
        )?);
    }
    edits.sort_by_key(|(span, _)| std::cmp::Reverse(span.start));
    for (span, value) in edits {
        candidate.replace_range(span, &value)
    }
    if !missing.is_empty() {
        if position > 0 && !text[..position].ends_with('\n') {
            missing.insert_str(0, newline)
        }
        candidate.insert_str(position, &missing);
    }
    // A reset can retire the entire generated table. Restrict cleanup to
    // the parser's exact span and canonical empty lines. Leave hand-written
    // tables, nested settings, trailing notes and surrounding bytes alone.
    if *design == Design::default() {
        if let Some(table) = parse(&candidate, scope)? {
            // The enclosing span can cover just the header. Include each
            // parsed value so a later key cannot change its owning table.
            let section = table.get_ref();
            let end = [
                section.blocks.as_ref().map(Spanned::span),
                section.forms.as_ref().map(Spanned::span),
                section.results.as_ref().map(Spanned::span),
                section.result_sources.as_ref().map(Spanned::span),
                section.prefills.as_ref().map(Spanned::span),
            ]
            .into_iter()
            .flatten()
            .map(|r| r.end)
            .max()
            .unwrap_or_default()
            .max(section.version.span().end);
            let span = table.span().start..end;
            let mut lines = candidate[span.clone()].lines();
            let tail = &candidate[span.end..];
            if lines.next() == Some(header.as_str())
                && lines.next() == Some("version = 1")
                && lines.all(|line| {
                    matches!(
                        line,
                        "blocks = []" | "forms = {  }" | "results = {  }" | "prefills = {  }"
                    )
                })
                && (tail.is_empty() || tail.starts_with(newline))
            {
                let end = span.end + if tail.is_empty() { 0 } else { newline.len() };
                candidate.replace_range(span.start..end, "");
            }
        }
    }
    if super::describe(symbols, &candidate, scope)?.design != *design {
        return Err("Review the visual layout manually. Its effective values differ.".into());
    }
    Ok(candidate)
}

// An explicit table owns its header and individual variant assignments.
// Spans for implicit parent tables can encompass unrelated declarations.
// Never replace such a parent as a single contiguous range.
#[derive(Deserialize)]
struct ResultsIndex {
    visual: BTreeMap<String, IndexedModule>,
}
#[derive(Deserialize)]
struct IndexedModule {
    #[serde(default)]
    results: BTreeMap<String, Spanned<BTreeMap<String, Spanned<toml::Value>>>>,
}

type Edit = (std::ops::Range<usize>, String);
const MANUAL: &str = "Edit this result in hug.layout.toml to preserve custom keys or comments.";

fn table_results(
    text: &str,
    scope: &str,
    before: &BTreeMap<String, Views>,
    after: &BTreeMap<String, Views>,
    newline: &str,
) -> Result<Vec<Edit>, String> {
    let mut index: ResultsIndex = toml::from_str(text).map_err(|_| MANUAL)?;
    let tables = index.visual.remove(scope).ok_or(MANUAL)?.results;
    let mut edits = vec![];
    for (target, original) in before {
        if after.get(target) == Some(original) {
            continue;
        }
        let table = tables.get(target).ok_or(MANUAL)?;
        let start = table.span().start;
        if !text[start..].starts_with('[') {
            return Err(MANUAL.into());
        }
        let position = text[start..]
            .find('\n')
            .map_or(text.len(), |i| start + i + 1);
        let old = serde_json::to_value(original).unwrap();
        let new = serde_json::to_value(after.get(target)).unwrap();
        let mut insert = String::new();
        for key in ["shared", "wide", "narrow", "targets"] {
            if new[key] == old[key] {
                continue;
            }
            if let Some(previous) = table.get_ref().get(key) {
                let span = previous.span();
                let raw = &text[span.clone()];
                if !raw.starts_with('{') || may_have_comment(raw) {
                    return Err(MANUAL.into());
                }
                if new[key].is_null() {
                    let line = text[..span.start].rfind('\n').map_or(0, |i| i + 1);
                    if text[line..span.start]
                        .trim_end()
                        .strip_suffix('=')
                        .map(str::trim)
                        != Some(key)
                    {
                        return Err(MANUAL.into());
                    }
                    let end = span.end
                        + usize::from(text[span.end..].starts_with(newline)) * newline.len();
                    edits.push((line..end, String::new()));
                } else {
                    edits.push((span, inline(&new[key], newline, 0)));
                }
            } else {
                insert.push_str(&format!(
                    "{key} = {}{newline}",
                    inline(&new[key], newline, 0)
                ));
            }
        }
        if new.is_null() {
            if text[start..position].contains('#') {
                return Err(MANUAL.into());
            }
            edits.push((start..position, String::new()));
        } else if !insert.is_empty() {
            edits.push((position..position, insert));
        }
    }
    let mut append = String::new();
    for (target, views) in after {
        if before.contains_key(target) {
            continue;
        }
        if append.is_empty() && !text.ends_with('\n') {
            append.push_str(newline);
        }
        append.push_str(&format!(
            "{newline}[visual.{}.results.{}]{newline}",
            quote(scope),
            quote(target)
        ));
        for (key, value) in serde_json::to_value(views).unwrap().as_object().unwrap() {
            append.push_str(&format!("{key} = {}{newline}", inline(value, newline, 0)));
        }
    }
    if !append.is_empty() {
        edits.push((text.len()..text.len(), append));
    }
    Ok(edits)
}
