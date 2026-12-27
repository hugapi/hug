//! Keep a provider and its controls on the authored page. This is a static
//! refusal for known bindings, never a claim that other functions are safe.
use super::{Snapshot, STALE};
use hug_author::Workspace;
use hug_source::ActorPageLayout;
use std::path::Path;

const GUARDED: &str = "This function is a provider or control on a guarded page. Open that page to run it with its access checks.";
const CHECK: &str =
    "Cannot verify local page bindings. Check sibling Python files and reopen the project.";

fn bound(page: &ActorPageLayout, file: &str, name: &str) -> bool {
    (page.actor.path == file && page.actor.name == name)
        || page
            .controls
            .iter()
            .any(|c| c.path == file && c.target == name)
}

fn check(file: &str, name: &str, files: &Workspace) -> Result<(), String> {
    for (module, text) in files {
        let path = Path::new(module);
        if !hug_source::has_page_declaration_from_text(path, text).map_err(|_| CHECK)? {
            continue;
        }
        // The page planner resolves same-module and direct sibling bindings.
        // A similarly named action in a different file is not a match.
        if module != file
            && !hug_source::local_imports(text, path)
                .map_err(|_| CHECK)?
                .iter()
                .any(|p| p == Path::new(file))
        {
            continue;
        }
        let catalog = hug_source::control_section_catalog(path, text, files).map_err(|_| CHECK)?;
        if catalog.guarded.iter().any(|p| bound(p, file, name)) {
            return Err(GUARDED.into());
        }
        // Existing handwritten pages can use path= or an unannotated
        // provider, both outside the narrower page creation vocabulary.
        for page in &catalog.pages {
            if page.root.kind == "opaque"
                && !catalog.guarded.iter().any(|p| p.layout.name == page.name)
                && ActorPageLayout::existing(path, text, files, &page.name)
                    .map_err(|_| CHECK)?
                    .is_some_and(|p| bound(&p, file, name))
            {
                return Err(GUARDED.into());
            }
        }
    }
    Ok(())
}

pub(super) fn standalone(
    source: &Path,
    name: &str,
    text: &str,
    directory: bool,
) -> Result<(), String> {
    let file = source.file_name().and_then(|s| s.to_str()).ok_or(STALE)?;
    let mut files = Workspace::from([(file.to_owned(), text.to_owned())]);
    if directory {
        let root = source.parent().ok_or(STALE)?;
        // Apply exactly the source inventory exclusions. File and function
        // launches never enumerate or open other modules for this check.
        let mut remaining = 16usize * 1024 * 1024;
        for sibling in hug_source::adaptive::files(root).map_err(|_| CHECK)? {
            if sibling == source || sibling.parent() != Some(root) {
                continue;
            }
            let module = sibling.file_name().and_then(|s| s.to_str()).ok_or(CHECK)?;
            let bytes = Snapshot::read(&sibling)
                .and_then(|s| s.source_bytes())
                .map_err(|_| CHECK)?;
            remaining = remaining.checked_sub(bytes.len()).ok_or(CHECK)?;
            files.insert(
                module.to_owned(),
                String::from_utf8(bytes).map_err(|_| CHECK)?,
            );
        }
    }
    check(file, name, &files)
}
