//! Optional restart history for one generated Python module. A receipt is
//! a hint for a new reviewed proposal. It cannot commit, run or restore code.

use crate::transaction::Transaction;
use serde::{de::DeserializeOwned, Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::path::Path;

const LIMIT: usize = 64 * 1024;
const INVALID: &str =
    "History is incomplete or unreadable. Inspect private history or explicitly forget it.";
const PRIVATE: &str = "Use a private, owner-only history directory outside the project.";
const STALE: &str = "The page, project or dependencies changed. Review the current code instead.";
const LARGE: &str = "This page choice exceeds the 64 KiB history limit. Keep the saved application without restart history.";

#[derive(Serialize, Deserialize, PartialEq, Eq, Clone, Copy)]
#[serde(rename_all = "lowercase")]
pub enum Direction {
    Undo,
    Redo,
}

impl Direction {
    fn of(tx: &Transaction) -> Result<Self, String> {
        let change = match tx.changes() {
            [change] => change,
            [first, second] => {
                let (layout, page) = if first.path == Path::new(crate::transaction::LAYOUT) {
                    (first, second)
                } else {
                    (second, first)
                };
                if layout.path != Path::new(crate::transaction::LAYOUT)
                    || layout.before.is_none()
                    || layout.after.is_none()
                    || page.path.extension().is_none_or(|ext| ext != "py")
                {
                    return Err(STALE.into());
                }
                page
            }
            _ => return Err(STALE.into()),
        };
        match (&change.before, &change.after) {
            (Some(_), None) => Ok(Self::Undo),
            (None, Some(_)) => Ok(Self::Redo),
            _ => Err(STALE.into()),
        }
    }
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt<T> {
    version: u8,
    project: String,
    digest: String,
    pub direction: Direction,
    pub intent: T,
}

impl<T> Receipt<T> {
    /// Regenerate from these choices with the current hug planner. Independently
    /// validate its output, then compare before showing a fresh review.
    pub fn verify(&self, candidate: &Transaction) -> Result<(), String> {
        if self.direction != Direction::of(candidate)? || self.digest != candidate.digest() {
            return Err(STALE.into());
        }
        Ok(())
    }
}

pub struct History {
    project: String,
    store: private::Store,
}

impl History {
    /// Hold this handle for one operation only. From the final verification
    /// through project commit and receipt replacement, keep the same handle.
    /// Neither directory is created here.
    pub fn open(root: &Path, state: &Path) -> Result<Self, String> {
        if !root.is_absolute()
            || !state.is_absolute()
            || !root.is_dir()
            || root.canonicalize().as_deref().ok() != Some(root)
            || state.canonicalize().as_deref().ok() != Some(state)
            || state.starts_with(root)
        {
            return Err(PRIVATE.into());
        }
        let project = format!("{:x}", Sha256::digest(root.as_os_str().as_encoded_bytes()));
        let store = private::Store::open(state, &project)?;
        Ok(Self { project, store })
    }

    /// Record only typed planner choices after the surrounding save succeeds.
    /// Never pass source text, file buffers, preview documents or user data.
    pub fn record<T: Serialize>(&self, inverse: &Transaction, intent: &T) -> Result<(), String> {
        let receipt = Receipt {
            version: 1,
            project: self.project.clone(),
            digest: inverse.digest().to_owned(),
            direction: Direction::of(inverse)?,
            intent,
        };
        let bytes = serde_json::to_vec(&receipt).map_err(|_| INVALID)?;
        if bytes.len() > LIMIT {
            return Err(LARGE.into());
        }
        self.load::<serde_json::Value>()?;
        self.store.replace(&bytes)
    }

    pub fn load<T: DeserializeOwned>(&self) -> Result<Option<Receipt<T>>, String> {
        let Some(bytes) = self.store.read()? else {
            return Ok(None);
        };
        let item: Receipt<T> = serde_json::from_slice(&bytes).map_err(|_| INVALID)?;
        if item.version != 1
            || item.project != self.project
            || item.digest.len() != 64
            || !item.digest.bytes().all(|b| b.is_ascii_hexdigit())
        {
            return Err(INVALID.into());
        }
        Ok(Some(item))
    }

    /// This removes private receipts only, including an interrupted write.
    pub fn forget(&self) -> Result<(), String> {
        self.store.forget()
    }
}

#[cfg(unix)]
mod private {
    use super::*;
    use rustix::fs::{openat, renameat, unlinkat, AtFlags, Mode, OFlags};
    use std::{
        fs::File,
        io::{Read, Write},
        os::unix::fs::MetadataExt,
    };

    const DIRECTORY: OFlags = OFlags::RDONLY
        .union(OFlags::DIRECTORY)
        .union(OFlags::NOFOLLOW)
        .union(OFlags::CLOEXEC);

    // Explicit unlock matters when another thread forks while we hold the
    // lock. The child may briefly share this descriptor until exec.
    impl Drop for Store {
        fn drop(&mut self) {
            let _ = self.dir.unlock();
        }
    }

    pub(super) struct Store {
        dir: File,
        path: std::path::PathBuf,
        active: String,
        pending: String,
    }

    fn check(file: &File, directory: bool) -> Result<(), String> {
        let meta = file.metadata().map_err(|_| PRIVATE)?;
        if meta.uid() != rustix::process::geteuid().as_raw()
            || meta.mode() & 0o7777 != (if directory { 0o700 } else { 0o600 })
            || (if directory {
                !meta.is_dir()
            } else {
                !meta.is_file() || meta.nlink() != 1
            })
        {
            return Err(PRIVATE.into());
        }
        Ok(())
    }

    impl Store {
        fn directory(path: &Path) -> Result<File, String> {
            let mut dir = File::open("/").map_err(|_| PRIVATE)?;
            for component in path.iter().skip(1) {
                dir = openat(&dir, component, DIRECTORY, Mode::empty())
                    .map_err(|_| PRIVATE)?
                    .into();
            }
            check(&dir, true)?;
            Ok(dir)
        }

        pub(super) fn open(path: &Path, key: &str) -> Result<Self, String> {
            let dir = Self::directory(path)?;
            dir.try_lock()
                .map_err(|_| "Another history operation is in progress. Retry when it finishes.")?;
            Ok(Self {
                dir,
                path: path.into(),
                active: format!("page-{key}.json"),
                pending: format!("page-{key}.pending"),
            })
        }

        // The configured private location may have moved or been replaced
        // during a project write. Never follow a new path or leave a receipt
        // in an old directory after it has moved into the project.
        fn check_location(&self) -> Result<(), String> {
            let pinned = self.dir.metadata().map_err(|_| PRIVATE)?;
            let current = Self::directory(&self.path)?
                .metadata()
                .map_err(|_| PRIVATE)?;
            if (pinned.dev(), pinned.ino()) != (current.dev(), current.ino()) {
                return Err(PRIVATE.into());
            }
            Ok(())
        }

        fn existing(&self, name: &str) -> Result<Option<File>, String> {
            let flags = OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::NONBLOCK | OFlags::CLOEXEC;
            let file: File = match openat(&self.dir, name, flags, Mode::empty()) {
                Ok(file) => file.into(),
                Err(rustix::io::Errno::NOENT) => return Ok(None),
                Err(_) => return Err(PRIVATE.into()),
            };
            check(&file, false)?;
            Ok(Some(file))
        }

        pub(super) fn read(&self) -> Result<Option<Vec<u8>>, String> {
            self.check_location()?;
            if self.existing(&self.pending)?.is_some() {
                return Err(INVALID.into());
            }
            let Some(file) = self.existing(&self.active)? else {
                return Ok(None);
            };
            let mut bytes = Vec::new();
            file.take(LIMIT as u64 + 1)
                .read_to_end(&mut bytes)
                .map_err(|_| INVALID)?;
            if bytes.len() > LIMIT {
                return Err(INVALID.into());
            }
            Ok(Some(bytes))
        }

        pub(super) fn replace(&self, bytes: &[u8]) -> Result<(), String> {
            self.check_location()?;
            let flags = OFlags::WRONLY | OFlags::EXCL | OFlags::CREATE | OFlags::CLOEXEC;
            let mode = Mode::RUSR | Mode::WUSR;
            let mut stage: File = openat(&self.dir, self.pending.as_str(), flags, mode)
                .map_err(|_| PRIVATE)?
                .into();
            rustix::fs::fchmod(&stage, mode).map_err(|_| PRIVATE)?;
            stage
                .write_all(bytes)
                .and_then(|_| stage.sync_all())
                .map_err(|_| INVALID)?;
            #[cfg(test)]
            if super::tests::INTERRUPT.load(std::sync::atomic::Ordering::Relaxed) {
                std::process::exit(66);
            }
            self.check_location()?;
            self.existing(&self.active)?;
            renameat(
                &self.dir,
                self.pending.as_str(),
                &self.dir,
                self.active.as_str(),
            )
            .map_err(|_| INVALID)?;
            self.dir.sync_all().map_err(|_| INVALID.into())
        }

        pub(super) fn forget(&self) -> Result<(), String> {
            self.check_location()?;
            let active = self.existing(&self.active)?;
            let pending = self.existing(&self.pending)?;
            for (name, item) in [(&self.active, active), (&self.pending, pending)] {
                if item.is_some() {
                    unlinkat(&self.dir, name.as_str(), AtFlags::empty()).map_err(|_| INVALID)?;
                }
            }
            self.dir.sync_all().map_err(|_| INVALID.into())
        }
    }
}

// A platform must verify private storage before enabling this optional path.
#[cfg(not(unix))]
mod private {
    use super::*;
    pub(super) enum Store {}
    impl Store {
        pub(super) fn open(_: &Path, _: &str) -> Result<Self, String> {
            Err("Private restart history is unavailable on this platform.".into())
        }
        pub(super) fn read(&self) -> Result<Option<Vec<u8>>, String> {
            match *self {}
        }
        pub(super) fn replace(&self, _: &[u8]) -> Result<(), String> {
            match *self {}
        }
        pub(super) fn forget(&self) -> Result<(), String> {
            match *self {}
        }
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use crate::transaction::Change;
    use hug_author::{Component, Intent, Target, Workspace};
    use std::{
        fs,
        os::unix::fs::{symlink, PermissionsExt},
        path::PathBuf,
    };

    const FUNCTION: &str = "def quote(weight: float):\n    raise RuntimeError('private-canary')\n";

    struct Project {
        _tmp: tempfile::TempDir,
        root: PathBuf,
        state: PathBuf,
    }

    impl Project {
        fn new() -> Self {
            let tmp = tempfile::tempdir().unwrap();
            let path = tmp.path().canonicalize().unwrap();
            let root = path.join("project");
            fs::create_dir(&root).unwrap();
            fs::write(root.join("shipping.py"), FUNCTION).unwrap();
            let state = path.join("private");
            fs::create_dir(&state).unwrap();
            fs::set_permissions(&state, fs::Permissions::from_mode(0o700)).unwrap();
            Self {
                _tmp: tmp,
                root,
                state,
            }
        }

        fn history(&self) -> History {
            History::open(&self.root, &self.state).unwrap()
        }

        fn tx(&self, direction: Direction, intent: &Intent) -> Result<Transaction, String> {
            let source = fs::read_to_string(self.root.join("shipping.py")).unwrap();
            let files = Workspace::from([("shipping.py".into(), source.clone())]);
            let proposal = hug_author::plan(&files, intent).unwrap();
            let bytes = proposal.files["home.py"].as_bytes().to_vec();
            let (before, after) = match direction {
                Direction::Undo => (Some(bytes), None),
                Direction::Redo => (None, Some(bytes)),
            };
            Transaction::prepare(
                &self.root,
                vec![Change {
                    path: "home.py".into(),
                    before,
                    after,
                }],
                vec![("shipping.py".into(), Some(source.into_bytes()))],
            )
        }

        fn created(&self) -> PathBuf {
            let intent = choices("Shipping");
            let inverse = self.tx(Direction::Redo, &intent).unwrap().commit().unwrap();
            self.history().record(&inverse, &intent).unwrap();
            fs::read_dir(&self.state)
                .unwrap()
                .next()
                .unwrap()
                .unwrap()
                .path()
        }
    }

    fn choices(heading: &str) -> Intent {
        Intent::CreatePage {
            path: "home.py".into(),
            name: "home".into(),
            route: "/shipping".into(),
            root: Component::Column {
                children: vec![
                    Component::Heading {
                        text: heading.into(),
                        level: 1,
                    },
                    Component::Form {
                        target: Target {
                            path: "shipping.py".into(),
                            name: "quote".into(),
                        },
                        binding: "form".into(),
                        button: Some("Estimate".into()),
                        clear_on_success: vec![],
                        focus_on_success: None,
                    },
                ],
            },
        }
    }

    #[test]
    fn opt_in_reopen_regenerate_undo_redo_and_forget() {
        let project = Project::new();
        assert!(project.history().load::<Intent>().unwrap().is_none());
        assert_eq!(fs::read_dir(&project.state).unwrap().count(), 0);
        let file = project.created();
        let content = fs::read_to_string(&file).unwrap();
        assert!(content.contains("Shipping") && content.contains("Estimate"));
        for private in [
            "private-canary",
            "def home",
            "def quote",
            project.root.to_str().unwrap(),
        ] {
            assert!(!content.contains(private));
        }
        assert_eq!(
            fs::metadata(&file).unwrap().permissions().mode() & 0o777,
            0o600
        );
        let output = project.root.join("home.py");
        let bytes = fs::read(&output).unwrap();
        for direction in [Direction::Undo, Direction::Redo] {
            let history = project.history();
            let record = history.load::<Intent>().unwrap().unwrap();
            assert!(record.direction == direction);
            let prepared = project.tx(direction, &record.intent).unwrap();
            record.verify(&prepared).unwrap();
            // No action until the caller separately commits this exact review.
            assert_eq!(output.exists(), direction == Direction::Undo);
            let opposite = prepared.commit().unwrap();
            history.record(&opposite, &record.intent).unwrap();
            assert_eq!(fs::read_dir(&project.state).unwrap().count(), 1);
        }
        project.history().forget().unwrap();
        project.history().forget().unwrap();
        assert!(project.history().load::<Intent>().unwrap().is_none());
        assert_eq!(fs::read(&output).unwrap(), bytes);
    }

    #[test]
    fn concurrent_forget_cannot_be_undone_by_an_in_flight_inverse() {
        let project = Project::new();
        let path = project.created();
        let writer = project.history();
        let receipt = writer.load::<Intent>().unwrap().unwrap();
        let change = project.tx(Direction::Undo, &receipt.intent).unwrap();
        receipt.verify(&change).unwrap();
        let redo = change.commit().unwrap();

        // Pause after the project commit. A separate editor tries to
        // forget before the writer updates its undo/redo record.
        let forgot = History::open(&project.root, &project.state).and_then(|other| other.forget());
        writer.record(&redo, &receipt.intent).unwrap();
        drop(writer);
        if forgot.is_ok() {
            assert!(!path.exists(), "a successful forget was silently reversed");
        }
        assert!(forgot.is_err());
        project.history().forget().unwrap();
        assert!(!path.exists());
        assert!(!project.root.join("home.py").exists());
        assert_eq!(
            fs::read_to_string(project.root.join("shipping.py")).unwrap(),
            FUNCTION
        );
    }

    pub(super) static INTERRUPT: std::sync::atomic::AtomicBool =
        std::sync::atomic::AtomicBool::new(false);

    #[test]
    fn crash_after_project_undo_keeps_receipt_and_stage_for_explicit_forget() {
        const CHILD: &str = "GUIBUILDER_TEST_RECEIPT_SYNC";
        if std::env::var_os(CHILD).is_some() {
            let dir = std::env::current_dir().unwrap();
            let root = dir.join("project");
            let state = dir.join("private");
            let source = fs::read_to_string(root.join("shipping.py")).unwrap();
            assert_eq!(source, FUNCTION);
            let history = History::open(&root, &state).unwrap();
            let record = history.load::<Intent>().unwrap().unwrap();
            let prepared = Transaction::prepare(
                &root,
                vec![Change {
                    path: "home.py".into(),
                    before: Some(fs::read(root.join("home.py")).unwrap()),
                    after: None,
                }],
                vec![("shipping.py".into(), Some(source.into_bytes()))],
            )
            .unwrap();
            record.verify(&prepared).unwrap();
            let redo = prepared.commit().unwrap();
            INTERRUPT.store(true, std::sync::atomic::Ordering::Relaxed);
            history.record(&redo, &record.intent).unwrap();
            panic!("did not interrupt at history sync")
        }
        let project = Project::new();
        let active = project.created();
        let pending = active.with_extension("pending");
        let original = fs::read(&active).unwrap();
        let child = std::process::Command::new(std::env::current_exe().unwrap())
            .current_dir(project.root.parent().unwrap())
            .env(CHILD, "1")
            .arg("--exact")
            .arg("history::tests::crash_after_project_undo_keeps_receipt_and_stage_for_explicit_forget")
            .status().unwrap();
        assert_eq!(child.code(), Some(66));
        assert!(!project.root.join("home.py").exists());
        assert_eq!(fs::read(&active).unwrap(), original);
        assert_eq!(
            fs::metadata(&pending).unwrap().permissions().mode() & 0o777,
            0o600
        );
        assert!(project.history().load::<Intent>().is_err());
        project.history().forget().unwrap();
        assert!(!active.exists() && !pending.exists());
        assert!(!project.root.join("home.py").exists());
        assert_eq!(
            fs::read_to_string(project.root.join("shipping.py")).unwrap(),
            FUNCTION
        );
    }

    #[test]
    fn changed_history_directory_cannot_move_a_receipt_into_the_project() {
        let project = Project::new();
        let intent = choices("Shipping");
        let history = project.history();
        let undo = project
            .tx(Direction::Redo, &intent)
            .unwrap()
            .commit()
            .unwrap();
        let old = project.root.join("moved");
        fs::rename(&project.state, &old).unwrap();
        fs::create_dir(&project.state).unwrap();
        fs::set_permissions(&project.state, fs::Permissions::from_mode(0o700)).unwrap();
        assert!(history.record(&undo, &intent).is_err());
        assert!(history.forget().is_err());
        assert!(project.root.join("home.py").exists());
        for path in [old, project.state.clone()] {
            assert_eq!(fs::read_dir(path).unwrap().count(), 0);
        }
    }

    #[test]
    fn changed_source_dependency_or_intent_denies_review() {
        let project = Project::new();
        let file = project.created();
        let old = fs::read_to_string(&file).unwrap();
        let changed = old.replace("Shipping", "Other title");
        fs::write(&file, changed).unwrap();
        let receipt = project.history().load::<Intent>().unwrap().unwrap();
        assert!(project.tx(receipt.direction, &receipt.intent).is_err());
        fs::write(&file, old).unwrap();
        let receipt = project.history().load::<Intent>().unwrap().unwrap();
        fs::write(
            project.root.join("shipping.py"),
            format!("{FUNCTION}# edit\n"),
        )
        .unwrap();
        let tx = project.tx(receipt.direction, &receipt.intent).unwrap();
        assert!(receipt.verify(&tx).is_err());
        let path = project.root.join("home.py");
        fs::write(&path, b"new work").unwrap();
        assert!(project.tx(receipt.direction, &receipt.intent).is_err());
        assert_eq!(fs::read(path).unwrap(), b"new work");
    }

    #[test]
    fn deny_corrupt_oversized_or_interrupted_records_until_explicit_forget() {
        let project = Project::new();
        let file = project.created();
        let history = project.history();
        let tx = project.tx(Direction::Undo, &choices("Shipping")).unwrap();
        let original = fs::read(&file).unwrap();
        assert!(
            matches!(history.record(&tx,&choices(&"x".repeat(LIMIT))),Err(error) if error==LARGE)
        );
        assert_eq!(fs::read(&file).unwrap(), original);
        for bytes in [b"invalid private-canary".to_vec(), vec![b' '; LIMIT + 1]] {
            fs::write(&file, &bytes).unwrap();
            assert!(matches!(history.load::<Intent>(),Err(error) if error==INVALID));
            assert!(history.record(&tx, &choices("Shipping")).is_err());
            assert_eq!(fs::read(&file).unwrap(), bytes);
            history.forget().unwrap();
            assert!(!file.exists());
            history.record(&tx, &choices("Shipping")).unwrap();
        }
        let pending = file.with_extension("pending");
        fs::copy(&file, &pending).unwrap();
        assert!(history.load::<Intent>().is_err());
        history.forget().unwrap();
        assert!(!file.exists() && !pending.exists());
        assert!(project.root.join("home.py").exists());
    }

    #[test]
    fn refuse_links_shared_directories_and_in_project_state() {
        let project = Project::new();
        let nested = project.root.join("state");
        fs::create_dir(&nested).unwrap();
        fs::set_permissions(&nested, fs::Permissions::from_mode(0o700)).unwrap();
        assert!(History::open(&project.root, &nested).is_err());
        let alias = project.state.with_extension("alias");
        symlink(&project.state, &alias).unwrap();
        assert!(History::open(&project.root, &alias).is_err());
        let file = project.created();
        let history = project.history();
        let other = file.with_extension("other");
        fs::rename(&file, &other).unwrap();
        let saved = fs::read(&other).unwrap();
        for link in [true, false] {
            if link {
                symlink(&other, &file).unwrap();
            } else {
                fs::hard_link(&other, &file).unwrap();
            }
            assert!(history.load::<Intent>().is_err());
            assert!(history
                .record(
                    &project.tx(Direction::Undo, &choices("Shipping")).unwrap(),
                    &choices("Shipping")
                )
                .is_err());
            assert!(history.forget().is_err());
            assert_eq!(fs::read(&other).unwrap(), saved);
            fs::remove_file(&file).unwrap();
        }
        fs::set_permissions(&project.state, fs::Permissions::from_mode(0o755)).unwrap();
        assert!(History::open(&project.root, &project.state).is_err());
        assert!(history.load::<Intent>().is_err());
    }
}
