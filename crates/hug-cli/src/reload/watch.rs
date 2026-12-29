//! A bounded graph of local import candidates. Missing files matter too:
//! creating one can repair a broken import or change module resolution.
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    io::{ErrorKind, Read},
    path::{Path, PathBuf},
    sync::Arc,
};

const MAX_PATHS: usize = 1024;
const MAX_BYTES: usize = 16 * 1024 * 1024;

#[derive(PartialEq, Eq)]
struct Stamp {
    len: u64,
    modified: Option<std::time::SystemTime>,
    #[cfg(windows)]
    created: Option<std::time::SystemTime>,
    #[cfg(unix)]
    identity: (u64, u64, i64, i64),
}

impl Stamp {
    fn of(info: &fs::Metadata) -> Self {
        #[cfg(unix)]
        use std::os::unix::fs::MetadataExt;
        Self {
            len: info.len(),
            modified: info.modified().ok(),
            #[cfg(windows)]
            created: info.created().ok(),
            #[cfg(unix)]
            identity: (info.dev(), info.ino(), info.ctime(), info.ctime_nsec()),
        }
    }
}

pub(super) struct Graph {
    stamps: BTreeMap<PathBuf, Option<Stamp>>,
    root: PathBuf,
    files: BTreeMap<PathBuf, Option<Vec<u8>>>,
}

impl PartialEq for Graph {
    fn eq(&self, other: &Self) -> bool {
        // Touching a file without changing the bytes requires no restart.
        self.root == other.root && self.files == other.files
    }
}

impl Eq for Graph {}

impl Graph {
    pub(super) fn unchanged(&self, entry: &Path) -> bool {
        // Equal-length atomic saves can preserve timestamps on Windows.
        // Without a Unix inode, verify small entry files on every tick.
        #[cfg(windows)]
        if let Ok(name) = entry.strip_prefix(&self.root) {
            if let Some(Some(bytes)) = self.files.get(name) {
                if bytes.len() <= 128 * 1024
                    && !matches!(read(&self.root, name, bytes.len(), &mut None), Ok(Some(data)) if data == *bytes)
                {
                    return false;
                }
            }
        }
        (self.root == entry || self.root == import_root(entry).unwrap_or(Path::new("")))
            && self.stamps.iter().all(|(name, stamp)| {
                match fs::symlink_metadata(self.root.join(name)) {
                    Ok(info) => {
                        (info.is_file() || self.root == entry && info.is_dir())
                            && stamp.as_ref() == Some(&Stamp::of(&info))
                    }
                    Err(e) => {
                        stamp.is_none()
                            && matches!(e.kind(), ErrorKind::NotFound | ErrorKind::NotADirectory)
                    }
                }
            })
    }
}

pub(super) type Snapshot = Result<Arc<Graph>, String>;

/// hug studio stages a single or grouped save beside the entry file. Inspect names
/// only, never open a manifest or attempt recovery on the user's behalf.
pub(super) fn check_recovery(entry: &Path) -> Result<(), String> {
    let directory = if entry.is_dir() {
        entry
    } else {
        entry.parent().ok_or("Expected an application file")?
    };
    let entries = fs::read_dir(directory).map_err(|e| {
        format!(
            "Cannot check {} for pending saves: {e}",
            directory.display()
        )
    })?;
    for item in entries {
        let item = item.map_err(|e| format!("Cannot check directory for pending saves: {e}"))?;
        let name = item.file_name();
        let Some((id, suffix)) = name
            .to_str()
            .and_then(|name| name.strip_prefix(".guibuilder-")?.split_once('.'))
        else {
            continue;
        };
        if id.len() != 32
            || !id.bytes().all(|b| b.is_ascii_hexdigit())
            || !matches!(suffix, "tmp" | "recovery")
        {
            continue;
        }
        let kind = match item.file_type() {
            Ok(kind) => kind,
            // An atomic single-file save may have just finished.
            Err(error) if error.kind() == ErrorKind::NotFound => continue,
            Err(error) => return Err(format!("Cannot check pending save: {error}")),
        };
        if (suffix == "recovery" && kind.is_dir()) || (suffix == "tmp" && kind.is_file()) {
            return Err(format!(
                "Pending hug studio save in {}. Wait for completion or review recovery before restarting.",
                item.path().display()
            ));
        }
    }
    Ok(())
}

fn read(
    root: &Path,
    relative: &Path,
    remaining: usize,
    stamp: &mut Option<Stamp>,
) -> Result<Option<Vec<u8>>, String> {
    let mut path = root.to_owned();
    for part in relative {
        path.push(part);
        let info = match fs::symlink_metadata(&path) {
            Err(e) if matches!(e.kind(), ErrorKind::NotFound | ErrorKind::NotADirectory) => {
                return Ok(None)
            }
            Err(e) => return Err(format!("{}: {e}", path.display())),
            Ok(info) => info,
        };
        if info.is_symlink() {
            return Err(format!("Restore {} without symlinks.", path.display()));
        }
    }
    let diagnostic = |e| format!("{}: {e}", path.display());
    if !path.is_file() || path.canonicalize().map_err(diagnostic)? != path {
        return Err(format!(
            "Restore {} as a regular file without symlinks.",
            path.display()
        ));
    }
    let file = fs::File::open(&path).map_err(diagnostic)?;
    let info = file.metadata().map_err(diagnostic)?;
    *stamp = Some(Stamp::of(&info));
    let mut bytes = Vec::with_capacity(info.len().min(remaining as u64) as usize + 1);
    file.take(remaining as u64 + 1)
        .read_to_end(&mut bytes)
        .map_err(diagnostic)?;
    if bytes.len() > remaining {
        return Err(format!(
            "{}: hug dev watches up to 16 MiB of local Python source.",
            path.display()
        ));
    }
    Ok(Some(bytes))
}

fn import_root(path: &Path) -> Result<&Path, String> {
    // Mirror the project interpreter's package root in hug._worker._load.
    let mut root = path.parent().ok_or("Expected an application file")?;
    while root.join("__init__.py").is_file() {
        root = root
            .parent()
            .ok_or("Cannot resolve the application package root")?;
    }
    Ok(root)
}

#[cfg(test)]
fn snapshot(path: &Path, previous: Option<&Snapshot>) -> Snapshot {
    snapshot_with(path, &Default::default(), previous)
}

pub(super) fn snapshot_with(
    path: &Path,
    filters: &crate::project::Filters,
    previous: Option<&Snapshot>,
) -> Snapshot {
    if path.is_dir() {
        let project = hug_source::project::discover(path, &filters.exclude, filters.depth)?;
        let mut files = BTreeMap::new();
        let mut stamps = BTreeMap::new();
        let mut remaining = MAX_BYTES;
        for dir in project.directories {
            check_recovery(&dir)?;
            let meta = fs::symlink_metadata(&dir).map_err(|e| format!("{}: {e}", dir.display()))?;
            stamps.insert(
                dir.strip_prefix(path).unwrap().to_owned(),
                Some(Stamp::of(&meta)),
            );
        }
        let mut pending: BTreeSet<_> = project.modules.into_keys().collect();
        pending.extend(
            project
                .inputs
                .into_iter()
                .map(|p| p.strip_prefix(path).unwrap().to_owned()),
        );
        while let Some(name) = pending.pop_first() {
            let bytes = read(
                path,
                &name,
                remaining,
                stamps.entry(name.clone()).or_default(),
            )?;
            if let Some(data) = &bytes {
                remaining -= data.len();
                if name.extension().is_some_and(|e| e == "py") {
                    if let Ok(text) = std::str::from_utf8(data) {
                        let mut candidates = hug_source::local_imports(text, &name)?;
                        if name.parent() == Some(Path::new("")) {
                            candidates.extend(
                                hug_source::local_imports(text, &Path::new("package").join(&name))?
                                    .into_iter()
                                    .filter_map(|p| {
                                        p.strip_prefix("package").ok().map(Path::to_owned)
                                    }),
                            );
                        }
                        if path.join("src").is_dir() && !path.join("src").is_symlink() {
                            candidates.extend(
                                candidates
                                    .clone()
                                    .into_iter()
                                    .filter(|p| !p.starts_with("src"))
                                    .map(|p| Path::new("src").join(p)),
                            );
                        }
                        for candidate in candidates {
                            if candidate != name
                                && !files.contains_key(&candidate)
                                && !candidate
                                    .ancestors()
                                    .any(|part| path.join(part).is_symlink())
                            {
                                pending.insert(candidate);
                            }
                        }
                    }
                }
            }
            files.insert(name, bytes);
        }
        return Ok(Arc::new(Graph {
            root: path.into(),
            files,
            stamps,
        }));
    }
    let root = import_root(path)?;
    let mut stamps = BTreeMap::new();
    if let Some(Ok(last)) = previous {
        if last.root == root
            && last.files.iter().all(|(name, bytes)| {
                let mut stamp = None;
                let equal = read(root, name, bytes.as_ref().map_or(0, Vec::len), &mut stamp)
                    .is_ok_and(|current| current == *bytes);
                stamps.insert(name.clone(), stamp);
                equal
            })
        {
            if stamps == last.stamps {
                return Ok(last.clone());
            }
            return Ok(Arc::new(Graph {
                root: root.to_owned(),
                stamps,
                files: last.files.clone(),
            }));
        }
        stamps.clear();
    }
    let entry = path.strip_prefix(root).map_err(|e| e.to_string())?;
    let mut pending = BTreeSet::from([entry.to_path_buf()]);
    for parent in entry
        .ancestors()
        .skip(1)
        .filter(|p| !p.as_os_str().is_empty())
    {
        pending.insert(parent.join("__init__.py"));
    }
    let mut files = BTreeMap::new();
    let mut remaining = MAX_BYTES;
    while let Some(name) = pending.pop_first() {
        let bytes = read(
            root,
            &name,
            remaining,
            stamps.entry(name.clone()).or_default(),
        )?;
        if let Some(source) = &bytes {
            remaining -= source.len();
            if let Ok(text) = std::str::from_utf8(source) {
                for candidate in hug_source::local_imports(text, &name)? {
                    if candidate != name && !files.contains_key(&candidate) {
                        pending.insert(candidate);
                    }
                    if files.len() + pending.len() + 1 > MAX_PATHS {
                        return Err("hug dev watches up to 1024 local Python paths. Use a smaller entry module.".into());
                    }
                }
            }
        } else if name == entry {
            return Err(format!(
                "Restore missing application file {}.",
                path.display()
            ));
        }
        files.insert(name, bytes);
    }
    Ok(Arc::new(Graph {
        root: root.to_owned(),
        stamps,
        files,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn idle_project_uses_stamps_and_detects_new_nested_modules() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let nested = root.join("billing");
        fs::create_dir(&nested).unwrap();
        let graph = snapshot(&root, None).unwrap();
        assert!(graph.unchanged(&root));
        fs::write(nested.join("invoices.py"), "def create():pass").unwrap();
        assert!(!graph.unchanged(&root));
        let graph = snapshot(&root, None).unwrap();
        assert!(graph.unchanged(&root));
        fs::write(nested.join(".hugignore"), "invoices.py").unwrap();
        assert!(!graph.unchanged(&root));
    }

    #[test]
    fn reuse_an_unchanged_cycle_and_replace_a_removed_branch() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let path = root.join("app.py");
        fs::write(&path, "import rates").unwrap();
        fs::write(root.join("rates.py"), "import app").unwrap();
        let first = snapshot(&path, None);
        let second = snapshot(&path, Some(&first)).unwrap();
        assert!(Arc::ptr_eq(first.as_ref().unwrap(), &second));
        fs::write(&path, "import prices").unwrap();
        let changed = snapshot(&path, Some(&first));
        let files = &changed.as_ref().unwrap().files;
        assert!(!files.contains_key(Path::new("rates.py")));
        assert!(files[Path::new("prices.py")].is_none());
        fs::write(root.join("prices.py"), "").unwrap();
        let repaired = snapshot(&path, Some(&changed)).unwrap();
        assert_eq!(repaired.files[Path::new("prices.py")], Some(vec![]));
    }

    #[test]
    fn bound_the_entire_graph_even_when_individual_modules_are_small() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let path = root.join("app.py");
        fs::write(&path, "import one, two").unwrap();
        for name in ["one", "two"] {
            let imports = (0..300)
                .map(|n| format!("import {name}{n}\n"))
                .collect::<String>();
            fs::write(root.join(format!("{name}.py")), imports).unwrap();
        }
        assert!(snapshot(&path, None).err().unwrap().contains("1024"));
    }
}
