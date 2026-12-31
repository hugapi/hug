//! One directory policy for the lazy selector, installed adapters and reload.
use ignore::gitignore::{Gitignore, GitignoreBuilder};
use serde::{Deserialize, Serialize};
use std::{
    collections::BTreeMap,
    fs,
    ops::ControlFlow,
    path::{Path, PathBuf},
};

#[derive(Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Rules {
    exclude: Vec<String>,
    stop: Vec<String>,
    max_depth: Option<usize>,
}

#[derive(Default, Serialize)]
pub struct Project {
    pub modules: BTreeMap<PathBuf, Vec<String>>,
    pub excluded: BTreeMap<PathBuf, String>,
    pub directories: Vec<PathBuf>,
    pub inputs: Vec<PathBuf>,
}

/// Map one reviewed declaration into the public namespace of its selected root.
/// The file policy supplies the declared label, including any group prefixes.
pub fn public_name(surface: &str, parts: &[String], label: &str, mode: &str) -> String {
    if surface == "serve" && mode != "inferred" {
        return label.to_owned();
    }
    let separator = match surface {
        "serve" => "/",
        "mcp" => "_",
        "run" => " ",
        _ => ".",
    };
    let leaf = if surface == "serve" {
        label.trim_start_matches('/')
    } else {
        label
    };
    let name = parts
        .iter()
        .map(String::as_str)
        .chain([leaf])
        .collect::<Vec<_>>()
        .join(separator);
    match surface {
        "serve" => format!("/{name}"),
        "mcp" => name.replace(|c: char| !c.is_ascii_alphanumeric(), "_"),
        _ => name,
    }
}

fn patterns(root: &Path, lines: &[String]) -> Result<Gitignore, String> {
    let mut builder = GitignoreBuilder::new(root);
    for line in lines {
        builder
            .add_line(None, line)
            .map_err(|e| format!("{}: {line}: {e}", root.display()))?;
    }
    builder.build().map_err(|e| e.to_string())
}

fn read(path: &Path) -> Result<Option<String>, String> {
    match path.symlink_metadata() {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Ok(info) if info.is_file() && !super::reparse_point(&info) => fs::read_to_string(path)
            .map(Some)
            .map_err(|e| format!("{}: {e}", path.display())),
        _ => Err(format!("Expected a regular file at {}", path.display())),
    }
}

pub fn discover(root: &Path, exclude: &[String], depth: Option<usize>) -> Result<Project, String> {
    walk(root, exclude, depth, false, |_| ControlFlow::Continue(()))
}

pub(crate) fn walk(
    root: &Path,
    exclude: &[String],
    depth: Option<usize>,
    count_private: bool,
    visit: impl FnMut(PathBuf) -> ControlFlow<()>,
) -> Result<Project, String> {
    walk_selected(root, exclude, depth, count_private, None, visit)
}

/// Apply the same directory policy without scanning siblings or importing anything.
pub fn check_file(root: &Path, path: &Path) -> Result<(), String> {
    let relative = path
        .strip_prefix(root)
        .map_err(|_| "Select a project file.")?;
    let project = walk_selected(root, &[], None, false, Some(path), |_| {
        ControlFlow::Break(())
    })?;
    if !project.modules.contains_key(relative) {
        return Err(format!(
            "Script excluded: {}",
            project
                .excluded
                .values()
                .next()
                .map_or("not a project file", String::as_str)
        ));
    }
    Ok(())
}

fn walk_selected(
    root: &Path,
    exclude: &[String],
    depth: Option<usize>,
    count_private: bool,
    selected: Option<&Path>,
    mut visit: impl FnMut(PathBuf) -> ControlFlow<()>,
) -> Result<Project, String> {
    let mut project = Project::default();
    let config = root.join("pyproject.toml");
    let rules: Rules = if let Some(text) = read(&config)? {
        project.inputs.push(config);
        let doc: toml::Value = toml::from_str(&text).map_err(|e| format!("pyproject.toml: {e}"))?;
        match doc
            .get("tool")
            .and_then(|v| v.get("hug"))
            .and_then(|v| v.get("discovery"))
        {
            Some(v) => v
                .clone()
                .try_into()
                .map_err(|e| format!("tool.hug.discovery: {e}"))?,
            None => Rules::default(),
        }
    } else {
        Rules::default()
    };
    let limit = depth.or(rules.max_depth).unwrap_or(usize::MAX);
    let masks = [
        ("command line", patterns(root, exclude)?),
        ("pyproject.toml exclude", patterns(root, &rules.exclude)?),
    ];
    let stop = patterns(root, &rules.stop)?;
    let mut pending = vec![(root.to_owned(), 0, None::<String>, Vec::new())];
    while let Some((dir, level, boundary, mut ignores)) = pending.pop() {
        project.directories.push(dir.clone());
        let ignore = dir.join(".hugignore");
        if let Some(text) = read(&ignore)? {
            project.inputs.push(ignore.clone());
            ignores.push((
                ignore.strip_prefix(root).unwrap().to_owned(),
                patterns(&dir, &text.lines().map(String::from).collect::<Vec<_>>())?,
            ));
        }
        let mut entries = if let Some(file) = selected {
            vec![dir.join(
                file.strip_prefix(&dir)
                    .unwrap()
                    .components()
                    .next()
                    .ok_or("Select a file.")?,
            )]
        } else {
            fs::read_dir(&dir)
                .and_then(|it| {
                    it.map(|entry| entry.map(|e| e.path()))
                        .collect::<Result<Vec<_>, _>>()
                })
                .map_err(|e| format!("{}: {e}", dir.display()))?
        };
        entries.sort();
        for path in entries {
            let rel = path.strip_prefix(root).unwrap();
            let info = path
                .symlink_metadata()
                .map_err(|e| format!("{}: {e}", path.display()))?;
            let folder = info.is_dir();
            let name = path.file_name().unwrap().to_string_lossy();
            if !folder
                && !super::reparse_point(&info)
                && (!info.is_file() || !name.ends_with(".py"))
            {
                continue;
            }
            let reason = if super::reparse_point(&info) {
                Some("link".into())
            } else if name.starts_with('.')
                || name.starts_with('_') && (folder || !count_private && name != "__init__.py")
                || matches!(
                    name.as_ref(),
                    "tests"
                        | "test"
                        | "venv"
                        | "env"
                        | "node_modules"
                        | "target"
                        | "build"
                        | "dist"
                        | "cache"
                        | "conftest.py"
                        | "test.py"
                )
                || !folder && (name.starts_with("test_") || name.ends_with("_test.py"))
                || folder && path.join("pyvenv.cfg").symlink_metadata().is_ok()
            {
                Some("built-in exclusion".into())
            } else if folder && level >= limit {
                Some(format!("depth {limit}"))
            } else if folder && boundary.is_some() {
                boundary.clone()
            } else if let Some((label, g)) = masks.iter().find_map(|(label, m)| {
                m.matched(&path, folder).is_ignore().then(|| {
                    (
                        *label,
                        m.matched(&path, folder)
                            .inner()
                            .unwrap()
                            .original()
                            .to_owned(),
                    )
                })
            }) {
                Some(format!("{label}: {g}"))
            } else {
                ignores
                    .iter()
                    .rev()
                    .find_map(|(file, m)| {
                        m.matched(&path, folder).inner().map(|g| {
                            (!g.is_whitelist())
                                .then(|| format!("{}: {}", file.display(), g.original()))
                        })
                    })
                    .flatten()
            };
            if let Some(reason) = reason {
                project.excluded.insert(rel.into(), reason);
                continue;
            }
            if folder {
                let prune = stop
                    .matched(&path, true)
                    .inner()
                    .filter(|g| !g.is_whitelist())
                    .map(|g| format!("stop: {}", g.original()));
                pending.push((path, level + 1, prune, ignores.clone()));
            } else {
                let mut parts: Vec<_> = rel
                    .with_extension("")
                    .iter()
                    .map(|p| p.to_string_lossy().into_owned())
                    .collect();
                if parts.len() > 1 && parts[0] == "src" {
                    parts.remove(0);
                }
                if name == "__init__.py" {
                    parts.pop();
                }
                project.modules.insert(rel.into(), parts);
                if visit(path).is_break() {
                    return Ok(project);
                }
            }
        }
    }
    Ok(project)
}
