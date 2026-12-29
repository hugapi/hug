//! Route directory launches before file and library selection.
use super::{catalog, interpreter, launch, reload, PROTOCOL_TAG};
use std::{path::Path, process::Command};

pub(super) fn dispatch(action: &str, words: &[String]) -> Option<Result<u8, String>> {
    if !matches!(
        action,
        "list" | "inspect" | "serve" | "dev" | "run" | "ui" | "web" | "tui" | "mcp" | "docs"
    ) {
        return None;
    }
    let mut args = words.iter();
    let target = loop {
        let word = args.next()?;
        match word.as_str() {
            "--depth" | "--exclude" | "--tool" => {
                args.next()?;
            }
            "--preview" | "--explicit" | "--json" | "--discovery" | "--no-open" | "--watch"
            | "--no-recursive" => {}
            s if s.starts_with("--exclude=") || s.starts_with("--depth=") => {}
            s if s.starts_with('-') => return None,
            s => break Path::new(s),
        }
    };
    if !target.is_dir() {
        return None;
    }
    if action == "inspect"
        && words
            .iter()
            .any(|w| matches!(w.as_str(), "--types" | "--data" | "--against"))
    {
        return None;
    }
    // Preserve bare function dispatch. An explicit path always selects the directory.
    if matches!(
        action,
        "run" | "inspect" | "serve" | "docs" | "ui" | "web" | "tui"
    ) && target.file_name() == Some(target.as_os_str())
    {
        let name = target.to_str()?;
        if hug_source::library::public_identifier(name) {
            match hug_source::has_bare_function(Path::new("."), name) {
                Ok(true) => return None,
                Err(error) => return Some(Err(error)),
                Ok(false) => {}
            }
        }
    }
    if matches!(action, "ui" | "web")
        && words.iter().any(|w| {
            matches!(
                w.as_str(),
                "--web" | "--native" | "--html" | "--flutter" | "--project-browser"
            )
        })
    {
        return None;
    }
    if action == "ui" && words.iter().any(|w| w == "--no-open") {
        // Legacy semantic form host, separate from native Flutter.
        return None;
    }
    if matches!(action, "list" | "inspect") && words.iter().all(|w| w == "--json" || w == ".") {
        return None;
    }
    if target.is_symlink() {
        return Some(Err("Select a directory without symbolic links.".into()));
    }
    if action == "docs" && !words.iter().any(|w| w == "--preview") {
        if words.iter().any(|w| {
            matches!(
                w.as_str(),
                "--exclude" | "--depth" | "--explicit" | "--no-recursive"
            ) || w.starts_with("--exclude=")
                || w.starts_with("--depth=")
        }) {
            let mut rest = words.to_vec();
            rest.remove(words.len() - args.len() - 1);
            return Some(super::preview::run(Some(target), rest.into_iter()));
        }
        return None;
    }
    let options: Vec<_> = args.take_while(|s| s.starts_with('-')).collect();
    let watch = action == "dev" || action == "serve" && words.iter().any(|w| w == "--watch");
    let preview = words.iter().any(|w| w == "--preview")
        && (action != "run"
            || options.iter().any(|w| *w == "--preview")
            || words[0] == "--preview");
    Some((|| {
        let python = if matches!(action, "inspect" | "list" | "docs") || preview {
            super::catalog_python()?
        } else {
            interpreter()?
        };
        if matches!(action, "ui" | "web")
            && !preview
            && !python.is_file()
            && hug_source::project::discover(target, &[], None)?
                .modules
                .is_empty()
        {
            return Err(super::EMPTY_PROJECT.into());
        }
        let make = || {
            let mut cmd = if matches!(action, "inspect" | "list" | "docs") || preview {
                catalog(&python, "hug._project")
            } else {
                let mut cmd = Command::new(&python);
                cmd.args(["-I", "-B", "-m", "hug._project"]);
                cmd
            };
            cmd.env_remove("HUG_INTERNAL_PORT")
                .args([PROTOCOL_TAG, action])
                .args(words);
            Ok(cmd)
        };
        if watch && !preview {
            let (filters, _) = Filters::parse(words)?;
            reload::supervise(
                &target.canonicalize().map_err(|e| e.to_string())?,
                &filters,
                make,
            )
        } else {
            launch(make()?, std::iter::empty())
        }
    })())
}

pub(super) fn commands(
    root: &Path,
    prefix: &[String],
) -> Option<std::collections::BTreeSet<String>> {
    let output = catalog(&super::catalog_python().ok()?, "hug._project")
        .args([PROTOCOL_TAG, "completion"])
        .arg(root)
        .output()
        .ok()?;
    if !output.status.success() {
        return None;
    }
    let paths: Vec<Vec<String>> = serde_json::from_slice(&output.stdout).ok()?;
    Some(
        paths
            .into_iter()
            .filter_map(|words| words.strip_prefix(prefix)?.first().cloned())
            .collect(),
    )
}

#[derive(Clone, Default)]
pub(crate) struct Filters {
    pub exclude: Vec<String>,
    pub depth: Option<usize>,
    pub explicit: bool,
}
impl Filters {
    pub fn parse(words: &[String]) -> Result<(Self, Vec<String>), String> {
        let mut filters = Self::default();
        let mut rest = Vec::new();
        let mut words = words.iter();
        while let Some(word) = words.next() {
            match word.as_str() {
                s if s.starts_with("--exclude=") => {
                    filters.exclude.push(s["--exclude=".len()..].to_owned())
                }
                s if s.starts_with("--depth=") => {
                    filters.depth = Some(
                        s["--depth=".len()..]
                            .parse()
                            .map_err(|_| "Expected a non-negative depth")?,
                    )
                }
                "--exclude" => filters
                    .exclude
                    .push(words.next().ok_or("Expected an exclusion pattern")?.clone()),
                "--depth" => {
                    filters.depth = Some(
                        words
                            .next()
                            .and_then(|s| s.parse().ok())
                            .ok_or("Expected a non-negative depth")?,
                    )
                }
                "--no-recursive" => filters.depth = Some(0),
                "--explicit" => filters.explicit = true,
                _ => rest.push(word.clone()),
            }
        }
        Ok((filters, rest))
    }
}
