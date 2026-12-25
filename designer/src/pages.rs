//! Editing is opt-in and scoped to a discovered literal page. There is no
//! endpoint for submitting Python source or offsets from a client.
use crate::{layout, storage::Snapshot};
use hug_render::preview;
use hug_source::{pages_from_text, PageLayout};
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use similar::TextDiff;
use std::path::Path;

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    Preview,
    Review,
    Save,
}

pub fn describe(path: &Path, name: &str, snapshot: &Snapshot) -> Result<Option<Value>, String> {
    let bytes = snapshot.source_bytes()?;
    // Hug form discovery also accepts non-UTF-8 sources. Only exact UTF-8
    // spans can participate in the separate Python editing workflow.
    let Ok(text) = std::str::from_utf8(&bytes) else {
        return Ok(None);
    };
    let Ok(pages) = pages_from_text(path, text) else {
        return Ok(None);
    };
    let Some(page) = pages.into_iter().find(|p| p.name == name) else {
        return Ok(None);
    };
    let readonly = layout::inspect(path, text, name).err();
    Ok(Some(document(path, snapshot, &page, readonly)))
}

fn document(
    path: &Path,
    snapshot: &Snapshot,
    page: &PageLayout,
    readonly: Option<String>,
) -> Value {
    json!({
        "revision":snapshot.revision(), "name":page.name, "line":page.line,
        "settings":path.file_name().unwrap_or_default().to_string_lossy(),
        "html": preview::page(page), "page":page, "readonly":readonly,
        "overrides":{"edits":[]}
    })
}

pub fn change(
    path: &Path,
    name: &str,
    revision: &str,
    edits: &[layout::Edit],
    mode: Mode,
    digest: Option<String>,
) -> Result<Value, String> {
    let snapshot = Snapshot::read(path)?;
    if snapshot.revision() != revision {
        return Err(
            "The page or companion changed. Reopen it and review your layout edits.".into(),
        );
    }
    let original =
        String::from_utf8(snapshot.source_bytes()?).map_err(|_| "Page edits require UTF-8.")?;
    let candidate = layout::apply(path, &original, name, edits)?;
    let layout = layout::inspect(path, &candidate, name)?;
    let html = preview::page(&layout);
    if matches!(mode, Mode::Preview) {
        return Ok(json!({"page":layout,"html":html}));
    }
    let expected = format!(
        "{:x}",
        Sha256::new()
            .chain_update(b"page")
            .chain_update(revision)
            .chain_update(name.as_bytes())
            .chain_update([0])
            .chain_update(&candidate)
            .finalize()
    );
    if matches!(mode, Mode::Review) {
        let diff = TextDiff::from_lines(&original, &candidate)
            .unified_diff()
            .context_radius(0)
            .to_string();
        return Ok(json!({"page":layout,"html":html,"diff":diff,"digest":expected}));
    }
    if digest.as_deref() != Some(&expected) {
        return Err("Review this exact Python change before saving.".into());
    }
    let (scope, replacement) = changed_range(&original, &candidate);
    snapshot.save_layout(revision, scope, replacement)?;
    let saved = Snapshot::read(path)?;
    if saved.source_bytes()? != candidate.as_bytes() {
        return Err("The page changed again after saving. Check the file in your editor.".into());
    }
    Ok(document(path, &saved, &layout, None))
}

// A reviewed batch may change a local form declaration and its use site.
// Keep both boundaries on complete characters even for similar Unicode.
fn changed_range<'a>(before: &str, after: &'a str) -> (std::ops::Range<usize>, &'a [u8]) {
    let same = |(a, b): &(char, char)| a == b;
    let start: usize = before
        .chars()
        .zip(after.chars())
        .take_while(same)
        .map(|(c, _)| c.len_utf8())
        .sum();
    let tail: usize = before[start..]
        .chars()
        .rev()
        .zip(after[start..].chars().rev())
        .take_while(same)
        .map(|(c, _)| c.len_utf8())
        .sum();
    (
        start..before.len() - tail,
        &after.as_bytes()[start..after.len() - tail],
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn utf8_edges_and_separated_changes() {
        for (before, after) in [
            ("abc🧊d", "abc🧡d"),
            ("title and body", "Title and Body"),
            ("same", "same"),
            ("abc", "ab"),
            ("ab", "abc"),
        ] {
            let (range, value) = changed_range(before, after);
            let mut result = before.to_owned();
            result.replace_range(range, std::str::from_utf8(value).unwrap());
            assert_eq!(result, after);
        }
    }
}
