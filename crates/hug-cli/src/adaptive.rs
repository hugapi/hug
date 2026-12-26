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
    } = tools(root, path, &mut symbols, true)?;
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
}

pub(super) fn tools(
    root: &Path,
    path: &Path,
    symbols: &mut [source::Symbol],
    explain: bool,
) -> Result<ToolLayout, String> {
    let canonical = root.canonicalize().map_err(|e| e.to_string())?;
    let root = canonical.as_path();
    let parent = path.parent().ok_or("Choose a local module.")?;
    let project = if path.starts_with(root) { root } else { parent };
    let relative = path.strip_prefix(project).map_err(|e| e.to_string())?;
    for symbol in symbols.iter_mut() {
        symbol.path = relative.to_owned();
    }
    let file = project.join("hug.layout.toml");
    let settings = match fs::symlink_metadata(&file) {
        Ok(meta) if meta.is_file() && meta.len() <= 65536 => {
            fs::read_to_string(&file).map_err(|e| e.to_string())?
        }
        Ok(_) => return Err("Use a regular hug.layout.toml of at most 64 KiB.".into()),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => String::new(),
        Err(e) => return Err(e.to_string()),
    };
    let module = relative
        .to_str()
        .ok_or("Use a UTF-8 module name.")?
        .replace(std::path::MAIN_SEPARATOR, "/");
    let (model, origins) =
        adaptive::settings::resolve_model(adaptive::project(symbols), &settings, &module, true)?;
    if explain && symbols.len() > 1 {
        for entry in &model.entries {
            if let Some(reason) = &entry.reason {
                eprintln!("{}: {reason}", entry.name);
            }
        }
    }
    let sections = adaptive::sections(&model, &origins.organization);
    if sections.is_empty() && !origins.organization.hidden.is_empty() {
        return Err(
            "All tools are hidden. Restore a tool in hug studio or edit hug.layout.toml.".into(),
        );
    }
    Ok(ToolLayout {
        layout: model.layout,
        sections,
        reason: origins.layout_reason,
    })
}
