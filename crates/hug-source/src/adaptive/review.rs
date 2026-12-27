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

fn read(path: &Path, limit: u64) -> Result<Option<Vec<u8>>, String> {
    let Some(meta) = present(path)? else {
        return Ok(None);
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
    Ok(Some(bytes))
}

// Include absence so that creating even an empty package initializer
// invalidates an earlier review of a namespace module.
fn digest(path: &Path, limit: u64) -> Result<String, String> {
    Ok(read(path, limit)?.map_or_else(|| "absent".into(), |bytes| fingerprint(&[&bytes])))
}

// A page can import its actor provider and controls. Cover top-level local
// import candidates without executing Python or following arbitrary imports.
// A previously absent local file must also invalidate a prior receipt.
fn page_revision(base: &Path, path: &Path, text: &str, prior: &str) -> Result<String, String> {
    let mut revision = fingerprint(&[b"hug-project-page-v2", prior.as_bytes()]);
    let mut budget = 8 * 1024 * 1024;
    let relative = path.strip_prefix(base).map_err(|_| SELECT)?;
    'candidate: for local in crate::local_imports(text, relative)? {
        let mut parent = base.to_path_buf();
        for part in local.parent().ok_or(SELECT)?.iter() {
            parent.push(part);
            if !present(&parent)?.is_some_and(|m| m.is_dir()) {
                continue 'candidate;
            }
            if matches!(part.to_str(), Some("node_modules" | "build" | "dist"))
                || present(&parent.join("pyvenv.cfg"))?.is_some()
            {
                return Err(SELECT.into());
            }
        }
        let Some(bytes) = read(&base.join(&local), SOURCE.min(budget))? else {
            continue;
        };
        budget -= bytes.len() as u64;
        revision = fingerprint(&[
            revision.as_bytes(),
            local.as_os_str().as_encoded_bytes(),
            &bytes,
        ]);
    }
    Ok(revision)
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
    let mut base = root.clone();
    if let Some((package, _)) = module.rsplit_once('.') {
        for part in package.split('.') {
            parent.push(part);
            if matches!(part, "node_modules" | "build" | "dist")
                || !present(&parent)?.is_some_and(|m| m.is_dir())
                || present(&parent.join("pyvenv.cfg"))?.is_some()
            {
                return Err(SELECT.into());
            }
            let init = digest(&parent.join("__init__.py"), SOURCE)?;
            // Match _worker._load: a namespace directory becomes the search
            // base for its innermost regular package or standalone file.
            if init == "absent" {
                base.clone_from(&parent);
            }
            revision = fingerprint(&[revision.as_bytes(), init.as_bytes()]);
        }
    }
    let bytes = read(&path, SOURCE)?.ok_or(CHANGED)?;
    revision = fingerprint(&[
        revision.as_bytes(),
        fingerprint(&[&bytes]).as_bytes(),
        digest(&path.with_extension("hug.toml"), SETTINGS)?.as_bytes(),
        digest(&root.join("hug.layout.toml"), SETTINGS)?.as_bytes(),
    ]);
    let text = crate::source::decode(&path, bytes)?;
    if crate::has_page_declaration_from_text(&path, &text)? {
        revision = page_revision(&base, &path, &text, &revision)?;
    }
    Ok(ReviewedModule {
        path,
        module: module.to_owned(),
        revision,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn page() -> &'static str {
        "import hug\nfrom .accounts import identify as provider\n@hug.page('/', provide={'_actor': provider})\ndef desk(*, _actor): return hug.text(_actor)\n"
    }

    #[test]
    fn reviewed_page_tracks_local_authority_and_package_changes() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        let package = root.join("app");
        fs::create_dir(&package).unwrap();
        fs::write(package.join("__init__.py"), "").unwrap();
        fs::write(package.join("desk.py"), page()).unwrap();
        let version = || review(root, "app.desk").unwrap().revision;
        let missing = version();
        let provider = package.join("accounts.py");
        fs::write(&provider, "def identify(request): return 'member'").unwrap();
        let first = version();
        assert_ne!(missing, first);
        fs::write(&provider, "def identify(request): raise PermissionError").unwrap();
        let changed = version();
        assert_ne!(first, changed);
        fs::write(package.join("unrelated.py"), "raise AssertionError").unwrap();
        assert_eq!(changed, version());
        fs::write(package.join("__init__.py"), "# changed").unwrap();
        assert_ne!(changed, version());
    }

    #[test]
    fn namespace_file_tracks_its_own_import_base() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        let folder = root.join("examples");
        fs::create_dir(&folder).unwrap();
        fs::write(
            folder.join("desk.py"),
            page().replace(".accounts", "accounts"),
        )
        .unwrap();
        let version = || review(root, "examples.desk").unwrap().revision;
        let first = version();
        fs::write(
            folder.join("accounts.py"),
            "def identify(request): return 'member'",
        )
        .unwrap();
        assert_ne!(first, version());
    }

    #[test]
    fn ordinary_form_receipt_is_stable_but_page_rejects_an_old_receipt() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let path = root.join("app.py");
        for (source, is_page) in [("def greet(name: str): return name", false), (page(), true)] {
            fs::write(&path, source).unwrap();
            let old = fingerprint(&[
                b"hug-project-v1",
                root.as_os_str().as_encoded_bytes(),
                b"app",
            ]);
            let old = fingerprint(&[
                old.as_bytes(),
                fingerprint(&[source.as_bytes()]).as_bytes(),
                b"absent",
                b"absent",
            ]);
            assert_eq!(review(&root, "app").unwrap().revision != old, is_page);
        }
    }

    #[cfg(unix)]
    #[test]
    fn refuse_linked_provider_directory() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        fs::write(root.join("app.py"), page().replace(".accounts", "accounts")).unwrap();
        std::os::unix::fs::symlink(root, root.join("accounts")).unwrap();
        assert!(review(root, "app").is_err());
    }
}
