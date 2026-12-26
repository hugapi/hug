//! Local, trusted application launch. Discovery grants no HTTP routes.
use super::{source, worker, Path};
use std::fs;

pub(super) fn launch(
    root: &Path,
    target: &str,
    desktop: bool,
    no_open: bool,
) -> Result<Option<u8>, String> {
    let mut symbols = if target == "." {
        source::discover(root)?
    } else {
        source::discover_file(root, Path::new(target))?
    };
    let Some(first) = symbols.first() else {
        return Ok(None);
    };
    let path = first.path.clone();
    // Do not eagerly import a project tree. A module is the unit of trust.
    if symbols.iter().any(|s| s.path != path) {
        return Ok(None);
    }
    if source::has_page_declaration(&path)? {
        if target != "." {
            return Ok(None);
        }
        let metadata = source::script_metadata(&path)?;
        return worker(
            if desktop { "desktop" } else { "web-pages" },
            &path,
            "",
            metadata.as_ref(),
            no_open.then(|| "--no-open".into()).into_iter(),
        )
        .map(Some);
    }
    if symbols.len() < 2 || symbols.iter().any(|s| !s.authored_surfaces.is_empty()) {
        return Ok(None);
    }
    let parent = path.parent().ok_or("Choose a local module.")?;
    let project = if path.starts_with(root) { root } else { parent };
    let relative = path.strip_prefix(project).map_err(|e| e.to_string())?;
    for symbol in &mut symbols {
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
    let model = source::adaptive::settings::module_with_settings(&symbols, &settings, &module)?;
    let mut names = Vec::new();
    for entry in model.entries {
        if entry.eligible {
            names.push(entry.name)
        } else if let Some(reason) = entry.reason {
            eprintln!("{}: {reason}", entry.name)
        }
    }
    if names.len() < 2 {
        return Ok(None);
    }
    worker(
        if desktop {
            "adaptive-desktop"
        } else {
            "adaptive-web"
        },
        &path,
        &model.layout,
        symbols[0].script.as_ref(),
        names.into_iter().chain(no_open.then(|| "--no-open".into())),
    )
    .map(Some)
}
