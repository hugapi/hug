//! Standard CPython filesystem layouts. Search path hooks, zip imports and
//! .pth files are outside the evidence available without running Python.
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Clone, Debug)]
pub struct Root {
    pub kind: &'static str,
    pub path: PathBuf,
}

impl Root {
    /// Public origin category shared by catalog review, workers and editors.
    pub fn kind(&self) -> &'static str {
        match self.kind {
            "compiled" | "standard" => "stdlib",
            other => other,
        }
    }
}

const UNSUPPORTED: &str = "Cannot determine this Python's library directories without execution. Choose an ordinary CPython installation or virtual environment.";

fn version(text: &str) -> Option<&str> {
    let minor = text.strip_prefix("3.")?.split('.').next()?;
    if !(1..=2).contains(&minor.len()) || !minor.bytes().all(|c| c.is_ascii_digit()) {
        return None;
    }
    Some(&text[..minor.len() + 2])
}

fn add(roots: &mut Vec<Root>, kind: &'static str, path: PathBuf) {
    let Ok(path) = path.canonicalize() else {
        return;
    };
    if path.is_dir() && !roots.iter().any(|r| r.path == path) {
        roots.push(Root { kind, path });
    }
}

/// Give an explicit interpreter path, keeping the original venv spelling even
/// when bin/python is a link. No interpreter lookup, imports or subprocesses.
pub fn roots(python: &Path) -> Result<Vec<Root>, String> {
    let binary = python.canonicalize().map_err(|_| UNSUPPORTED)?;
    if !binary.is_file() {
        return Err(UNSUPPORTED.into());
    }
    let launcher = python.parent().ok_or(UNSUPPORTED)?;
    let mut base = binary.parent().ok_or(UNSUPPORTED)?.to_owned();
    let mut environment = None;
    let mut include_system = true;
    let mut configured = None;
    for prefix in [Some(launcher), launcher.parent()].into_iter().flatten() {
        let file = prefix.join("pyvenv.cfg");
        let meta = match file.symlink_metadata() {
            Ok(meta) => meta,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => continue,
            _ => return Err(UNSUPPORTED.into()),
        };
        if !meta.is_file() || meta.len() > 65536 {
            return Err(UNSUPPORTED.into());
        }
        let config = fs::read_to_string(file).map_err(|_| UNSUPPORTED)?;
        let setting = |key: &str| {
            config
                .lines()
                .filter_map(|line| line.split_once('='))
                .find(|(name, _)| name.trim().eq_ignore_ascii_case(key))
                .map(|(_, value)| value.trim())
        };
        base = PathBuf::from(setting("home").ok_or(UNSUPPORTED)?);
        if !base.is_absolute() {
            return Err(UNSUPPORTED.into());
        }
        configured = setting("version")
            .or_else(|| setting("version_info"))
            .and_then(version)
            .map(str::to_owned);
        include_system =
            setting("include-system-site-packages").is_some_and(|v| v.eq_ignore_ascii_case("true"));
        environment = Some(prefix);
        break;
    }
    let mut roots = vec![];
    let windows = base.join("Lib/os.py").is_file();
    let prefix = if windows {
        base.as_path()
    } else {
        base.parent().ok_or(UNSUPPORTED)?
    };
    let directories = if windows {
        vec![PathBuf::from("Lib")]
    } else {
        let executable = binary
            .file_name()
            .and_then(|s| s.to_str())
            .unwrap_or_default();
        let detected = executable
            .strip_prefix("python")
            .and_then(|s| version(s.trim_end_matches('t')));
        if detected.is_some() && configured.is_some() && configured.as_deref() != detected {
            return Err(UNSUPPORTED.into());
        }
        let version = detected.or(configured.as_deref()).ok_or(UNSUPPORTED)?;
        let suffix = if executable.ends_with('t') { "t" } else { "" };
        ["lib64", "lib"]
            .map(|lib| Path::new(lib).join(format!("python{version}{suffix}")))
            .to_vec()
    };
    for dir in &directories {
        let standard = prefix.join(dir);
        if standard.join("os.py").is_file() {
            add(&mut roots, "standard", standard.clone());
            add(
                &mut roots,
                "compiled",
                if windows {
                    prefix.join("DLLs")
                } else {
                    standard.join("lib-dynload")
                },
            );
        }
    }
    if roots.is_empty() {
        return Err(UNSUPPORTED.into());
    }
    for home in environment
        .into_iter()
        .chain(include_system.then_some(prefix))
    {
        for dir in &directories {
            add(
                &mut roots,
                "installed",
                home.join(dir).join("site-packages"),
            );
        }
    }
    if include_system
        && prefix == Path::new("/usr")
        && prefix.join("lib/python3/dist-packages").is_dir()
    {
        for dir in &directories {
            add(
                &mut roots,
                "installed",
                prefix.join("local").join(dir).join("dist-packages"),
            );
        }
        add(
            &mut roots,
            "installed",
            prefix.join("lib/python3/dist-packages"),
        );
    }
    Ok(roots)
}
