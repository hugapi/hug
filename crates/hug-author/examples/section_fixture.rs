//! Insert the tutorial's second shipping note and preview both pages from stdin.
use hug_author::{insert_section, inspect_site, set_section_text, Target, Workspace};
use hug_render::preview::{page_from_catalog, page_with_sections};
use hug_source::section_catalog;
use serde_json::json;
use std::{collections::BTreeMap, io, path::Path};

fn main() -> Result<(), String> {
    let mut files: Workspace = serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let actor = match std::env::args().nth(1).as_deref() {
        Some("public") => None,
        Some("guarded") => Some(Target {
            name: "identify".into(),
            path: "auth.py".into(),
        }),
        _ => return Err("Choose public or guarded.".into()),
    };
    let edit = insert_section(
        &files,
        "app.py",
        "checkout",
        &[],
        1,
        "shipping_note",
        actor.as_ref(),
    )
    .map_err(|errors| errors.join("\n"))?;
    let path = Path::new("app.py");
    let before = section_catalog(path, &files["app.py"], &files)?;
    files.extend(edit.files.clone());
    let edit = if let Some(value) = std::env::args().nth(2) {
        let revision = set_section_text(&files, "app.py", "shipping_note", &[1], &value)
            .map_err(|errors| errors.join("\n"))?;
        files.extend(revision.files.clone());
        revision
    } else {
        edit
    };
    let site = inspect_site(&files, "app.py")
        .map_err(|errors| errors.join("\n"))?
        .unwrap_or_default();
    let catalog = section_catalog(path, &files["app.py"], &files)?;
    // An old layout lacks the new call at this position.
    let old = before
        .guarded
        .iter()
        .map(|g| &g.layout)
        .chain(before.pages.iter())
        .find(|p| p.name == "checkout")
        .ok_or("Missing checkout.")?;
    if page_with_sections(old, &site, &catalog.sections).is_ok() {
        return Err("Accepted a section call against the prior layout.".into());
    }
    let mut previews = BTreeMap::new();
    for page in &edit.pages {
        let guard = catalog.guarded.iter().find(|g| g.layout.name == page.name);
        if guard.is_some() && page_from_catalog(&catalog, &site, &page.name, None).is_ok() {
            return Err("Accepted a guarded preview without its provider.".into());
        }
        let html = page_from_catalog(&catalog, &site, &page.name, guard.map(|g| &g.actor))?;
        previews.insert(&page.name, html);
    }
    let result = json!({"files": edit.files, "previews": previews, "review": edit.review});
    serde_json::to_writer(io::stdout(), &result).map_err(|e| e.to_string())
}
