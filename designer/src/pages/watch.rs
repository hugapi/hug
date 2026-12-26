//! The editor keeps one bounded set of parsed import candidates. The snapshot
//! revision includes the canonical path, Python bytes and companion. Every
//! status check still verifies sibling contents, existence and ambiguity.
//! Save, preview and execution always take their own fresh snapshots.
use super::{local_name, Sources};
use crate::storage::Snapshot;
use std::path::{Path, PathBuf};

#[derive(Default)]
pub(crate) struct Watch {
    revision: String,
    imports: Vec<PathBuf>,
}

impl Watch {
    pub(crate) fn revision(&mut self, path: &Path, snapshot: &Snapshot) -> Result<String, String> {
        if self.revision != snapshot.revision() {
            let bytes = snapshot.source_bytes()?;
            self.imports = match std::str::from_utf8(&bytes) {
                Ok(source) => hug_source::local_imports(source, local_name(path)?)?,
                Err(_) => Vec::new(),
            };
            self.revision = snapshot.revision().to_owned();
        }
        Ok(Sources::with_imports(path, snapshot, &self.imports)?.revision)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cache_is_only_for_the_exact_module_and_never_hides_local_changes() {
        let tmp = tempfile::tempdir().unwrap();
        let dir = tmp.path().canonicalize().unwrap();
        let module = dir.join("app.py");
        let helper = dir.join("tasks.py");
        let folder = dir.join("tasks");
        let mut watch = Watch::default();
        let read = |watch: &mut Watch, path: &Path| {
            let snapshot = Snapshot::read(path).unwrap();
            let fresh = super::super::revision(path, &snapshot).unwrap();
            assert_eq!(watch.revision(path, &snapshot).unwrap(), fresh);
            fresh
        };

        std::fs::write(&module, "from tasks import save\n").unwrap();
        let absent = read(&mut watch, &module);
        let reused = watch.imports.as_ptr();
        assert_eq!(read(&mut watch, &module), absent);
        assert_eq!(watch.imports.as_ptr(), reused);

        std::fs::create_dir(&folder).unwrap();
        assert_ne!(read(&mut watch, &module), absent);
        std::fs::remove_dir(&folder).unwrap();
        assert_eq!(read(&mut watch, &module), absent);

        std::fs::write(&helper, "def save(n: int): return n\n").unwrap();
        let available = read(&mut watch, &module);
        assert_ne!(available, absent);
        std::fs::write(&helper, "def save(s: str): return s\n").unwrap();
        let edited = read(&mut watch, &module);
        assert_ne!(edited, available);
        std::fs::write(helper.with_extension("hug.toml"), "# presentation\n").unwrap();
        assert_ne!(read(&mut watch, &module), edited);
        assert_eq!(watch.imports.as_ptr(), reused);

        std::fs::write(&module, "from other import save\n").unwrap();
        let other = read(&mut watch, &module);
        std::fs::remove_file(&helper).unwrap();
        assert_eq!(read(&mut watch, &module), other);
        std::fs::write(dir.join("other.py"), "def save(): pass\n").unwrap();
        assert_ne!(read(&mut watch, &module), other);
    }
}
