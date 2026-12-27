use super::{Block, Design, FormOptions, Symbol, Views};
use serde::Deserialize;
use std::collections::BTreeMap;
use toml::Spanned;

#[derive(Deserialize)]
struct Document {
    #[serde(default)]
    visual: BTreeMap<String, Spanned<Section>>,
}

#[derive(Deserialize, Default)]
#[serde(deny_unknown_fields)]
struct Section {
    version: u8,
    members: Option<Spanned<Vec<String>>>,
    blocks: Option<Spanned<Vec<Block>>>,
    forms: Option<Spanned<BTreeMap<String, FormOptions>>>,
    results: Option<Spanned<BTreeMap<String, Views>>>,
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
    if section.as_ref().is_some_and(|s| s.get_ref().version != 1) {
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
        forms: section.forms.map(Spanned::into_inner).unwrap_or_default(),
        results: section.results.map(Spanned::into_inner).unwrap_or_default(),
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
        (Section::default(), text.len())
    };
    let mut change =
        |key: &str, span: Option<std::ops::Range<usize>>, value: String| -> Result<(), String> {
            if let Some(span) = span {
                let old = &text[span.clone()];
                if (old.contains('\n') && may_have_comment(old))
                    || (matches!(key, "results" | "forms") && !old.starts_with('{'))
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
    if design.forms != original.forms {
        change(
            "forms",
            section.forms.as_ref().map(Spanned::span),
            inline(&serde_json::to_value(&design.forms).unwrap(), newline, 0),
        )?;
    }
    if design.results != original.results {
        change(
            "results",
            section.results.as_ref().map(Spanned::span),
            inline(&serde_json::to_value(&design.results).unwrap(), newline, 0),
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
    if super::describe(symbols, &candidate, scope)?.design != *design {
        return Err("Review the visual layout manually. Its effective values differ.".into());
    }
    Ok(candidate)
}
