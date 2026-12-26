//! One filesystem level at a time. We never inspect extension binaries.
use super::Module;
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

pub fn public(name: &str) -> bool {
    name.starts_with(|c: char| c.is_ascii_alphabetic())
        && name.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
}

pub(super) fn validate(module: &str) -> Result<(), String> {
    if module.len() > 1024 || module.split('.').count() > 32 || !module.split('.').all(public) {
        Err("Choose a public dotted Python name under this library root.".into())
    } else {
        Ok(())
    }
}

#[derive(Clone, Default)]
pub(crate) struct Files {
    pub directory: Option<PathBuf>,
    pub parents: Vec<(String, PathBuf)>,
    pub source: Option<PathBuf>,
    pub stub: Option<PathBuf>,
    pub compiled: Option<PathBuf>,
    ambiguous: bool,
}

impl Files {
    pub fn describe(&self, name: String) -> Module {
        let kind = if self.ambiguous {
            "ambiguous"
        } else if self.directory.is_some() {
            if self.source.is_some() || self.stub.is_some() {
                "package"
            } else {
                "namespace"
            }
        } else if self.compiled.is_some() {
            "compiled"
        } else if self.source.is_some() {
            "source"
        } else {
            "stub"
        };
        Module {
            name,
            kind,
            stub: self.stub.is_some(),
        }
    }

    pub fn select(root: &Path, module: &str) -> Result<Self, String> {
        Self::select_in(root, module, false)
    }

    pub(crate) fn select_in(root: &Path, module: &str, project: bool) -> Result<Self, String> {
        let mut files = Self {
            directory: Some(root.into()),
            ..Self::default()
        };
        if !module.is_empty() {
            validate(module)?;
            let mut parents = vec![];
            let mut prefix = String::new();
            for name in module.split('.') {
                if let Some(source) = files.source.take() {
                    parents.push((prefix.clone(), source));
                }
                if !prefix.is_empty() {
                    prefix.push('.');
                }
                prefix.push_str(name);
                files = files
                    .list(Some(name), project)?
                    .remove(name)
                    .ok_or("No such public module under this library root.")?;
                if files.ambiguous {
                    return Err("Several files could provide this module. Select a single unambiguous root.".into());
                }
            }
            files.parents = parents;
        }
        Ok(files)
    }

    pub fn list(
        &self,
        only: Option<&str>,
        project: bool,
    ) -> Result<BTreeMap<String, Self>, String> {
        let mut excluded = std::collections::BTreeSet::new();
        let mut entries = BTreeMap::<String, Self>::new();
        let Some(directory) = &self.directory else {
            return Ok(entries);
        };
        if !ordinary(directory, true) {
            return Err("Select an ordinary library directory without links.".into());
        }
        let listing =
            fs::read_dir(directory).map_err(|_| "Could not list this library directory.")?;
        for (i, item) in listing.enumerate() {
            if i >= 32_768 {
                return Err("Too many entries. Choose a smaller library directory.".into());
            }
            let item = item.map_err(|_| "Could not read a library entry.")?;
            let Ok(filename) = item.file_name().into_string() else {
                continue;
            };
            if only.is_some_and(|name| filename.split('.').next() != Some(name)) {
                continue;
            }
            let path = item.path();
            if public(&filename) && ordinary(&path, true) {
                if project
                    && (matches!(filename.as_str(), "build" | "dist" | "node_modules")
                        || !matches!(path.join("pyvenv.cfg").symlink_metadata(), Err(e) if e.kind() == std::io::ErrorKind::NotFound))
                {
                    // Do not fall back to an adjacent same-named module when
                    // Python could choose the excluded package instead.
                    excluded.insert(filename);
                    continue;
                }
                entries.entry(filename).or_default().directory = Some(path);
            } else if let Some((name, suffix)) = filename.split_once('.') {
                if !public(name) || !ordinary(&path, false) {
                    continue;
                }
                let slot = match suffix {
                    "py" => &mut entries.entry(name.into()).or_default().source,
                    "pyi" => &mut entries.entry(name.into()).or_default().stub,
                    "so" | "pyd" => &mut entries.entry(name.into()).or_default().compiled,
                    s if (s.starts_with("cpython-")
                        || s.starts_with("abi3.")
                        || s.starts_with("cp3"))
                        && (s.ends_with(".so") || s.ends_with(".pyd")) =>
                    {
                        &mut entries.entry(name.into()).or_default().compiled
                    }
                    _ => continue,
                };
                if slot.replace(path).is_some() {
                    entries.get_mut(name).unwrap().ambiguous = true;
                }
            }
        }
        for name in excluded {
            entries.remove(&name);
        }
        for files in entries.values_mut() {
            if let Some(dir) = &files.directory {
                let source = dir.join("__init__.py");
                let stub = dir.join("__init__.pyi");
                // A linked initializer must not look like an empty namespace.
                if source.symlink_metadata().is_ok() && !ordinary(&source, false) {
                    files.ambiguous = true;
                }
                let source = ordinary(&source, false).then_some(source);
                let stub = ordinary(&stub, false).then_some(stub);
                if source.is_some() || stub.is_some() {
                    files.ambiguous |=
                        files.source.is_some() || files.stub.is_some() || files.compiled.is_some();
                    files.source = source;
                    files.stub = stub;
                } else if files.source.is_some() || files.stub.is_some() || files.compiled.is_some()
                {
                    files.directory = None;
                }
            }
            files.ambiguous |= files.source.is_some() && files.compiled.is_some();
        }
        Ok(entries)
    }
}

fn ordinary(path: &Path, directory: bool) -> bool {
    let Ok(info) = fs::symlink_metadata(path) else {
        return false;
    };
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if info.file_attributes() & 0x400 != 0 {
            return false;
        }
    }
    if directory {
        info.is_dir()
    } else {
        info.is_file()
    }
}
