//! Import spelling and workspace collisions for a proposed library binding.
use crate::{identifier, Workspace};

/// Check the module in the proposed import, including a package that re-exports
/// the selected function. The defining function's origin may be different.
///
/// Supply all project-relative file names, including native and bytecode
/// files. Values are ignored. The entry may already exist for an insertion.
/// This snapshot cannot prove an installed origin, account for import hooks,
/// symlinks or later edits, or establish that importing the module is safe.
/// Recheck the reviewed selection in the chosen interpreter before use.
pub fn check_library_import(
    files: &Workspace,
    path: &str,
    module: &str,
    kind: &str,
) -> Result<(), String> {
    let entry = path
        .strip_suffix(".py")
        .filter(|name| identifier(name))
        .ok_or("Choose a public top-level entry such as app.py.")?;
    if !matches!(kind, "project" | "installed" | "stdlib")
        || module.len() > 1024
        || module.split('.').count() >= 32
        || !module.split('.').all(identifier)
    {
        return Err("Choose a public Python module from the reviewed library.".into());
    }
    let root = module.split('.').next().unwrap();
    let reserved = |name| hug_source::ambiguous_module(&Workspace::new(), name);
    if root.eq_ignore_ascii_case(entry) || reserved(entry) {
        return Err(
            "Choose a distinct entry name that cannot shadow the library or worker.".into(),
        );
    }
    if kind == "project" && reserved(root) {
        return Err(
            "Rename the project module. Python or Hug may already have loaded that name.".into(),
        );
    }
    let mut paths = Vec::with_capacity(files.len());
    for key in files.keys() {
        let key = key.replace('\\', "/");
        if key.split('/').any(|part| matches!(part, "" | "." | "..")) {
            return Err("Supply normalized project-relative file names for import checks.".into());
        }
        paths.push(key);
    }
    if !matches!(
        provider(&paths, "", entry),
        Provider::Absent | Provider::Source
    ) {
        return Err("Choose a distinct entry name to avoid a workspace import conflict.".into());
    }
    if kind != "project" {
        return if provider(&paths, "", root) == Provider::Absent {
            Ok(())
        } else {
            Err("A project module or directory could shadow this library. Rename it before importing.".into())
        };
    }
    let mut prefix = String::new();
    let mut parts = module.split('.').peekable();
    while let Some(name) = parts.next() {
        match provider(&paths, &prefix, name) {
            Provider::Package => {
                prefix.push_str(name);
                prefix.push('/');
            }
            Provider::Source if parts.peek().is_none() => return Ok(()),
            _ => {
                return Err(
                    "Select one unambiguous project source with __init__.py in each package."
                        .into(),
                )
            }
        }
    }
    Ok(())
}

#[derive(PartialEq)]
enum Provider {
    Absent,
    Source,
    Package,
    Conflict,
}

fn provider(paths: &[String], prefix: &str, name: &str) -> Provider {
    let mut source = false;
    let mut package = false;
    let mut tree = false;
    let mut stub = false;
    for path in paths.iter().filter_map(|path| path.strip_prefix(prefix)) {
        let (file, base, found) = match path.split_once('/') {
            Some((dir, file)) if dir.eq_ignore_ascii_case(name) => {
                if dir != name {
                    return Provider::Conflict;
                }
                tree = true;
                if file.contains('/') {
                    continue;
                }
                (file, "__init__", &mut package)
            }
            Some(_) => continue,
            None => (path, name, &mut source),
        };
        let Some((stem, suffix)) = file.split_once('.') else {
            continue;
        };
        if !stem.eq_ignore_ascii_case(base) {
            continue;
        }
        let ext = suffix.rsplit('.').next().unwrap();
        if ["so", "pyd", "pyc"]
            .iter()
            .any(|s| ext.eq_ignore_ascii_case(s))
        {
            return Provider::Conflict;
        }
        if suffix.eq_ignore_ascii_case("py") {
            if *found || stem != base || suffix != "py" {
                return Provider::Conflict;
            }
            *found = true;
        } else if suffix.eq_ignore_ascii_case("pyi") && !path.contains('/') {
            stub = true;
        }
    }
    match (source, tree, package, stub) {
        (true, false, _, _) => Provider::Source,
        (false, true, true, false) => Provider::Package,
        (false, false, false, false) => Provider::Absent,
        _ => Provider::Conflict,
    }
}
