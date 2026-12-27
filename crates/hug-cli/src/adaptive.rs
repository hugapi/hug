//! Local, trusted application launch. Discovery grants no HTTP routes.
use super::{source, Path};
use source::adaptive::{self, Roots, Section};
use std::fs;
use std::process::Command;

fn browse(root: &Path, desktop: bool, no_open: bool) -> Result<u8, String> {
    if desktop {
        let mut command =
            super::command(&super::interpreter()?, "project-browser", root, "", None)?;
        command.env(
            "HUG_INTERNAL_CLI",
            std::env::current_exe().map_err(|e| e.to_string())?,
        );
        return super::launch(command, std::iter::empty());
    }
    let selected = super::library::project_module(
        source::library::Root {
            path: root.to_owned(),
            kind: "project",
        },
        "",
    )?;
    super::library_web::show(selected, !no_open)
}

pub(super) fn launch(
    root: &Path,
    target: &str,
    desktop: bool,
    no_open: bool,
    explicit_backend: bool,
) -> Result<Option<u8>, String> {
    let path = if target == "." {
        match source::adaptive::roots(root)? {
            Roots::Multiple => return browse(root, desktop, no_open).map(Some),
            Roots::Single(path) => path,
            Roots::Empty => return Ok(None),
        }
    } else {
        root.join(target)
            .canonicalize()
            .map_err(|e| format!("{target}: {e}"))?
    };
    if !path.is_file() || !path.extension().is_some_and(|ext| ext == "py") {
        return Err("Select a Python file.".into());
    }
    let (symbols, page) = source::adaptive::module(&path)?;
    if page
        && !desktop
        && !explicit_backend
        && target != "."
        && (symbols.len() != 1 || symbols[0].authored_surfaces.contains(&"page"))
    {
        // Preserve the legacy headless form chooser for hug ui --no-open FILE.py.
        return Ok(None);
    }
    let Some(cmd) = application(root, &path, symbols, desktop, page, false)? else {
        return Ok(None);
    };
    super::launch(cmd, no_open.then(|| "--no-open".to_owned()).into_iter()).map(Some)
}

pub(super) fn reviewed(
    root: &Path,
    module: &str,
    revision: &str,
    desktop: bool,
) -> Result<Command, String> {
    let chosen = source::adaptive::review(root, module)?;
    if chosen.revision != revision {
        return Err("The selected module changed. Review it again.".into());
    }
    let (symbols, page) = source::adaptive::module(&chosen.path)?;
    let cmd = application(root, &chosen.path, symbols, desktop, page, true)?
        .ok_or("Choose an eligible module or an authored page.")?;
    if source::adaptive::review(root, module)?.revision != revision {
        return Err("The selected module changed. Review it again.".into());
    }
    Ok(cmd)
}

fn application(
    root: &Path,
    path: &Path,
    mut symbols: Vec<source::Symbol>,
    desktop: bool,
    page: bool,
    reviewed: bool,
) -> Result<Option<Command>, String> {
    if page {
        let metadata = source::script_metadata(path)?;
        return super::command(
            &super::interpreter()?,
            if desktop { "desktop" } else { "web-pages" },
            path,
            "",
            metadata.as_ref(),
        )
        .map(Some);
    }
    if symbols.is_empty() || symbols.iter().any(|s| !s.authored_surfaces.is_empty()) {
        return Ok(None);
    }
    let ToolLayout {
        layout, sections, ..
    } = tools(root, path, &mut symbols, None)?;
    // The ordinary standalone path also loads named examples.
    if sections.is_empty() || (!reviewed && symbols.len() == 1) {
        return Ok(None);
    }
    if let [section] = sections.as_slice() {
        if let [name] = section.names.as_slice() {
            let selected = symbols
                .iter_mut()
                .find(|s| s.name == *name)
                .ok_or("Choose an eligible public function.")?;
            let mut cmd = super::command(
                &super::interpreter()?,
                if desktop {
                    "implicit-desktop"
                } else {
                    "implicit-web"
                },
                path,
                name,
                selected.script.as_ref(),
            )?;
            // Project browser review does not cover companion example files.
            if !reviewed {
                selected.path = path.to_owned();
                super::form_examples(&mut cmd, selected)?;
            }
            return Ok(Some(cmd));
        }
    }
    let mut cmd = super::command(
        &super::interpreter()?,
        if desktop {
            "adaptive-desktop"
        } else {
            "adaptive-web"
        },
        path,
        &layout,
        symbols[0].script.as_ref(),
    )?;
    for section in sections {
        if let Some(label) = section.label {
            cmd.arg("--group").arg(label);
        }
        cmd.args(section.names);
    }
    Ok(Some(cmd))
}

pub(super) struct ToolLayout {
    pub layout: String,
    pub sections: Vec<Section>,
    pub reason: String,
    pub visual: Option<adaptive::visual::Description>,
}

pub(super) fn tools(
    root: &Path,
    path: &Path,
    symbols: &mut [source::Symbol],
    reviewed_settings: Option<&str>,
) -> Result<ToolLayout, String> {
    let Resolved {
        model,
        origins,
        visual,
        sections,
    } = resolve(root, path, symbols, reviewed_settings)?;
    if reviewed_settings.is_none() && symbols.len() > 1 {
        for entry in &model.entries {
            if let Some(reason) = &entry.reason {
                eprintln!("{}: {reason}", entry.name);
            }
        }
    }
    if sections.is_empty() && visual.is_none() && !origins.organization.hidden.is_empty() {
        return Err(
            "All tools are hidden. Restore a tool in hug studio or edit hug.layout.toml.".into(),
        );
    }
    Ok(ToolLayout {
        layout: model.layout,
        sections,
        reason: origins.layout_reason,
        visual,
    })
}

struct Resolved {
    model: adaptive::Model,
    origins: adaptive::settings::Origins,
    visual: Option<adaptive::visual::Description>,
    sections: Vec<Section>,
}

pub(super) fn layout_text(project: &Path) -> Result<String, String> {
    let file = project.join("hug.layout.toml");
    match fs::symlink_metadata(&file) {
        Ok(meta) if meta.is_file() && meta.len() <= 65536 => {
            fs::read_to_string(&file).map_err(|e| e.to_string())
        }
        Ok(_) => Err("Use a regular hug.layout.toml of at most 64 KiB.".into()),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(String::new()),
        Err(e) => Err(e.to_string()),
    }
}

fn resolve(
    root: &Path,
    path: &Path,
    symbols: &mut [source::Symbol],
    reviewed_settings: Option<&str>,
) -> Result<Resolved, String> {
    let canonical = root.canonicalize().map_err(|e| e.to_string())?;
    let root = canonical.as_path();
    let parent = path.parent().ok_or("Choose a local module.")?;
    let project = if path.starts_with(root) { root } else { parent };
    let relative = path.strip_prefix(project).map_err(|e| e.to_string())?;
    for symbol in symbols.iter_mut() {
        symbol.path = relative.to_owned();
    }
    let from_disk;
    let settings = match reviewed_settings {
        Some(text) => text,
        None => {
            from_disk = layout_text(project)?;
            &from_disk
        }
    };
    let module = relative
        .to_str()
        .ok_or("Use a UTF-8 module name.")?
        .replace(std::path::MAIN_SEPARATOR, "/");
    let (model, origins) =
        adaptive::settings::resolve_model(adaptive::project(symbols), settings, &module, true)?;
    let visual = if settings.is_empty() {
        None
    } else {
        let visual = adaptive::visual::describe(symbols, settings, &module)?;
        (visual.design != adaptive::visual::Design::default()).then_some(visual)
    };
    let mut sections = adaptive::sections(&model, &origins.organization);
    if let Some(desc) = &visual {
        sections = adaptive::visual::visible(desc, &module, &sections);
    }
    Ok(Resolved {
        model,
        origins,
        visual,
        sections,
    })
}

#[derive(serde::Serialize)]
struct Note<'a> {
    name: &'a str,
    kind: &'static str,
    reason: &'a str,
}

// Parameter shapes are questions for the author. Never pass these hints to
// the launch planner, infer an effect or select a reader for automatic execution.
fn suggestion(symbol: &source::Symbol) -> Option<(&'static str, &'static str)> {
    match symbol.fields.as_slice() {
        [cursor, limit]
            if cursor.name == "cursor"
                && cursor.control == Some("nullable_text")
                && limit.name == "limit"
                && limit.annotation.as_deref() == Some("int")
                && [cursor, limit].iter().all(|f| f.binding != "positional_only") =>
        {
            Some(("reader", "Cursor and limit suggest a paged reader. Verify read access, effects and visible columns before using hug.table."))
        }
        [entry, revision, _, ..]
            if entry.name == "entry"
                && revision.name == "revision"
                && [entry, revision].iter().all(|f| f.required && f.annotation.as_deref() == Some("int")) =>
        {
            Some(("correction", "Entry and revision suggest a correction. Review authorization, editable fields and stale edits before linking a refresh."))
        }
        _ => None,
    }
}

pub(super) fn inspect(root: &Path, target: &str, json: bool) -> Result<u8, String> {
    let path = root
        .join(target)
        .canonicalize()
        .map_err(|e| format!("{target}: {e}"))?;
    if !path.is_file() || !path.extension().is_some_and(|ext| ext == "py") {
        return Err("Select a Python file.".into());
    }
    let (mut symbols, registration) = adaptive::declarations(&path)?;
    let mut layout = None;
    let mut sections = Vec::new();
    let mut notes = Vec::new();
    let mut origins = adaptive::settings::Origins::default();
    let mut module = None;
    use adaptive::Registration;
    let reason = match registration {
        Registration::Page => {
            "An authored page takes precedence. Review its access checks.".to_owned()
        }
        Registration::Other => {
            "Use the authored registrations. No automatic forms are proposed.".to_owned()
        }
        Registration::Undeclared if symbols.is_empty() => {
            "No public functions. Check __all__ and private names.".to_owned()
        }
        Registration::Undeclared => {
            let Resolved {
                model,
                origins: settings,
                sections: chosen,
                ..
            } = resolve(root, &path, &mut symbols, None)?;
            origins = settings;
            sections = chosen;
            let visible: std::collections::BTreeSet<_> =
                sections.iter().flat_map(|section| &section.names).collect();
            let relative = symbols[0]
                .path
                .to_string_lossy()
                .replace(std::path::MAIN_SEPARATOR, "/");
            module = Some(relative);
            layout = match visible.len() {
                0 => None,
                1 => Some("single".to_owned()),
                _ => Some(model.layout),
            };
            for symbol in &symbols {
                let (kind, reason) = if let Some(exclusion) = adaptive::exclusion(symbol) {
                    let selected = source::selected_text(symbol);
                    if selected.fields.iter().any(|f| f.is_selected_text())
                        && selected.fields.iter().all(|f| f.control.is_some())
                    {
                        ("excluded", "Select by name with hug ui or hug web for literal text, or add str annotations to join automatic layout.")
                    } else {
                        ("excluded", exclusion)
                    }
                } else if !visible.contains(&symbol.name) {
                    (
                        "hidden",
                        "Hidden in hug.layout.toml. Remove its hidden entry to restore it.",
                    )
                } else if let Some(hint) = suggestion(symbol) {
                    hint
                } else {
                    continue;
                };
                notes.push(Note {
                    name: &symbol.name,
                    kind,
                    reason,
                });
            }
            origins.layout_reason
        }
    };
    const SCOPE: &str =
        "Source only. No code ran. Verify dynamic registrations, access and effects separately.";
    if json {
        println!(
            "{}",
            serde_json::json!({
                "version": 1, "evidence": "source", "scope": SCOPE,
                "module": module, "layout": layout, "reason": reason, "sections": sections,
                "layout_source": origins.layout, "order_sources": origins.order, "notes": notes,
            })
        );
    } else {
        println!("{SCOPE}");
        if let Some(module) = module {
            println!("{module} · {}", layout.as_deref().unwrap_or("no forms"));
        }
        println!("{reason}");
        if let Some(scope) = origins.layout {
            println!("Layout preference in hug.layout.toml ({scope}).");
        }
        if !origins.order.is_empty() {
            println!(
                "Order from hug.layout.toml ({}) then source order.",
                origins.order.join(", ")
            );
        }
        for section in sections {
            println!(
                "  {} · {}",
                section.label.as_deref().unwrap_or("Tools"),
                section.names.join(", ")
            );
        }
        for note in notes {
            println!("  {} ({})  {}", note.name, note.kind, note.reason);
        }
    }
    Ok(0)
}
