//! Editing is opt-in and scoped to a discovered literal page. There is no
//! endpoint for submitting Python source or offsets from a client.
use crate::{layout, storage::Snapshot};
use hug_render::preview;
use hug_source::{pages_from_text, PageLayout};
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use similar::TextDiff;
use std::path::{Path, PathBuf};

mod watch;
pub(crate) use watch::Watch;

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    Preview,
    Review,
    Save,
}

// The same exact sibling bytes inform inspection, preview and commit.
// Only direct Python files in this directory may participate.
struct Sources {
    files: std::collections::BTreeMap<String, String>,
    dependencies: Vec<crate::transaction::Dependency>,
    revision: String,
    ambiguous: bool,
}
impl Sources {
    fn load(path: &Path, snapshot: &Snapshot, source: &str) -> Result<Self, String> {
        let imports = hug_source::local_imports(source, local_name(path)?)?;
        Self::with_imports(path, snapshot, &imports)
    }
    fn with_imports(path: &Path, snapshot: &Snapshot, imports: &[PathBuf]) -> Result<Self, String> {
        let module = local_name(path)?;
        let root = path.parent().ok_or("Missing project directory.")?;
        let mut files = std::collections::BTreeMap::new();
        let mut dependencies = Vec::new();
        let mut hash = Sha256::new().chain_update(snapshot.revision());
        let mut remaining = 16usize * 1024 * 1024;
        let mut ambiguous = false;
        for input in imports {
            if input.components().count() != 1 || input == module {
                continue;
            }
            let full = root.join(input);
            if !full
                .try_exists()
                .map_err(|_| "Check sibling permissions.")?
            {
                // A new package or namespace directory can shadow a previously
                // missing direct module even when there are no other siblings.
                match full.with_extension("").symlink_metadata() {
                    Ok(info) => ambiguous |= !info.is_file(),
                    Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
                    Err(_) => return Err("Check sibling permissions.".into()),
                }
                continue;
            }
            let sibling = Snapshot::read(&full)?;
            let bytes = sibling.source_bytes()?;
            remaining = remaining
                .checked_sub(bytes.len())
                .ok_or("Use fewer or smaller sibling modules.")?;
            let name = input.to_str().ok_or("Use UTF-8 module names.")?.to_string();
            hash.update(sibling.revision());
            if let Ok(contents) = std::str::from_utf8(&bytes) {
                files.insert(name, contents.to_string());
            }
            dependencies.push((input.with_extension("hug.toml"), sibling.companion_bytes()));
            dependencies.push((input.clone(), Some(bytes)));
        }
        ambiguous |= !files.is_empty() && crate::editor::check_imports(root, &files).is_err();
        if ambiguous {
            hash.update(b"ambiguous imports");
        }
        let revision = if dependencies.is_empty() && !ambiguous {
            snapshot.revision().to_string()
        } else {
            format!("{:x}", hash.finalize())
        };
        Ok(Self {
            files,
            dependencies,
            revision,
            ambiguous,
        })
    }
}
fn local_name(path: &Path) -> Result<&Path, String> {
    path.file_name()
        .map(Path::new)
        .ok_or_else(|| "Choose a module.".into())
}

// For signature reconciliation retain only this page and the same direct
// imports already used by its projection. An ambiguous import has no baseline.
pub(crate) fn workspace(
    path: &Path,
    snapshot: &Snapshot,
) -> Result<(String, hug_author::Workspace), String> {
    let text = String::from_utf8(snapshot.source_bytes()?)
        .map_err(|_| "Reconciliation requires a UTF-8 page.")?;
    let mut sources = Sources::load(path, snapshot, &text)?;
    if sources.ambiguous || sources.dependencies.len() != 2 * sources.files.len() {
        return Err("Resolve conflicting or unreadable imports before repairing the page.".into());
    }
    let file = local_name(path)?
        .to_str()
        .ok_or("Use a UTF-8 module name.")?;
    sources.files.insert(file.to_owned(), text);
    Ok((sources.revision, sources.files))
}

pub fn revision(path: &Path, snapshot: &Snapshot) -> Result<String, String> {
    let bytes = snapshot.source_bytes()?;
    match std::str::from_utf8(&bytes) {
        Ok(source) => Ok(Sources::load(path, snapshot, source)?.revision),
        Err(_) => Ok(snapshot.revision().to_string()),
    }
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
    let Some(page) = pages.iter().find(|p| p.name == name) else {
        return Ok(None);
    };
    let inputs = Sources::load(path, snapshot, text)?;
    let name_only = local_name(path)?;
    if inputs.ambiguous {
        let reason = "Resolve conflicting sibling modules or packages before inspecting this page.";
        if page.root.kind == "opaque" {
            return Ok(Some(document(
                path,
                &inputs.revision,
                page,
                Some(reason.into()),
            )));
        }
        return Err(reason.into());
    }
    // Ordinary inspection keeps guarded factories opaque. Opt in only
    // when the framework can prove the literal provider binding and tree.
    if page.root.kind == "opaque" {
        if let Some(known) =
            hug_source::pages_with_actor_in_workspace(name_only, text, &inputs.files)?
                .into_iter()
                .find(|p| p.layout.name == name)
        {
            let provider = known.actor;
            let line_at = |path: &str, offset: usize| -> Result<usize, String> {
                let source = if Path::new(path) == name_only {
                    text
                } else {
                    inputs
                        .files
                        .get(path)
                        .ok_or("Reopen this page to review the binding.")?
                };
                let prefix = source
                    .get(..offset)
                    .ok_or("Binding changed. Reopen this page.")?;
                Ok(1 + prefix.bytes().filter(|c| *c == b'\n').count())
            };
            let line = line_at(&provider.path, provider.definition.start)?;
            let mut result = document(
                path,
                &inputs.revision,
                &known.layout,
                Some(
                    "Guarded page. Review the identity provider and each action in Python.".into(),
                ),
            );
            result["edit_display"] = json!(
                inputs.dependencies.len() == 2 * inputs.files.len()
                    && layout::display_eligible(&pages, &known.layout, text).is_ok()
            );
            result["actor"] = json!({"path":provider.path,"name":provider.name,"line":line});
            let mut controls = Vec::new();
            for control in known.controls {
                let line = line_at(&control.path, control.definition.start)?;
                controls.push(json!({"node":control.node,"kind":control.kind,"binding":control.binding,"target":control.target,"path":control.path,"line":line,"receives_actor":control.receives_actor}));
            }
            result["controls"] = Value::Array(controls);
            include_site(&mut result, name_only, text, inputs.files, &known.layout)?;
            return Ok(Some(result));
        }
    }
    let resolved = if inputs.files.is_empty() {
        pages
    } else {
        hug_source::pages_in_workspace(name_only, text, &inputs.files)?
    };
    let index = resolved
        .iter()
        .position(|p| p.name == name)
        .ok_or("Page changed. Reopen the module.")?;
    let readonly = layout::editable(&resolved, index, text).err();
    let mut result = document(path, &inputs.revision, &resolved[index], readonly);
    if resolved[index].root.kind != "opaque" {
        include_site(&mut result, name_only, text, inputs.files, &resolved[index])?;
    }
    Ok(Some(result))
}

// Keep one exact in-memory snapshot for both site inspection and route choices.
// During project open, visible choices are further scoped to the launch target.
fn include_site(
    result: &mut Value,
    path: &Path,
    source: &str,
    mut files: hug_author::Workspace,
    page: &PageLayout,
) -> Result<(), String> {
    let name = path.to_str().ok_or("Use a UTF-8 module name.")?;
    files.insert(name.to_owned(), source.to_owned());
    match hug_author::inspect_site(&files, name) {
        Ok(site) => {
            if let Some(site) = site {
                result["html"] = json!(preview::page_with_site(page, &site)?);
                result["site"] = json!(site);
            }
            match crate::editor::site_routes(&files, name) {
                Ok(routes) => result["site_routes"] = json!(routes),
                Err(reason) => result["site_error"] = json!(reason),
            }
        }
        Err(_) if matches!(hug_author::existing_site(&files, name), Ok(None)) => {
            // Registration may be valid even when the stricter insertion
            // rules for a new site declaration do not apply to this file.
            result["site_unavailable"] =
                json!("To author a theme, use a standalone module with one leading import hug.");
        }
        Err(_) => {
            result["site_error"] = json!("Cannot verify site settings for this module. Review the Python source. The preview shows only the page layout.");
        }
    }
    Ok(())
}

fn document(path: &Path, revision: &str, page: &PageLayout, readonly: Option<String>) -> Value {
    json!({
        "revision":revision, "name":page.name, "line":page.line,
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
    actor: Option<&hug_author::Target>,
    mode: Mode,
    digest: Option<String>,
) -> Result<Value, String> {
    let snapshot = Snapshot::read(path)?;
    let original =
        String::from_utf8(snapshot.source_bytes()?).map_err(|_| "Page edits require UTF-8.")?;
    let sources = Sources::load(path, &snapshot, &original)?;
    if sources.ambiguous || sources.revision != revision {
        return Err(
            "The page or companion changed. Reopen it and review your layout edits.".into(),
        );
    }
    let module = local_name(path)?;
    if actor.is_some() && sources.dependencies.len() != 2 * sources.files.len() {
        return Err("Check the encoding of each imported module before editing this page.".into());
    }
    let (candidate, layout) =
        layout::apply_in(&sources.files, module, &original, name, edits, actor)?;
    let mut files = sources.files;
    let file = module.to_str().ok_or("Use a UTF-8 module name.")?;
    files.insert(file.to_owned(), candidate.clone());
    let html = match crate::editor::existing_site(&files, file) {
        Ok(Some(site)) => preview::page_with_site(&layout, &site)?,
        Ok(None) => preview::page(&layout),
        Err(_) => {
            return Err(
                "Check the site declaration and local links before editing the page.".into(),
            )
        }
    };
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
    if sources.dependencies.is_empty() {
        let (scope, replacement) = changed_range(&original, &candidate);
        snapshot.save_layout(revision, scope, replacement)?;
    } else {
        let mut dependencies = sources.dependencies;
        dependencies.push((
            module.with_extension("hug.toml"),
            snapshot.companion_bytes(),
        ));
        let edit = crate::transaction::Change {
            path: module.into(),
            before: Some(original.into_bytes()),
            after: Some(candidate.as_bytes().to_vec()),
        };
        let tx = crate::transaction::Transaction::prepare(
            path.parent().ok_or("Missing project directory.")?,
            vec![edit],
            dependencies,
        )?;
        tx.commit()?;
    }
    let saved = Snapshot::read(path)?;
    if saved.source_bytes()? != candidate.as_bytes() {
        return Err("The page changed again after saving. Check the file in your editor.".into());
    }
    describe(path, name, &saved)?.ok_or_else(|| "Saved page changed. Reopen the file.".into())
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
