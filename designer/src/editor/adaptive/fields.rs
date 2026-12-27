//! Shared presentation belongs to one reviewed module and its root layout.
use super::{visual, Snapshot, Symbol, Target, Transaction, STALE};
use hug_render::preview;
use serde_json::{json, Value};
use std::{collections::BTreeMap, path::Path, sync::Arc};

#[derive(serde::Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub(super) struct Patch {
    target: usize,
    name: String,
    control: String,
    revision: String,
    values: visual::InputStyle,
}

pub(super) fn plan(
    patches: &[Patch],
    targets: &[Arc<Target>],
    symbols: &[Symbol],
    snapshot: &Snapshot,
    scope: &str,
    canvas: &mut Value,
) -> Result<Vec<u8>, String> {
    if canvas["shared_fields"] != true || canvas["scope"] != scope {
        return Err("Open a finished module directly or choose a module at the project root to save fields and layout together.".into());
    }
    let mut changes = BTreeMap::new();
    let mut affected = BTreeMap::new();
    for patch in patches {
        if snapshot.revision() != patch.revision {
            return Err(STALE.into());
        }
        let target = targets.get(patch.target).ok_or(STALE)?;
        let id = format!("{scope}:{}", target.name);
        let tool = &canvas["tools"][&id];
        let visible = canvas["sections"].as_array().ok_or(STALE)?.iter().any(|s| {
            s["names"]
                .as_array()
                .is_some_and(|names| names.iter().any(|n| n == &target.name))
        });
        if tool["target"] != patch.target || !visible {
            return Err(
                "Choose a visible form in the selected module or discard its staged field changes."
                    .into(),
            );
        }
        let symbol = symbols
            .iter()
            .find(|s| s.path == Path::new(scope) && s.name == target.name)
            .ok_or(STALE)?;
        if !symbol.authored_surfaces.is_empty()
            || symbol.placeholder_line.is_some()
            || !symbol
                .adaptive_fields()
                .any(|f| f.name == patch.name && f.control == Some(patch.control.as_str()))
            || patch
                .name
                .split('.')
                .any(|part| !hug_render::public_identifier(part))
        {
            return Err("Choose an editable public input in this form.".into());
        }
        if changes
            .insert(
                (target.name.as_str(), patch.name.as_str()),
                json!(patch.values),
            )
            .is_some()
        {
            return Err("Review each shared input once.".into());
        }
        affected.insert(id, (symbol, patch.target));
    }
    let candidate = snapshot.edit_fields(&changes)?;
    for (id, (symbol, index)) in affected {
        let presentation = preview::candidate(symbol, &candidate)?;
        preview::render(symbol, &presentation)?;
        // Keep independent facts such as draft inputs and record names.
        canvas["tools"][&id]["fields"] =
            super::canvas::tool(symbol, index, &candidate)?["fields"].take();
    }
    Ok(candidate.into_bytes())
}

/// Keep the original line numbering and file boundaries. A comment may be
/// unrelated even on a changed line. Number comments so moves are visible
/// and require identical contents in order, including during undo.
struct Excerpt<'a> {
    text: String,
    comments: Vec<&'a str>,
    mixed: Vec<bool>,
}

fn excerpt(source: &str) -> Excerpt<'_> {
    use toml_parser::lexer::TokenKind;
    let mut text = String::with_capacity(source.len());
    let mut comments = vec![];
    let mut mixed = vec![false];
    let mut depth = 0_usize;
    let mut start = 0;
    for token in toml_parser::Source::new(source).lex() {
        let span = token.span();
        let raw = &source[span.start()..span.end()];
        match token.kind() {
            TokenKind::Comment => {
                text.push_str(&source[start..span.start()]);
                comments.push(raw);
                text.push_str(&format!("# [comment {}]", comments.len()));
                start = span.end();
            }
            TokenKind::LeftCurlyBracket => {
                depth += 1;
                // An inline table may contain several unrelated fields.
                let line = mixed.len() - 1;
                mixed[line] = true;
            }
            TokenKind::RightCurlyBracket => depth = depth.saturating_sub(1),
            _ => {}
        }
        mixed.extend(raw.matches('\n').map(|_| depth > 0));
    }
    text.push_str(&source[start..]);
    Excerpt {
        text,
        comments,
        mixed,
    }
}

fn shared_diff(tx: &Transaction) -> Result<String, String> {
    use similar::{DiffTag, TextDiff};
    let mut result = String::new();
    for change in tx.changes() {
        let file = change.path.to_str().ok_or(STALE)?;
        let old = excerpt(
            std::str::from_utf8(change.before.as_deref().unwrap_or_default()).map_err(|_| STALE)?,
        );
        let new = excerpt(
            std::str::from_utf8(change.after.as_deref().unwrap_or_default()).map_err(|_| STALE)?,
        );
        if old.comments != new.comments {
            return Err(
                "Move comments to separate lines before reviewing these settings together.".into(),
            );
        }
        let diff = TextDiff::from_lines(&old.text, &new.text);
        if file.ends_with(".hug.toml")
            && diff.ops().iter().any(|op| {
                op.tag() != DiffTag::Equal
                    && (op.old_range().any(|i| old.mixed.get(i) != Some(&false))
                        || op.new_range().any(|i| new.mixed.get(i) != Some(&false)))
            })
        {
            return Err("Put edited fields in separate TOML sections before reviewing them together with layout changes.".into());
        }
        result.push_str(
            &diff
                .unified_diff()
                .context_radius(0)
                .header(
                    if change.before.is_some() {
                        file
                    } else {
                        "/dev/null"
                    },
                    if change.after.is_some() {
                        file
                    } else {
                        "/dev/null"
                    },
                )
                .to_string(),
        );
    }
    Ok(result)
}

/// Context can include unrelated functions in the same companion.
pub(super) fn review(tx: &Transaction, response: &mut Value) -> Result<(), String> {
    if let Some(change) = tx
        .changes()
        .iter()
        .find(|c| c.path.to_str().is_some_and(|p| p.ends_with(".hug.toml")))
    {
        let file = change.path.to_str().ok_or(STALE)?;
        response["shared_fields"] = json!(true);
        response["scope"] = json!(format!(
            "{}.py",
            file.strip_suffix(".hug.toml").ok_or(STALE)?
        ));
        response["layout_changed"] = json!(tx
            .changes()
            .iter()
            .any(|item| item.path == Path::new(super::transaction::LAYOUT)));
        response["review"]=json!([format!("Shared input settings in {file} also apply when opening the function directly. Screen-specific placement overrides still take precedence. Numbered comments keep their original text.")]);
        response["diff"] = json!(shared_diff(tx)?);
    } else {
        response["diff"] = json!(super::diff(tx)?);
    }
    Ok(())
}
