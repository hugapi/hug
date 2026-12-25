//! Insert the tutorial's second shipping note and preview both pages from stdin.
use hug_author::{
    insert_section, insert_section_with_args, inspect_site, parameterize_section,
    set_section_argument, set_section_text, Target, Workspace,
};
use hug_render::preview::{page_from_catalog, page_with_sections};
use hug_source::section_catalog;
use serde_json::json;
use std::{collections::BTreeMap, io, path::Path};

fn main() -> Result<(), String> {
    let mut files: Workspace = serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let mut args = std::env::args().skip(1);
    let actor = match args.next().as_deref() {
        Some("public") => None,
        Some("guarded") => Some(Target {
            name: "identify".into(),
            path: "auth.py".into(),
        }),
        _ => return Err("Choose public or guarded.".into()),
    };
    let path = Path::new("app.py");
    let before = section_catalog(path, &files["app.py"], &files)?;
    let revision = args.next();
    let edit = match args.next().as_deref() {
        Some("parameterize") => parameterize_section(
            &files,
            "app.py",
            "shipping_note",
            &[1],
            &revision.ok_or("Missing parameter.")?,
        ),
        Some("insert-day") => insert_section_with_args(
            &files,
            "app.py",
            "checkout",
            &[],
            1,
            "shipping_note",
            &BTreeMap::from([("day".into(), revision.ok_or("Missing day.")?)]),
            actor.as_ref(),
        ),
        Some("edit-day") => set_section_argument(
            &files,
            "app.py",
            "checkout",
            &[1],
            "day",
            &revision.ok_or("Missing day.")?,
            actor.as_ref(),
        ),
        None => {
            let inserted = insert_section(
                &files,
                "app.py",
                "checkout",
                &[],
                1,
                "shipping_note",
                actor.as_ref(),
            )
            .map_err(|errors| errors.join("\n"))?;
            if let Some(value) = revision {
                files.extend(inserted.files);
                set_section_text(&files, "app.py", "shipping_note", &[1], &value)
            } else {
                Ok(inserted)
            }
        }
        _ => return Err("Unknown edit.".into()),
    }
    .map_err(|errors| errors.join("\n"))?;
    files.extend(edit.files.clone());
    let site = inspect_site(&files, "app.py")
        .map_err(|errors| errors.join("\n"))?
        .unwrap_or_default();
    let catalog = section_catalog(path, &files["app.py"], &files)?;
    // Reject both a missing call and a stale value at identical byte offsets.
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
