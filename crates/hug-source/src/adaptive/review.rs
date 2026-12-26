//! A source freshness hint for an explicit local launch. Recompute at launch
//! and compare with the reviewed revision. This cannot authenticate a module,
//! pin external imports or lock the filesystem while Python imports it.
use super::roots::directory;
use crate::library::{review::fingerprint, Files};
use std::fs;
use std::io::{ErrorKind, Read};
use std::path::{Path, PathBuf};

const SOURCE: u64 = 2 * 1024 * 1024;
const SETTINGS: u64 = 64 * 1024;
const CHANGED: &str = "A project file changed or is unavailable. Refresh the project.";
const SELECT: &str = "Select an ordinary public Python module under the project root.";

#[derive(Clone, Debug)]
pub struct ReviewedModule {
    pub path: PathBuf,
    pub module: String,
    pub revision: String,
}

fn present(path: &Path) -> Result<Option<fs::Metadata>, String> {
    match path.symlink_metadata() {
        Ok(meta) if crate::reparse_point(&meta) => Err(SELECT.into()),
        Ok(meta) => Ok(Some(meta)),
        Err(err) if err.kind() == ErrorKind::NotFound => Ok(None),
        Err(_) => Err(CHANGED.into()),
    }
}

// Include absence so that creating even an empty package initializer
// invalidates an earlier review of a namespace module.
fn digest(path: &Path, limit: u64, required: bool) -> Result<String, String> {
    let Some(meta) = present(path)? else {
        return if required {
            Err(CHANGED.into())
        } else {
            Ok("absent".into())
        };
    };
    if !meta.is_file() {
        return Err(SELECT.into());
    }
    if meta.len() > limit {
        return Err(format!(
            "Project file exceeds the {} KiB review limit.",
            limit / 1024
        ));
    }
    let mut bytes = Vec::new();
    fs::File::open(path)
        .and_then(|f| f.take(limit + 1).read_to_end(&mut bytes))
        .map_err(|_| CHANGED)?;
    let after = present(path)?.ok_or(CHANGED)?;
    if bytes.len() as u64 != meta.len()
        || after.len() != meta.len()
        || meta.modified().ok() != after.modified().ok()
    {
        return Err(CHANGED.into());
    }
    Ok(fingerprint(&[&bytes]))
}

/// Match the browser's dotted public export path, including namespace
/// directories. A root initializer could move the worker's import base
/// outside the reviewed tree, so the user must select its parent instead.
pub fn review(root: &Path, module: &str) -> Result<ReviewedModule, String> {
    let root = directory(root)?;
    if present(&root.join("__init__.py"))?.is_some() {
        return Err("Select the parent of this package as the project root.".into());
    }
    let files = Files::select(&root, module)?;
    let path = files
        .source
        .filter(|_| files.directory.is_none())
        .ok_or(SELECT)?;
    // The catalog omits linked directories. Python's package loader can
    // prefer a same-named linked package over the selected .py file.
    present(&path.with_extension(""))?;
    let mut revision = fingerprint(&[
        b"hug-project-v1",
        root.as_os_str().as_encoded_bytes(),
        module.as_bytes(),
    ]);
    let mut parent = root.clone();
    if let Some((package, _)) = module.rsplit_once('.') {
        for part in package.split('.') {
            parent.push(part);
            if matches!(part, "node_modules" | "build" | "dist")
                || !present(&parent)?.is_some_and(|m| m.is_dir())
                || present(&parent.join("pyvenv.cfg"))?.is_some()
            {
                return Err(SELECT.into());
            }
            let init = digest(&parent.join("__init__.py"), SOURCE, false)?;
            revision = fingerprint(&[revision.as_bytes(), init.as_bytes()]);
        }
    }
    let revision = fingerprint(&[
        revision.as_bytes(),
        digest(&path, SOURCE, true)?.as_bytes(),
        digest(&path.with_extension("hug.toml"), SETTINGS, false)?.as_bytes(),
        digest(&root.join("hug.layout.toml"), SETTINGS, false)?.as_bytes(),
    ]);
    Ok(ReviewedModule {
        path,
        module: module.to_owned(),
        revision,
    })
}
