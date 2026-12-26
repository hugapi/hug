//! Decide whether a project needs navigation without parsing any Python.
use std::fs;
use std::ops::ControlFlow::{Break, Continue};
use std::path::{Path, PathBuf};

#[derive(Debug, Eq, PartialEq)]
pub enum Roots {
    Empty,
    Single(PathBuf),
    /// Two or more files, a package initializer, or any nested Python module.
    Multiple,
}

pub(super) fn directory(root: &Path) -> Result<PathBuf, String> {
    // Strip a trailing slash or /. before lstat so it cannot follow the link.
    let directory: PathBuf = root.components().collect();
    let metadata =
        fs::symlink_metadata(&directory).map_err(|e| format!("{}: {e}", root.display()))?;
    if !metadata.is_dir() || crate::reparse_point(&metadata) {
        return Err("Select a project directory without a symbolic link or junction.".into());
    }
    crate::absolute(root)
}

/// A single root module may be presented directly. Even a lone nested
/// module deserves explicit selection within its package or namespace.
/// Discovery is a snapshot, not permission to import a path after it changes.
pub fn roots(root: &Path) -> Result<Roots, String> {
    let root = directory(root)?;
    let mut result = Roots::Empty;
    crate::visit_files(&root, |path| {
        if result != Roots::Empty
            || path.parent() != Some(root.as_path())
            || path.file_name().is_some_and(|name| name == "__init__.py")
        {
            result = Roots::Multiple;
            Break(())
        } else {
            result = Roots::Single(path);
            Continue(())
        }
    })?;
    Ok(result)
}
