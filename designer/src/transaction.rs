//! A reviewed group in one trusted project directory. Byte sequences and
//! names are constructed by the server, never deserialized from requests.
//! Recovery artifacts are evidence for a human, never input to a write.

use serde_json::json;
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeSet,
    ffi::{OsStr, OsString},
    fs::{self, File},
    io::{self, Read, Write},
    path::{Path, PathBuf},
};

const INVALID: &str = "Choose distinct Python modules directly inside the selected project.";
const STALE: &str =
    "A module, dependency or companion changed. Reopen the project and review again.";
const UNSAFE: &str = "Use regular, unlinked project files and a writable project directory.";
const WRITE: &str = "Cannot stage the reviewed changes. Check permissions and available space.";
const BUSY: &str = "Another save may be in progress. Retry after it finishes.";
pub const RECOVERY: &str = "Wait for active saves to finish. For an interrupted save, keep your draft open and reopen this project in another hug studio window. Follow Review interrupted saves before retrying.";
const MANIFEST: &str = "review.json";

// Retire a matched approval before checking files. After a conflict, even
// restoring the bytes requires fresh review. A stale tab cannot invalidate
// another tab's current approval.
pub(crate) fn begin_inverse(
    reviewed: &mut Option<String>,
    digest: Option<&str>,
    acknowledged: bool,
) -> Result<(), String> {
    if acknowledged != digest.is_some() || (acknowledged && reviewed.as_deref() != digest) {
        return Err("Review the latest undo or redo and confirm the change.".into());
    }
    *reviewed = None;
    Ok(())
}

pub struct Change {
    pub path: PathBuf,
    pub before: Option<Vec<u8>>,
    pub after: Option<Vec<u8>>,
}

pub type Dependency = (PathBuf, Option<Vec<u8>>);

pub(crate) const LAYOUT: &str = "hug.layout.toml";
const LAYOUT_LIMIT: usize = 64 * 1024;
const PROJECT_LIMIT: usize = 16 * 1024 * 1024;
const LAYOUT_TEXT: &str = "Use UTF-8 hug.layout.toml no larger than 64 KiB.";
const PROJECT_TEXT: &str =
    "Choose a smaller project with UTF-8 paths and at most 16 MiB of UTF-8 source and settings.";

// Read through a checked parent and a single basename. Projection never
// creates files, acquires a writer lock or follows a source/settings link.
fn read_text(
    dir: &Directory,
    name: &Path,
    remaining: &mut usize,
    message: &str,
) -> Result<Option<(Vec<u8>, Identity)>, String> {
    let file = match dir.read(name) {
        Ok(file) => file,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(_) => return Err(UNSAFE.into()),
    };
    let meta = file.metadata().map_err(|_| UNSAFE)?;
    if !meta.is_file() {
        return Err(UNSAFE.into());
    }
    let tag = identify(&meta, false)?;
    let size = usize::try_from(meta.len()).map_err(|_| message)?;
    *remaining = remaining.checked_sub(size).ok_or(message)?;
    let mut data = Vec::with_capacity(size);
    file.take(meta.len() + 1)
        .read_to_end(&mut data)
        .map_err(|_| STALE)?;
    if data.len() != size {
        return Err(STALE.into());
    }
    std::str::from_utf8(&data).map_err(|_| message)?;
    Ok(Some((data, tag)))
}

pub(crate) fn read_layout(root: &Path) -> Result<Option<Vec<u8>>, String> {
    let dir = Directory::open(root).map_err(|_| UNSAFE)?;
    let mut remaining = LAYOUT_LIMIT;
    Ok(read_text(&dir, Path::new(LAYOUT), &mut remaining, LAYOUT_TEXT)?.map(|(data, _)| data))
}

/// Use these exact bytes for import-free projection, including modules
/// without public symbols. Only a directory launch may opt into this scan.
pub(crate) fn layout_sources(root: &Path) -> Result<Vec<Dependency>, String> {
    let mut files = Vec::new();
    LayoutInputs::scan(root, &BTreeSet::new(), |file| {
        files.push(file);
        Ok(())
    })?;
    files.sort_unstable_by(|a, b| a.0.cmp(&b.0));
    Ok(files)
}

// The inverse retains file names and a seal, never whole project sources.
// Every lookup is derived from directory entries, never from a request.
struct LayoutInputs {
    settings: BTreeSet<PathBuf>,
    folders: BTreeSet<PathBuf>,
    stamp: [u8; 32],
}

impl LayoutInputs {
    fn capture(root: &Path, files: Vec<Dependency>) -> Result<Self, String> {
        let count = files.len();
        let mut reviewed: std::collections::BTreeMap<_, _> = files.into_iter().collect();
        if count == 0 || count != reviewed.len() {
            return Err(STALE.into());
        }
        let settings = reviewed
            .keys()
            .filter(|path| path.extension().is_some_and(|e| e == "toml"))
            .cloned()
            .collect();
        let mut folders = BTreeSet::new();
        let stamp = Self::scan(root, &settings, |(path, data)| {
            if reviewed.remove(&path) != Some(data) {
                return Err(STALE.into());
            }
            if let Some(folder) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
                folders.insert(folder.to_owned());
            }
            Ok(())
        })?;
        if !reviewed.is_empty() {
            return Err(STALE.into());
        }
        Ok(Self {
            settings,
            folders,
            stamp,
        })
    }

    fn scan(
        root: &Path,
        settings: &BTreeSet<PathBuf>,
        mut visit: impl FnMut(Dependency) -> Result<(), String>,
    ) -> Result<[u8; 32], String> {
        // Use the editor's discovery rules on every review, save and undo.
        // Directory handles still supply the bytes and identity checks. Refuse
        // a discovered module that disappeared between the two scans.
        let mut modules: BTreeSet<_> = hug_source::adaptive::files(root)
            .map_err(|_| "Cannot list project modules. Check pyproject.toml, .hugignore and file permissions, then reopen the project.")?
            .into_iter()
            .collect();
        let mut remaining = PROJECT_LIMIT;
        let mut hash = Sha256::new();
        let mut paths = vec![PathBuf::new()];
        while let Some(prefix) = paths.pop() {
            let dir = Directory::open(&root.join(&prefix)).map_err(|_| UNSAFE)?;
            let parent = dir.identity()?;
            let mut entries = dir.entries(true, true).map_err(|_| UNSAFE)?;
            entries.sort_unstable_by(|a, b| a.0.cmp(&b.0));
            for (name, entry) in entries {
                let path = prefix.join(name);
                match entry {
                    Entry::Project => {
                        let folder = root.join(&path);
                        if modules
                            .range(folder.clone()..)
                            .next()
                            .is_some_and(|p| p.starts_with(&folder))
                        {
                            paths.push(path);
                        }
                    }
                    // Only the root can contain our active publication.
                    Entry::Group | Entry::Stage if !prefix.as_os_str().is_empty() => {
                        return Err(RECOVERY.into())
                    }
                    Entry::Group | Entry::Stage => (),
                    Entry::Module => {
                        if !modules.remove(&root.join(&path)) {
                            continue;
                        }
                        let companion = path.with_extension("hug.toml");
                        for file in std::iter::once(path)
                            .chain(settings.contains(&companion).then_some(companion))
                        {
                            let key = file.to_str().ok_or(PROJECT_TEXT)?.as_bytes();
                            hash.update((key.len() as u64).to_le_bytes());
                            hash.update(key);
                            hash.update(parent);
                            let basename = Path::new(file.file_name().ok_or(UNSAFE)?);
                            let input = read_text(&dir, basename, &mut remaining, PROJECT_TEXT)?;
                            let data = match input {
                                Some((bytes, tag)) => {
                                    hash.update([1]);
                                    hash.update(tag.bytes);
                                    hash.update((bytes.len() as u64).to_le_bytes());
                                    hash.update(&bytes);
                                    Some(bytes)
                                }
                                None if file.extension().is_some_and(|e| e == "py") => {
                                    return Err(STALE.into())
                                }
                                None => {
                                    hash.update([0]);
                                    None
                                }
                            };
                            visit((file, data))?;
                        }
                    }
                }
            }
        }
        if !modules.is_empty() {
            return Err(STALE.into());
        }
        Ok(hash.finalize().into())
    }
}

pub struct Transaction {
    root: PathBuf,
    changes: Vec<Change>,
    dependencies: Vec<Dependency>,
    executable: Vec<bool>,
    original: Vec<Option<Identity>>,
    digest: String,
    modules: Option<ModuleNames>,
    layout: Option<LayoutInputs>,
}

pub(crate) struct SketchImports {
    pub timestamp: bool,
    pub sqlite: bool,
    pub typing: bool,
}

/// The inspected modules and their possible import names. An ordinary page
/// preview may know just its imports. Management also inspects all sibling
/// callers, so its set of Python filenames must stay complete.
pub(crate) struct ModuleNames {
    files: BTreeSet<String>,
    stems: BTreeSet<String>,
    // An unpublished sketch must not adopt sidecars or local shadows of
    // Python's imports between review and publication (or during undo).
    sketch: Option<(String, SketchImports)>,
    single_source: Option<BTreeSet<String>>,
}

enum FileKind {
    Directory,
    Regular { executable: bool },
}

impl ModuleNames {
    pub(crate) fn new<'a>(names: impl Iterator<Item = &'a String>) -> Self {
        let files: BTreeSet<_> = names.cloned().collect();
        let mut stems: BTreeSet<_> = files
            .iter()
            .filter_map(|key| key.strip_suffix(".py"))
            .map(str::to_ascii_lowercase)
            .collect();
        stems.insert("hug".to_owned());
        Self {
            files,
            stems,
            sketch: None,
            single_source: None,
        }
    }

    pub(crate) fn unambiguous(&self, name: &OsStr, regular: impl FnOnce() -> bool) -> bool {
        let file = name.to_string_lossy();
        let lower = file.to_ascii_lowercase();
        if matches!(lower.as_str(), "__init__.py" | "hug.py" | "hug")
            || (self.stems.contains(&lower) && !regular())
        {
            return false;
        }
        let Some((stem, ext)) = lower.split_once('.') else {
            return true;
        };
        !self.stems.contains(stem)
            || (!matches!(ext.rsplit('.').next(), Some("so" | "pyd"))
                && (ext != "py" || self.files.contains(file.as_ref())))
    }

    // seal() checks every known source and companion. Only new Python
    // names and potential import shadows require a directory scan.
    fn permits(&self, name: &OsStr, kind: impl FnOnce() -> Option<FileKind>) -> bool {
        if let Some(databases) = &self.single_source {
            let Some(filename) = name.to_str() else {
                return false;
            };
            // Do not guess which other files might consume a Python record.
            // Publication itself creates a recovery directory after the clear check.
            return match kind() {
                Some(FileKind::Directory) => {
                    matches!(filename, "." | ".." | ".git" | "__pycache__")
                        || matches!(candidate(name, false), Some(Entry::Group))
                }
                Some(FileKind::Regular { executable }) => {
                    self.files.contains(filename)
                        || (!executable
                            && (matches!(filename, ".git" | ".gitignore" | ".guibuilder.lock")
                                || ["", "-wal", "-shm", "-journal"].iter().any(|suffix| {
                                    filename
                                        .strip_suffix(suffix)
                                        .is_some_and(|db| databases.contains(db))
                                })))
                }
                None => false,
            };
        }
        let regular = || matches!(kind(), Some(FileKind::Regular { .. }));
        if let Some((module, imports)) = &self.sketch {
            let lower = name.to_string_lossy().to_ascii_lowercase();
            let (stem, ext) = lower.split_once('.').unwrap_or((&lower, ""));
            // Reserve the new database by directory entry alone. Never
            // inspect, stage, adopt or remove a user's SQLite files.
            if imports.sqlite && module == stem && (ext == "sqlite3" || ext.starts_with("sqlite3-"))
            {
                return false;
            }
            if ((stem == "dataclasses"
                || (imports.typing && stem == "typing")
                || (imports.timestamp && stem == "datetime")
                || (imports.sqlite && stem == "sqlite3"))
                && (matches!(ext, "" | "py")
                    || matches!(ext.rsplit('.').next(), Some("so" | "pyd" | "pyc" | "pyi"))))
                || (module == stem
                    && (ext.is_empty()
                        || ext.ends_with(".examples.json")
                        || ext.ends_with(".hug.json")
                        || matches!(ext.rsplit('.').next(), Some("pyi" | "pyc"))))
            {
                return false;
            }
        }
        self.unambiguous(name, regular)
            && (Path::new(name).extension().is_none_or(|ext| ext != "py")
                || name.to_str().is_some_and(|file| self.files.contains(file)))
    }
}

fn name(path: &Path, module: bool) -> Result<String, String> {
    let raw = path.to_str().ok_or(INVALID)?;
    let stem = raw
        .strip_suffix(".py")
        .or_else(|| {
            if module {
                None
            } else {
                raw.strip_suffix(".hug.toml")
            }
        })
        .ok_or(INVALID)?;
    if stem.is_empty()
        || !stem
            .chars()
            .all(|c| c.is_alphanumeric() || matches!(c, '_' | '-'))
    {
        return Err(INVALID.into());
    }
    let lower = stem.to_lowercase();
    if matches!(lower.as_str(), "aux" | "prn" | "nul" | "con")
        || ((lower.starts_with("com") || lower.starts_with("lpt"))
            && lower.chars().count() == 4
            && lower.ends_with(char::is_numeric))
    {
        return Err(INVALID.into());
    }
    Ok(raw.to_lowercase())
}

impl Transaction {
    /// This checks file identity and exact preimages. It does not validate
    /// Python semantics. hug must validate each proposed file before review.
    pub fn prepare(
        root: &Path,
        changes: Vec<Change>,
        mut dependencies: Vec<Dependency>,
    ) -> Result<Self, String> {
        if changes.is_empty() {
            return Err(INVALID.into());
        }
        let mut names = BTreeSet::new();
        for change in &changes {
            if change.before == change.after || !names.insert(name(&change.path, true)?) {
                return Err(INVALID.into());
            }
        }
        for (path, _) in &dependencies {
            if !names.insert(name(path, false)?) {
                return Err(INVALID.into());
            }
        }
        // Never attach an existing, unreviewed companion to a new module.
        for change in &changes {
            let path = change.path.with_extension("hug.toml");
            if names.insert(name(&path, false)?) {
                dependencies.push((path, None));
            } else if !dependencies.iter().any(|(provided, _)| *provided == path) {
                return Err(INVALID.into());
            }
        }
        Self::review(root, changes, dependencies)
    }

    /// A new form reference is limited to an isolated module. Check the
    /// same inventory at review, commit and both history directions.
    pub(crate) fn single_source(mut self) -> Result<Self, String> {
        let [change] = self.changes.as_slice() else {
            return Err(STALE.into());
        };
        let source =
            std::str::from_utf8(change.before.as_deref().ok_or(STALE)?).map_err(|_| STALE)?;
        let databases = crate::model_edit::link::databases(&change.path, source).ok_or(STALE)?;
        self.modules.as_mut().ok_or(STALE)?.single_source = Some(databases);
        self.verify_current()?;
        Ok(self)
    }

    pub(crate) fn isolated(root: &Path, file: &str, source: &str) -> bool {
        let Some(databases) = crate::model_edit::link::databases(Path::new(file), source) else {
            return false;
        };
        let mut modules = ModuleNames::new(std::iter::once(&file.to_owned()));
        modules.single_source = Some(databases);
        Directory::open(root)
            .and_then(|dir| dir.verify_modules(&modules))
            .is_ok()
    }

    fn sketch_names(&self) -> ModuleNames {
        let mut names = ModuleNames::new(std::iter::empty());
        for path in self
            .dependencies
            .iter()
            .map(|(p, _)| p)
            .chain([&self.changes[0].path])
        {
            if let Some(stem) = path.to_str().and_then(|p| p.strip_suffix(".py")) {
                names.files.insert(format!("{stem}.py"));
                names.stems.insert(stem.to_ascii_lowercase());
            }
        }
        names
    }

    /// Creating or undoing sketched functions changes just their module.
    /// The root layout stays a dependency, including when initially absent.
    pub(crate) fn sketched_functions(
        root: &Path,
        change: Change,
        dependencies: Vec<Dependency>,
    ) -> Result<Self, String> {
        let tx = Self::prepare(root, vec![change], dependencies)?;
        let names = tx.sketch_names();
        let tx = tx.bind_layout()?.with_modules(names);
        tx.verify_current()?;
        Ok(tx)
    }

    /// Bind a Python-only proposal to the layout that selected its controls.
    pub(crate) fn bind_layout(mut self) -> Result<Self, String> {
        self.dependencies
            .push((LAYOUT.into(), read_layout(&self.root)?));
        self.digest = self.seal(&Directory::open(&self.root).map_err(|_| UNSAFE)?)?;
        Ok(self)
    }

    /// Promote the canvas layout already bound to this page operation. The
    /// caller derives both directions from the same checked Python and TOML.
    pub(crate) fn with_promotion_layout(mut self, after: Vec<u8>) -> Result<Self, String> {
        let [page] = self.changes.as_slice() else {
            return Err(INVALID.into());
        };
        name(&page.path, true)?;
        let index = match (&page.before, &page.after) {
            // Commit reverses publication order for its inverse. A fresh
            // removal must reproduce that exact order for history checks.
            (None, Some(_)) => 1,
            (Some(_), None) => 0,
            _ => return Err(INVALID.into()),
        };
        let dir = Directory::open(&self.root).map_err(|_| UNSAFE)?;
        if self.seal(&dir)? != self.digest {
            return Err(STALE.into());
        }
        let (path, before) = self.dependencies.pop().ok_or(INVALID)?;
        if path != Path::new(LAYOUT)
            || before.is_none()
            || self.dependencies.iter().any(|(other, _)| *other == path)
        {
            return Err(INVALID.into());
        }
        let change = Self::layout_change(before, Some(after))?;
        let tag = check(&dir, &path, change.before.as_deref(), true)?.ok_or(STALE)?;
        self.executable.insert(index, tag.executable);
        self.original.insert(index, Some(tag));
        self.changes.insert(index, change);
        self.digest = self.seal(&dir)?;
        Ok(self)
    }

    /// Create a new module alongside its exact reviewed layout, or bind
    /// an unchanged layout as a dependency. Never grant a generic mixed
    /// destination to the Python-only constructor.
    pub(crate) fn sketch(
        root: &Path,
        module: &Path,
        source: Vec<u8>,
        imports: SketchImports,
        before: Option<Vec<u8>>,
        layout: Vec<u8>,
        dependencies: Vec<Dependency>,
    ) -> Result<Self, String> {
        let stem = name(module, true)?
            .strip_suffix(".py")
            .ok_or(INVALID)?
            .to_owned();
        if stem == "dataclasses"
            || (imports.typing && stem == "typing")
            || (imports.timestamp && stem == "datetime")
            || (imports.sqlite && stem == "sqlite3")
        {
            return Err("Choose a module name that does not shadow its Python imports.".into());
        }
        let change = Change {
            path: module.to_owned(),
            before: None,
            after: Some(source),
        };
        let mut tx = Self::prepare(root, vec![change], dependencies)?;
        let mut names = tx.sketch_names();
        names.sketch = Some((stem, imports));
        if before.as_deref().unwrap_or_default() == layout {
            tx.dependencies.push((LAYOUT.into(), before));
        } else {
            tx.changes.push(Self::layout_change(before, Some(layout))?);
        }
        let tx = Self::review(root, tx.changes, tx.dependencies)?.with_modules(names);
        tx.verify_current()?;
        Ok(tx)
    }

    /// Website CSS replaces only FILE.hug.toml. Bind the exact source
    /// and sibling inventory on initial write, undo and redo.
    pub(crate) fn website(
        root: &Path,
        module: &Path,
        source: Vec<u8>,
        after: Option<Vec<u8>>,
        mut dependencies: Vec<Dependency>,
    ) -> Result<Self, String> {
        name(module, true)?;
        let path = module.with_extension("hug.toml");
        let index = dependencies
            .iter()
            .position(|(p, _)| p == &path)
            .ok_or(INVALID)?;
        let (_, before) = dependencies.remove(index);
        if before == after {
            return Err("No website CSS changed. Edit a rule or use Reset.".into());
        }
        dependencies.push((module.to_owned(), Some(source)));
        let mut seen = BTreeSet::from([name(&path, false)?]);
        let mut files = Vec::new();
        for (dependency, _) in &dependencies {
            if !seen.insert(name(dependency, false)?) {
                return Err(INVALID.into());
            }
            if dependency.extension().is_some_and(|ext| ext == "py") {
                files.push(dependency.to_str().ok_or(INVALID)?.to_string());
            }
        }
        let change = Change {
            path,
            before,
            after,
        };
        let tx = Self::review(root, vec![change], dependencies)?
            .with_modules(ModuleNames::new(files.iter()));
        tx.verify_current()?;
        Ok(tx)
    }

    /// A reviewed companion write can target only the given function. The
    /// caller checks its declaration and cases. The source remains a guard
    /// on save, undo and redo, never a participant in the write.
    pub fn examples(
        root: &Path,
        module: &Path,
        function: &str,
        source: Vec<u8>,
        before: Option<Vec<u8>>,
        after: Option<Vec<u8>>,
    ) -> Result<Self, String> {
        name(module, true)?;
        if !hug_render::public_identifier(function) {
            return Err("Choose a public function in the selected module.".into());
        }
        if before == after {
            return Err("There are no example changes to save.".into());
        }
        let change = Change {
            path: module.with_extension(format!("{function}.examples.json")),
            before,
            after,
        };
        Self::review(root, vec![change], vec![(module.to_owned(), Some(source))])
    }

    /// The caller validates both TOML semantics and the selected project.
    /// Include all layout_sources and any field companions used in review.
    /// This can change exactly one root file, never Python or field overrides.
    pub(crate) fn layout(
        root: &Path,
        before: Option<Vec<u8>>,
        after: Option<Vec<u8>>,
        dependencies: Vec<Dependency>,
    ) -> Result<Self, String> {
        let change = Self::layout_change(before, after)?;
        let mut transaction = Self::review(root, vec![change], vec![])?;
        transaction.layout = Some(LayoutInputs::capture(root, dependencies)?);
        let dir = Directory::open(root).map_err(|_| UNSAFE)?;
        transaction.digest = transaction.seal(&dir)?;
        Ok(transaction)
    }

    /// Only a sibling presentation and the root layout can participate.
    /// The written companion belongs in the change set, never in the
    /// immutable project inventory (which is rechecked after publication).
    pub(crate) fn layout_fields(
        root: &Path,
        module: &Path,
        before: Option<Vec<u8>>,
        after: Option<Vec<u8>>,
        companion: (Option<Vec<u8>>, Vec<u8>),
        sources: Vec<Dependency>,
        recursive: bool,
    ) -> Result<Self, String> {
        name(module, true)?;
        if !sources
            .iter()
            .any(|(path, data)| path == module && data.is_some())
            || sources
                .iter()
                .any(|(path, _)| !path.extension().is_some_and(|ext| ext == "py"))
            || (!recursive && sources.len() != 1)
        {
            return Err(INVALID.into());
        }
        let (original, candidate) = companion;
        if original.as_deref().unwrap_or_default() == candidate {
            return Err("No shared field settings changed. Check the selected inputs.".into());
        }
        let mut changes = vec![Change {
            path: module.with_extension("hug.toml"),
            before: original,
            after: Some(candidate),
        }];
        let mut dependencies = Vec::new();
        if before == after {
            dependencies.push((LAYOUT.into(), before));
        } else {
            changes.push(Self::layout_change(before, after)?);
        }
        if !recursive {
            dependencies.extend(sources);
            return Self::review(root, changes, dependencies);
        }
        let mut transaction = Self::review(root, changes, dependencies)?;
        transaction.layout = Some(LayoutInputs::capture(root, sources)?);
        let dir = Directory::open(root).map_err(|_| UNSAFE)?;
        transaction.digest = transaction.seal(&dir)?;
        Ok(transaction)
    }

    /// An explicit FILE.py launch never scans a directory. Bind a module-only
    /// design to exactly the chosen source, its settings and the root layout.
    pub(crate) fn module_layout(
        root: &Path,
        module: &Path,
        before: Option<Vec<u8>>,
        after: Option<Vec<u8>>,
        source: Vec<u8>,
        companion: Option<Vec<u8>>,
    ) -> Result<Self, String> {
        name(module, true)?;
        let change = Self::layout_change(before, after)?;
        Self::review(
            root,
            vec![change],
            vec![
                (module.to_owned(), Some(source)),
                (module.with_extension("hug.toml"), companion),
            ],
        )
    }

    fn layout_change(before: Option<Vec<u8>>, after: Option<Vec<u8>>) -> Result<Change, String> {
        if before == after {
            return Err("There are no project layout changes to save.".into());
        }
        for data in [before.as_deref(), after.as_deref()].into_iter().flatten() {
            if data.len() > LAYOUT_LIMIT || std::str::from_utf8(data).is_err() {
                return Err(LAYOUT_TEXT.into());
            }
        }
        Ok(Change {
            path: LAYOUT.into(),
            before,
            after,
        })
    }

    // Only the constructors above validate or derive project filenames.
    fn review(
        root: &Path,
        changes: Vec<Change>,
        dependencies: Vec<Dependency>,
    ) -> Result<Self, String> {
        let dir = Directory::open(root).map_err(|_| UNSAFE)?;
        let mut original = Vec::new();
        let mut executable = Vec::new();
        for change in &changes {
            let tag = check(&dir, &change.path, change.before.as_deref(), true)?;
            executable.push(tag.as_ref().is_some_and(|id| id.executable));
            original.push(tag);
        }
        let mut transaction = Self {
            root: root.to_owned(),
            changes,
            dependencies,
            original,
            executable,
            digest: String::new(),
            modules: None,
            layout: None,
        };
        transaction.digest = transaction.seal(&dir)?;
        Ok(transaction)
    }

    /// Management replaces existing modules. Keep the same guard on
    /// the inverse returned by commit. Creations use their own checks.
    pub(crate) fn with_modules(mut self, modules: ModuleNames) -> Self {
        self.modules = Some(modules);
        self
    }

    fn verify_modules(&self, dir: &Directory) -> Result<(), String> {
        if let Some(inputs) = &self.layout {
            if LayoutInputs::scan(&self.root, &inputs.settings, |_| Ok(()))? != inputs.stamp {
                return Err(STALE.into());
            }
        }
        if let Some(modules) = &self.modules {
            dir.verify_modules(modules).map_err(|_| {
                if modules.sketch.as_ref().is_some_and(|(_, imports)| imports.sqlite) {
                    "A project name changed or the SQLite database or a sidecar already exists. Choose an unused module name for a new collection. Existing data stays untouched."
                } else {
                    STALE
                }
            })?;
        }
        Ok(())
    }

    pub fn changes(&self) -> &[Change] {
        &self.changes
    }

    /// Use the exact layout bound to a Python change for its effects and history.
    /// An absent file is a reviewed dependency, distinct from no dependency.
    pub(crate) fn reviewed_layout(&self) -> Result<Option<&[u8]>, String> {
        self.dependencies
            .iter()
            .find(|(path, _)| path == Path::new(LAYOUT))
            .map(|(_, bytes)| bytes.as_deref())
            .ok_or_else(|| STALE.into())
    }

    pub fn digest(&self) -> &str {
        &self.digest
    }

    // Check the original inputs before revealing their contents in a new
    // undo review. The commit still repeats verification under the lock.
    pub(crate) fn verify_current(&self) -> Result<(), String> {
        let dir = Directory::open(&self.root).map_err(|_| UNSAFE)?;
        if self.seal(&dir)? != self.digest {
            return Err(STALE.into());
        }
        Ok(())
    }

    // Include both the bytes and identity of every dependency. Boundaries
    // distinguish absent, empty and adjacent byte strings.
    fn seal(&self, dir: &Directory) -> Result<String, String> {
        fn add(hash: &mut Sha256, bytes: &[u8]) {
            hash.update((bytes.len() as u64).to_le_bytes());
            hash.update(bytes);
        }
        fn content(hash: &mut Sha256, bytes: Option<&[u8]>) {
            hash.update([u8::from(bytes.is_some())]);
            if let Some(data) = bytes {
                add(hash, data);
            }
        }
        self.verify_modules(dir)?;
        let mut hash = Sha256::new();
        hash.update(b"GuiBuilder group 1");
        add(&mut hash, self.root.as_os_str().as_encoded_bytes());
        hash.update(dir.identity()?);
        if let Some(inputs) = &self.layout {
            hash.update(b"project layout");
            hash.update(inputs.stamp);
        }
        for (i, change) in self.changes.iter().enumerate() {
            hash.update([b'C', u8::from(self.executable[i])]);
            add(&mut hash, change.path.as_os_str().as_encoded_bytes());
            content(&mut hash, change.before.as_deref());
            content(&mut hash, change.after.as_deref());
            let current = check(dir, &change.path, change.before.as_deref(), true)?;
            if self.original[i] != current {
                return Err(STALE.into());
            }
            if let Some(tag) = current {
                hash.update(tag.bytes);
            }
        }
        for (path, data) in &self.dependencies {
            hash.update(b"D");
            add(&mut hash, path.as_os_str().as_encoded_bytes());
            content(&mut hash, data.as_deref());
            if let Some(tag) = check(dir, path, data.as_deref(), false)? {
                hash.update(tag.bytes);
            }
        }
        Ok(format!("{:x}", hash.finalize()))
    }

    /// Commit only after checking the reviewed digest. The returned inverse
    /// is a new proposal and requires its own review before undo or redo.
    pub fn commit(mut self) -> Result<Self, String> {
        self.commit_in_place()?;
        Ok(self)
    }

    /// Keep a pending inverse available after a refused write. On success
    /// this becomes the opposite transaction, requiring a new review.
    pub(crate) fn commit_in_place(&mut self) -> Result<(), String> {
        self.commit_with(|_| Ok(()))
    }

    #[cfg(test)]
    pub(crate) fn interrupt_after_first_file(mut self) -> ! {
        let _ = self.commit_with(|index| {
            if index == 1 {
                std::process::exit(62);
            }
            Ok(())
        });
        panic!("did not reach the first publication")
    }

    fn commit_with(
        &mut self,
        mut between: impl FnMut(usize) -> Result<(), String>,
    ) -> Result<(), String> {
        let dir = Directory::open(&self.root).map_err(|_| UNSAFE)?;
        let _lock = dir.lock().map_err(|_| BUSY)?;
        // Nested source writers use their own directory locks. Acquire the
        // reviewed set in path order without blocking or writing to sources.
        let mut locks = Vec::new();
        if let Some(inputs) = &self.layout {
            for path in &inputs.folders {
                let parent = Directory::open(&self.root.join(path)).map_err(|_| STALE)?;
                locks.push(parent.lock().map_err(|_| BUSY)?);
            }
        }
        dir.require_clear()?;
        if self.seal(&dir)? != self.digest {
            return Err(STALE.into());
        }
        let mut nonce = [0; 16];
        getrandom::fill(&mut nonce).map_err(|_| WRITE)?;
        let name = format!(".guibuilder-{:032x}.recovery", u128::from_be_bytes(nonce));
        let folder = dir.create_folder(&name).map_err(|_| WRITE)?;
        let mut slots = (0..self.changes.len()).map(Slot::new).collect::<Vec<_>>();
        let manifest = self.manifest(&slots);
        let result = self.publish(&dir, &folder, &mut slots, &manifest, &mut between);
        let recover = || {
            format!("Check the project files and {name} before continuing. Use the grouped save recovery instructions.")
        };
        if result.is_err() && !self.rollback(&dir, &folder, &mut slots) {
            return Err(recover());
        }
        // Do not recursively delete a directory or consume an on-disk plan.
        let review = Path::new(MANIFEST);
        check(&folder, review, Some(manifest.as_bytes()), true).map_err(|_| recover())?;
        for (i, slot) in slots.iter().enumerate() {
            let change = &self.changes[i];
            if slot.moved && result.is_ok() {
                folder
                    .discard(&slot.prior, &change.before, &self.original[i])
                    .map_err(|_| recover())?;
            }
            if slot.identity.is_some() && result.is_err() {
                let path = if slot.installed {
                    &slot.retracted
                } else {
                    &slot.staged
                };
                folder
                    .discard(path, &change.after, &slot.identity)
                    .map_err(|_| recover())?;
            }
        }
        folder.unlink(review).map_err(|_| recover())?;
        drop(folder);
        dir.remove_folder(&name)
            .and_then(|_| dir.sync())
            .map_err(|_| recover())?;
        result?;
        // After publication the old digest must never authorize an inverse,
        // even if a concurrent edit prevents sealing the new one.
        self.digest.clear();
        for (i, change) in self.changes.iter_mut().enumerate() {
            std::mem::swap(&mut change.before, &mut change.after);
            self.original[i] = slots[i].identity.take();
        }
        // The caller installs dependencies before importers. Withdraw
        // importers first on undo. Redo restores the original order.
        self.changes.reverse();
        self.executable.reverse();
        self.original.reverse();
        self.digest = self.seal(&dir).map_err(|_| {
            "Changes saved. Reopen the project because another edit prevented undo."
        })?;
        Ok(())
    }

    fn manifest(&self, slots: &[Slot]) -> String {
        let hash = |data: &Option<Vec<u8>>| {
            data.as_ref()
                .map(|bytes| format!("{:x}", Sha256::digest(bytes)))
        };
        let entries = self
            .changes
            .iter()
            .enumerate()
            .map(|(i, c)| {
                json!({
                    "file": c.path, "original": slots[i].prior, "staged": slots[i].staged,
                    "before": hash(&c.before), "after": hash(&c.after)
                })
            })
            .collect::<Vec<_>>();
        json!({"version":1,"changes":entries}).to_string()
    }

    fn publish(
        &self,
        dir: &Directory,
        folder: &Directory,
        slots: &mut [Slot],
        manifest: &str,
        between: &mut impl FnMut(usize) -> Result<(), String>,
    ) -> Result<(), String> {
        folder.write(Path::new(MANIFEST), manifest.as_bytes(), false)?;
        for (i, change) in self.changes.iter().enumerate() {
            if let Some(data) = &change.after {
                let slot = &mut slots[i];
                folder.write(&slot.staged, data, self.executable[i])?;
                slot.identity = check(folder, &slot.staged, Some(data), true)?;
            }
        }
        folder.sync().and_then(|_| dir.sync()).map_err(|_| WRITE)?;
        between(0)?;
        if dir.identity()? != Directory::open(&self.root).map_err(|_| STALE)?.identity()?
            || self.seal(dir)? != self.digest
        {
            return Err(STALE.into());
        }
        for (i, change) in self.changes.iter().enumerate() {
            let slot = &mut slots[i];
            if change.before.is_some() {
                if check(dir, &change.path, change.before.as_deref(), true)? != self.original[i] {
                    return Err(STALE.into());
                }
                dir.transfer(&change.path, folder, &slot.prior, Destination::Recovery)
                    .map_err(|_| STALE)?;
                slot.moved = true;
                if check(folder, &slot.prior, change.before.as_deref(), true)? != self.original[i] {
                    return Err(STALE.into());
                }
            }
            if change.after.is_some() {
                if !folder.matches(&slot.staged, &change.after, &slot.identity) {
                    return Err(STALE.into());
                }
                folder
                    .transfer(&slot.staged, dir, &change.path, Destination::Project)
                    .map_err(|_| STALE)?;
                slot.installed = true;
            }
            folder.sync().and_then(|_| dir.sync()).map_err(|_| WRITE)?;
            between(i + 1)?;
        }
        // Recheck nonparticipating inputs and every published file before
        // discarding displaced bytes. Editors outside the lock may still race.
        self.verify_modules(dir)?;
        for (path, data) in &self.dependencies {
            check(dir, path, data.as_deref(), false)?;
        }
        if dir.identity()? != Directory::open(&self.root).map_err(|_| STALE)?.identity()? {
            return Err(STALE.into());
        }
        for (i, change) in self.changes.iter().enumerate() {
            let slot = &slots[i];
            if check(dir, &change.path, change.after.as_deref(), true)? != slot.identity
                || (slot.moved
                    && check(folder, &slot.prior, change.before.as_deref(), true)?
                        != self.original[i])
            {
                return Err(STALE.into());
            }
        }
        Ok(())
    }

    fn rollback(&self, dir: &Directory, folder: &Directory, slots: &mut [Slot]) -> bool {
        let mut restored = true;
        for (i, change) in self.changes.iter().enumerate().rev() {
            let slot = &slots[i];
            if slot.installed
                && (!dir.matches(&change.path, &change.after, &slot.identity)
                    || dir
                        .transfer(&change.path, folder, &slot.retracted, Destination::Recovery)
                        .is_err()
                    || !folder.matches(&slot.retracted, &change.after, &slot.identity))
            {
                restored = false;
                continue;
            }
            if slot.moved
                && (!folder.matches(&slot.prior, &change.before, &self.original[i])
                    || folder
                        .transfer(&slot.prior, dir, &change.path, Destination::Project)
                        .is_err())
            {
                restored = false;
            }
        }
        dir.sync().is_ok() && folder.sync().is_ok() && restored
    }
}

// Where no-replace rename is unavailable, only private recovery slots
// may use rename. Publication and restoration must never clobber a file.
enum Destination {
    Project,
    Recovery,
}

struct Slot {
    staged: PathBuf,
    prior: PathBuf,
    retracted: PathBuf,
    identity: Option<Identity>,
    moved: bool,
    installed: bool,
}
impl Slot {
    fn new(index: usize) -> Self {
        Self {
            staged: format!("{index}.new").into(),
            prior: format!("{index}.old").into(),
            retracted: format!("{index}.retracted").into(),
            identity: None,
            moved: false,
            installed: false,
        }
    }
}

/// A directory launch also sees nested projects, including folders where a
/// crash left no source files. Match hug discovery exclusions. Never open a
/// manifest, read a staging file or accept a path from a recovery record.
pub fn pending(root: &Path, recursive: bool) -> Result<Vec<String>, String> {
    let mut names = Vec::new();
    let mut paths = vec![PathBuf::new()];
    while let Some(prefix) = paths.pop() {
        let dir = Directory::open(&root.join(&prefix)).map_err(|_| UNSAFE)?;
        for (name, entry) in dir.entries(recursive, false).map_err(|_| UNSAFE)? {
            let path = prefix.join(name);
            match entry {
                Entry::Project => paths.push(path),
                Entry::Module => (),
                Entry::Group | Entry::Stage => names.push(path.to_string_lossy().into_owned()),
            }
        }
    }
    names.sort();
    Ok(names)
}

#[derive(PartialEq, Eq)]
enum Entry {
    Project,
    Module,
    Group,
    Stage,
}

fn candidate(name: &OsStr, recursive: bool) -> Option<Entry> {
    if let Some((_, suffix)) = name
        .to_str()
        .and_then(|s| s.strip_prefix(".guibuilder-"))
        .and_then(|s| s.split_once('.'))
        .filter(|(id, _)| id.len() == 32 && id.bytes().all(|b| b.is_ascii_hexdigit()))
    {
        return match suffix {
            "recovery" => Some(Entry::Group),
            "tmp" => Some(Entry::Stage),
            _ => None,
        };
    }
    (recursive
        && !name.as_encoded_bytes().starts_with(b".")
        && !matches!(
            name.to_str(),
            Some("__pycache__" | "node_modules" | "build" | "dist")
        ))
    .then_some(Entry::Project)
}

impl Directory {
    fn require_clear(&self) -> Result<(), String> {
        if self.entries(false, false).map_err(|_| UNSAFE)?.is_empty() {
            Ok(())
        } else {
            Err(RECOVERY.into())
        }
    }
}

#[derive(PartialEq, Eq)]
struct Identity {
    bytes: [u8; 32],
    executable: bool,
}

fn check(
    dir: &Directory,
    path: &Path,
    expected: Option<&[u8]>,
    write: bool,
) -> Result<Option<Identity>, String> {
    let mut file = match dir.read(path) {
        Ok(file) => file,
        Err(e) if e.kind() == io::ErrorKind::NotFound && expected.is_none() => return Ok(None),
        Err(_) => return Err(STALE.into()),
    };
    let bytes = expected.ok_or(STALE)?;
    let meta = file.metadata().map_err(|_| UNSAFE)?;
    if !meta.is_file() || (write && meta.permissions().readonly()) {
        return Err(UNSAFE.into());
    }
    let tag = identify(&meta, write)?;
    if meta.len() != bytes.len() as u64 {
        return Err(STALE.into());
    }
    let mut buf = [0; 8192];
    for chunk in bytes.chunks(buf.len()) {
        let piece = &mut buf[..chunk.len()];
        file.read_exact(piece).map_err(|_| STALE)?;
        if piece != chunk {
            return Err(STALE.into());
        }
    }
    if file.read(&mut buf[..1]).map_err(|_| STALE)? != 0 {
        return Err(STALE.into());
    }
    Ok(Some(tag))
}

pub(crate) use platform::check_locked;
use platform::{identify, Directory};

impl Directory {
    fn write(&self, path: &Path, data: &[u8], executable: bool) -> Result<(), String> {
        let mut file = self.create(path, executable).map_err(|_| WRITE)?;
        file.write_all(data)
            .and_then(|_| file.sync_all())
            .map_err(|_| WRITE.into())
    }

    fn matches(&self, path: &Path, data: &Option<Vec<u8>>, identity: &Option<Identity>) -> bool {
        matches!(check(self,path,data.as_deref(),true),Ok(ref actual) if actual == identity)
    }

    fn discard(
        &self,
        path: &Path,
        data: &Option<Vec<u8>>,
        identity: &Option<Identity>,
    ) -> io::Result<()> {
        if !self.matches(path, data, identity) {
            return Err(io::ErrorKind::InvalidData.into());
        }
        self.unlink(path)
    }
}

#[cfg(unix)]
mod platform {
    use super::*;
    use rustix::fs::{openat, unlinkat, AtFlags, Mode, OFlags};
    use std::os::unix::fs::MetadataExt;

    const DIRECTORY: OFlags = OFlags::RDONLY
        .union(OFlags::DIRECTORY)
        .union(OFlags::NOFOLLOW)
        .union(OFlags::CLOEXEC);
    // Explicit unlock matters when another thread forks while we hold the
    // lock. The child may briefly share this descriptor until exec.
    pub(super) struct Lock(File);
    impl Drop for Lock {
        fn drop(&mut self) {
            let _ = self.0.unlock();
        }
    }

    pub(super) struct Directory(File);
    pub(crate) fn check_locked(file: &File) -> Result<(), String> {
        Directory(file.try_clone().map_err(|_| UNSAFE)?).require_clear()
    }

    pub(super) fn identify(meta: &fs::Metadata, write: bool) -> Result<Identity, String> {
        if meta.nlink() != 1 || (write && meta.mode() & 0o6200 != 0o200) {
            return Err(UNSAFE.into());
        }
        let bytes = Sha256::new()
            .chain_update(meta.dev().to_le_bytes())
            .chain_update(meta.ino().to_le_bytes())
            .chain_update(meta.mode().to_le_bytes())
            .finalize()
            .into();
        Ok(Identity {
            bytes,
            executable: meta.mode() & 0o100 != 0,
        })
    }

    impl Directory {
        pub(super) fn open(path: &Path) -> io::Result<Self> {
            if !path.is_absolute() || path.canonicalize()? != path {
                return Err(io::ErrorKind::InvalidInput.into());
            }
            let mut dir = File::open("/")?;
            for part in path.iter().skip(1) {
                dir = openat(&dir, part, DIRECTORY, Mode::empty())?.into();
            }
            Ok(Self(dir))
        }

        pub(super) fn identity(&self) -> Result<[u8; 32], String> {
            let meta = self.0.metadata().map_err(|_| UNSAFE)?;
            Ok(Sha256::new()
                .chain_update(meta.dev().to_le_bytes())
                .chain_update(meta.ino().to_le_bytes())
                .finalize()
                .into())
        }

        pub(super) fn lock(&self) -> io::Result<Lock> {
            let lock: File = openat(&self.0, ".", DIRECTORY, Mode::empty())?.into();
            lock.try_lock()?;
            Ok(Lock(lock))
        }

        pub(super) fn verify_modules(&self, modules: &ModuleNames) -> io::Result<()> {
            use rustix::fs::{statat, FileType};
            use std::os::unix::ffi::OsStrExt;
            for entry in rustix::fs::Dir::read_from(&self.0)? {
                let entry = entry?;
                let name = OsStr::from_bytes(entry.file_name().to_bytes());
                if !modules.permits(name, || {
                    let info = statat(&self.0, name, AtFlags::SYMLINK_NOFOLLOW).ok()?;
                    match FileType::from_raw_mode(info.st_mode) {
                        FileType::Directory => Some(super::FileKind::Directory),
                        FileType::RegularFile => Some(super::FileKind::Regular {
                            executable: info.st_mode & 0o111 != 0,
                        }),
                        _ => None,
                    }
                }) {
                    return Err(io::ErrorKind::InvalidData.into());
                }
            }
            Ok(())
        }

        pub(super) fn entries(
            &self,
            recursive: bool,
            modules: bool,
        ) -> io::Result<Vec<(OsString, Entry)>> {
            use rustix::fs::{statat, FileType};
            use std::os::unix::ffi::OsStrExt;
            let mut names = Vec::new();
            for entry in rustix::fs::Dir::read_from(&self.0)? {
                let entry = entry?;
                let name = std::ffi::OsStr::from_bytes(entry.file_name().to_bytes());
                let Some(entry_kind) = candidate(name, recursive) else {
                    continue;
                };
                let kind = match entry.file_type() {
                    FileType::Unknown => FileType::from_raw_mode(
                        statat(&self.0, name, AtFlags::SYMLINK_NOFOLLOW)?.st_mode,
                    ),
                    kind => kind,
                };
                if modules
                    && entry_kind == Entry::Project
                    && kind == FileType::RegularFile
                    && Path::new(name).extension().is_some_and(|e| e == "py")
                {
                    names.push((name.to_owned(), Entry::Module));
                    continue;
                }
                let expected = if entry_kind == Entry::Stage {
                    FileType::RegularFile
                } else {
                    FileType::Directory
                };
                if kind != expected {
                    continue;
                }
                if entry_kind == Entry::Project {
                    let child = openat(&self.0, name, DIRECTORY, Mode::empty())?;
                    match statat(&child, "pyvenv.cfg", AtFlags::SYMLINK_NOFOLLOW) {
                        Ok(_) => continue,
                        Err(rustix::io::Errno::NOENT) => (),
                        Err(e) => return Err(e.into()),
                    }
                }
                names.push((name.to_owned(), entry_kind));
            }
            Ok(names)
        }

        pub(super) fn create_folder(&self, name: &str) -> io::Result<Self> {
            rustix::fs::mkdirat(&self.0, name, Mode::RWXU)?;
            let file = openat(&self.0, name, DIRECTORY, Mode::empty())?;
            rustix::fs::fchmod(&file, Mode::RWXU)?;
            Ok(Self(file.into()))
        }

        pub(super) fn create(&self, path: &Path, executable: bool) -> io::Result<File> {
            let mode = if executable {
                Mode::RWXU
            } else {
                Mode::RUSR | Mode::WUSR
            };
            let file = openat(
                &self.0,
                path,
                OFlags::WRONLY | OFlags::CREATE | OFlags::EXCL | OFlags::CLOEXEC,
                mode,
            )?;
            rustix::fs::fchmod(&file, mode)?;
            Ok(file.into())
        }

        pub(super) fn read(&self, path: &Path) -> io::Result<File> {
            Ok(openat(
                &self.0,
                path,
                OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::NONBLOCK | OFlags::CLOEXEC,
                Mode::empty(),
            )?
            .into())
        }

        pub(super) fn unlink(&self, path: &Path) -> io::Result<()> {
            Ok(unlinkat(&self.0, path, AtFlags::empty())?)
        }

        pub(super) fn remove_folder(&self, name: &str) -> io::Result<()> {
            Ok(unlinkat(&self.0, name, AtFlags::REMOVEDIR)?)
        }

        pub(super) fn transfer(
            &self,
            from: &Path,
            to: &Directory,
            path: &Path,
            _destination: Destination,
        ) -> io::Result<()> {
            #[cfg(any(target_os = "linux", target_os = "macos"))]
            rustix::fs::renameat_with(
                &self.0,
                from,
                &to.0,
                path,
                rustix::fs::RenameFlags::NOREPLACE,
            )?;
            #[cfg(not(any(target_os = "linux", target_os = "macos")))]
            {
                if matches!(_destination, Destination::Project) {
                    rustix::fs::linkat(&self.0, from, &to.0, path, AtFlags::empty())?;
                    self.unlink(from)?;
                } else {
                    // Capture a public name in the private recovery directory
                    // in one operation, even when no-replace rename is absent.
                    if !matches!(to.read(path),Err(e) if e.kind()==io::ErrorKind::NotFound) {
                        return Err(io::ErrorKind::AlreadyExists.into());
                    }
                    rustix::fs::renameat(&self.0, from, &to.0, path)?;
                }
            }
            Ok(())
        }

        pub(super) fn sync(&self) -> io::Result<()> {
            self.0.sync_all()
        }
    }
}

#[cfg(not(unix))]
mod platform {
    use super::*;
    #[cfg(windows)]
    use std::os::windows::fs::{MetadataExt, OpenOptionsExt};

    pub(super) struct Directory(PathBuf, #[cfg(windows)] File);

    pub(crate) fn check_locked(path: &Path) -> Result<(), String> {
        Directory::open(path).map_err(|_| UNSAFE)?.require_clear()
    }

    fn regular(meta: &fs::Metadata) -> io::Result<()> {
        #[cfg(windows)]
        if meta.file_attributes() & 0x400 != 0 {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        if meta.is_symlink() {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        Ok(())
    }

    fn id(meta: &fs::Metadata) -> [u8; 32] {
        let mut hash = Sha256::new();
        #[cfg(windows)]
        hash.update(meta.creation_time().to_le_bytes());
        hash.update([u8::from(meta.permissions().readonly())]);
        hash.finalize().into()
    }

    pub(super) fn identify(meta: &fs::Metadata, _: bool) -> Result<Identity, String> {
        regular(meta).map_err(|_| UNSAFE)?;
        Ok(Identity {
            bytes: id(meta),
            executable: false,
        })
    }

    impl Directory {
        pub(super) fn open(path: &Path) -> io::Result<Self> {
            if !path.is_absolute() || path.canonicalize()? != path || !path.is_dir() {
                return Err(io::ErrorKind::InvalidInput.into());
            }
            for parent in path.ancestors() {
                regular(&fs::symlink_metadata(parent)?)?;
            }
            #[cfg(windows)]
            {
                // Pin the directory against deletion or replacement.
                let handle = File::options()
                    .read(true)
                    .share_mode(3)
                    .custom_flags(0x0200_0000 | 0x0020_0000)
                    .open(path)?;
                regular(&handle.metadata()?)?;
                Ok(Self(path.to_owned(), handle))
            }
            #[cfg(not(windows))]
            Ok(Self(path.to_owned()))
        }

        pub(super) fn identity(&self) -> Result<[u8; 32], String> {
            #[cfg(windows)]
            let meta = self.1.metadata().map_err(|_| UNSAFE)?;
            #[cfg(not(windows))]
            let meta = fs::symlink_metadata(&self.0).map_err(|_| UNSAFE)?;
            Ok(id(&meta))
        }

        pub(super) fn lock(&self) -> io::Result<File> {
            let mut options = File::options();
            options.write(true).create_new(true);
            #[cfg(windows)]
            options.custom_flags(0x0400_0000);
            options.open(self.0.join(".guibuilder.lock"))
        }

        pub(super) fn verify_modules(&self, modules: &ModuleNames) -> io::Result<()> {
            for entry in fs::read_dir(&self.0)? {
                let entry = entry?;
                if !modules.permits(&entry.file_name(), || {
                    let kind = entry.file_type().ok()?;
                    if kind.is_dir() {
                        Some(super::FileKind::Directory)
                    } else if kind.is_file() {
                        Some(super::FileKind::Regular { executable: false })
                    } else {
                        None
                    }
                }) {
                    return Err(io::ErrorKind::InvalidData.into());
                }
            }
            Ok(())
        }

        pub(super) fn entries(
            &self,
            recursive: bool,
            modules: bool,
        ) -> io::Result<Vec<(OsString, Entry)>> {
            let mut names = Vec::new();
            for entry in fs::read_dir(&self.0)? {
                let entry = entry?;
                let name = entry.file_name();
                let Some(entry_kind) = candidate(&name, recursive) else {
                    continue;
                };
                let kind = entry.file_type()?;
                if modules
                    && entry_kind == Entry::Project
                    && kind.is_file()
                    && Path::new(&name).extension().is_some_and(|e| e == "py")
                    && regular(&fs::symlink_metadata(entry.path())?).is_ok()
                {
                    names.push((name, Entry::Module));
                    continue;
                }
                let expected = if entry_kind == Entry::Stage {
                    kind.is_file()
                } else {
                    kind.is_dir()
                };
                let path = entry.path();
                if !expected || regular(&fs::symlink_metadata(&path)?).is_err() {
                    continue;
                }
                if entry_kind == Entry::Project && path.join("pyvenv.cfg").try_exists()? {
                    continue;
                }
                names.push((name, entry_kind));
            }
            Ok(names)
        }

        pub(super) fn create_folder(&self, name: &str) -> io::Result<Self> {
            let path = self.0.join(name);
            fs::create_dir(&path)?;
            Self::open(&path)
        }

        pub(super) fn create(&self, path: &Path, _: bool) -> io::Result<File> {
            File::create_new(self.0.join(path))
        }

        pub(super) fn read(&self, path: &Path) -> io::Result<File> {
            let mut options = File::options();
            options.read(true);
            #[cfg(windows)]
            options.custom_flags(0x0020_0000);
            let f = options.open(self.0.join(path))?;
            regular(&f.metadata()?)?;
            Ok(f)
        }

        pub(super) fn unlink(&self, path: &Path) -> io::Result<()> {
            fs::remove_file(self.0.join(path))
        }

        pub(super) fn remove_folder(&self, name: &str) -> io::Result<()> {
            fs::remove_dir(self.0.join(name))
        }

        pub(super) fn transfer(
            &self,
            from: &Path,
            to: &Directory,
            path: &Path,
            destination: Destination,
        ) -> io::Result<()> {
            // Never replace a project file with rename. Only move an
            // original into a fresh slot inside our private directory.
            if matches!(destination, Destination::Project) {
                fs::hard_link(self.0.join(from), to.0.join(path))?;
                self.unlink(from)
            } else if matches!(fs::symlink_metadata(to.0.join(path)),Err(e) if e.kind()==io::ErrorKind::NotFound)
            {
                fs::rename(self.0.join(from), to.0.join(path))
            } else {
                Err(io::ErrorKind::AlreadyExists.into())
            }
        }

        pub(super) fn sync(&self) -> io::Result<()> {
            Ok(())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const NEW: &[u8] = b"def home(): return 42\n";
    const OLD: &[u8] = b"def quote(): return 1\n";

    fn edit(path: &str, old: Option<&[u8]>, new: Option<&[u8]>) -> Change {
        Change {
            path: path.into(),
            before: old.map(|b| b.to_owned()),
            after: new.map(|b| b.to_owned()),
        }
    }

    fn create(root: &Path) -> Transaction {
        Transaction::prepare(
            root,
            vec![edit("home.py", None, Some(NEW))],
            vec![("quote.py".into(), Some(OLD.to_owned()))],
        )
        .unwrap()
    }

    fn project() -> (tempfile::TempDir, PathBuf) {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        fs::write(root.join("quote.py"), OLD).unwrap();
        (dir, root)
    }

    const FIRST_LAYOUT: &[u8] = b"# keep\r\n[project]\r\nlayout = 'tabs'\r\n";
    const NEXT_LAYOUT: &[u8] = b"# keep\r\n[project]\r\nlayout = 'stack'\r\n";

    fn layout(root: &Path, after: Option<&[u8]>) -> Transaction {
        Transaction::layout(
            root,
            read_layout(root).unwrap(),
            after.map(<[u8]>::to_vec),
            layout_sources(root).unwrap(),
        )
        .unwrap()
    }

    fn promotion(root: &Path, removing: bool) -> Transaction {
        Transaction::prepare(
            root,
            vec![edit(
                "home.py",
                removing.then_some(NEW),
                (!removing).then_some(NEW),
            )],
            vec![("quote.py".into(), Some(OLD.to_vec()))],
        )
        .unwrap()
        .bind_layout()
        .unwrap()
        .with_promotion_layout(if removing { FIRST_LAYOUT } else { NEXT_LAYOUT }.to_vec())
        .unwrap()
    }

    #[test]
    fn promotion_replans_exact_inverse_and_rechecks_every_input() {
        let (_dir, root) = project();
        fs::write(root.join(LAYOUT), FIRST_LAYOUT).unwrap();
        let undo = promotion(&root, false).commit().unwrap();
        assert_eq!(fs::read(root.join("home.py")).unwrap(), NEW);
        assert_eq!(fs::read(root.join(LAYOUT)).unwrap(), NEXT_LAYOUT);
        let fresh = promotion(&root, true);
        assert_eq!(undo.digest(), fresh.digest());
        let redo = fresh.commit().unwrap();
        assert!(!root.join("home.py").exists());
        assert_eq!(fs::read(root.join(LAYOUT)).unwrap(), FIRST_LAYOUT);
        assert_eq!(redo.digest(), promotion(&root, false).digest());
        for file in ["home.hug.toml", "quote.py", LAYOUT] {
            let tx = promotion(&root, false);
            let path = root.join(file);
            let original = fs::read(&path).ok();
            fs::write(&path, b"external").unwrap();
            assert!(tx.commit().is_err());
            assert!(!root.join("home.py").exists());
            assert_eq!(fs::read(&path).unwrap(), b"external");
            match original {
                Some(data) => fs::write(path, data).unwrap(),
                None => fs::remove_file(path).unwrap(),
            }
        }
    }

    #[test]
    fn promotion_requires_one_page_and_its_unchanged_bound_layout() {
        let (_dir, root) = project();
        let bind = || create(&root).bind_layout().unwrap();
        assert!(bind().with_promotion_layout(NEXT_LAYOUT.to_vec()).is_err());
        fs::write(root.join(LAYOUT), FIRST_LAYOUT).unwrap();
        for tx in [
            create(&root),
            bind().bind_layout().unwrap(),
            update(&root).bind_layout().unwrap(),
            Transaction::prepare(&root, vec![edit("quote.py", Some(OLD), Some(NEW))], vec![])
                .unwrap()
                .bind_layout()
                .unwrap(),
        ] {
            assert!(tx.with_promotion_layout(NEXT_LAYOUT.to_vec()).is_err());
        }
        for data in [
            FIRST_LAYOUT.to_vec(),
            vec![0xff],
            vec![b' '; LAYOUT_LIMIT + 1],
        ] {
            assert!(bind().with_promotion_layout(data).is_err());
        }
        let stale = bind();
        fs::write(root.join(LAYOUT), b"external").unwrap();
        assert!(stale.with_promotion_layout(NEXT_LAYOUT.to_vec()).is_err());
        assert_eq!(fs::read(root.join(LAYOUT)).unwrap(), b"external");
        assert!(!root.join("home.py").exists());
    }

    #[test]
    fn promotion_preserves_the_source_inventory_guard() {
        let (_dir, root) = project();
        fs::write(root.join(LAYOUT), FIRST_LAYOUT).unwrap();
        let names = ModuleNames::new(["home.py".to_owned(), "quote.py".to_owned()].iter());
        let tx = create(&root)
            .with_modules(names)
            .bind_layout()
            .unwrap()
            .with_promotion_layout(NEXT_LAYOUT.to_vec())
            .unwrap();
        let mut undo = tx.commit().unwrap();
        fs::write(root.join("other.py"), b"import home").unwrap();
        assert!(undo.commit_in_place().is_err());
        assert_eq!(fs::read(root.join("home.py")).unwrap(), NEW);
        assert_eq!(fs::read(root.join(LAYOUT)).unwrap(), NEXT_LAYOUT);
    }

    #[test]
    fn promotion_rolls_back_both_directions_and_preserves_external_edits() {
        for removing in [false, true] {
            for (fail, outside) in [(0, false), (1, false), (2, false), (2, true)] {
                let (_dir, root) = project();
                fs::write(root.join(LAYOUT), FIRST_LAYOUT).unwrap();
                if removing {
                    promotion(&root, false).commit().unwrap();
                }
                let mut tx = promotion(&root, removing);
                let result = tx.commit_with(|step| {
                    if step == fail {
                        if outside {
                            fs::write(root.join(LAYOUT), b"external").unwrap();
                        }
                        return Err("stop".into());
                    }
                    Ok(())
                });
                assert!(result.is_err());
                assert_eq!(
                    fs::read(root.join("home.py")).ok().as_deref(),
                    removing.then_some(NEW)
                );
                let before = if removing { NEXT_LAYOUT } else { FIRST_LAYOUT };
                let folders = pending(&root, false).unwrap();
                if outside {
                    assert_eq!(folders.len(), 1);
                    let folder = root.join(&folders[0]);
                    let manifest = fs::read_to_string(folder.join(MANIFEST)).unwrap();
                    assert!(manifest.contains("home.py") && manifest.contains(LAYOUT));
                    let prior = if removing { "0.old" } else { "1.old" };
                    assert_eq!(fs::read(folder.join(prior)).unwrap(), before);
                    assert_eq!(fs::read(root.join(LAYOUT)).unwrap(), b"external");
                } else {
                    assert!(folders.is_empty());
                    assert_eq!(fs::read(root.join(LAYOUT)).unwrap(), before);
                }
            }
        }
    }

    #[test]
    fn layout_projection_respects_discovery_and_includes_unexported_modules() {
        let (_dir, root) = project();
        for folder in [
            "nested",
            "nested/more",
            "nested/.hidden",
            "nested/build",
            "dist",
            "venv",
            "__pycache__",
            "node_modules",
        ] {
            fs::create_dir(root.join(folder)).unwrap();
            fs::write(root.join(folder).join("quote.py"), OLD).unwrap();
        }
        fs::write(root.join("venv/pyvenv.cfg"), b"").unwrap();
        fs::write(root.join(".private.py"), OLD).unwrap();
        fs::write(root.join("nested/helper.py"), b"VALUE = 1\n").unwrap();
        fs::write(root.join("nested/hug.layout.toml"), b"unrelated").unwrap();
        let before = fs::read_dir(&root).unwrap().count();
        assert_eq!(read_layout(&root).unwrap(), None);
        let inputs = layout_sources(&root).unwrap();
        let modules = inputs
            .iter()
            .map(|(path, _)| path.as_path())
            .collect::<Vec<_>>();
        assert_eq!(
            modules,
            [
                "nested/helper.py",
                "nested/more/quote.py",
                "nested/quote.py",
                "quote.py"
            ]
            .map(Path::new)
        );
        let symbols = hug_source::discover(&root).unwrap();
        assert_eq!(symbols.len(), 3);
        assert!(symbols
            .iter()
            .all(|s| modules.contains(&s.path.strip_prefix(&root).unwrap())));
        let review = layout(&root, Some(FIRST_LAYOUT));
        assert_eq!(review.changes().len(), 1);
        assert_eq!(review.changes()[0].path, Path::new("hug.layout.toml"));
        assert_eq!(review.digest(), layout(&root, Some(FIRST_LAYOUT)).digest());
        assert_eq!(fs::read_dir(&root).unwrap().count(), before);
        review.commit().unwrap();
        assert_eq!(
            fs::read(root.join("nested/hug.layout.toml")).unwrap(),
            b"unrelated"
        );
        assert_eq!(layout_sources(&root).unwrap(), inputs);
    }

    #[test]
    fn layout_create_edit_delete_and_inverse_preserve_exact_bytes() {
        let (_dir, root) = project();
        fs::write(root.join("quote.hug.toml"), b"# field settings").unwrap();
        let create = layout(&root, Some(FIRST_LAYOUT));
        let mut inverse = create.commit().unwrap();
        assert_eq!(read_layout(&root).unwrap().as_deref(), Some(FIRST_LAYOUT));
        inverse.commit_in_place().unwrap();
        assert_eq!(read_layout(&root).unwrap(), None);
        inverse.commit_in_place().unwrap();
        let inverse = layout(&root, Some(NEXT_LAYOUT)).commit().unwrap();
        assert_eq!(read_layout(&root).unwrap().as_deref(), Some(NEXT_LAYOUT));
        inverse.commit().unwrap();
        assert_eq!(read_layout(&root).unwrap().as_deref(), Some(FIRST_LAYOUT));
        let inverse = layout(&root, None).commit().unwrap();
        assert_eq!(read_layout(&root).unwrap(), None);
        inverse.commit().unwrap();
        assert_eq!(read_layout(&root).unwrap().as_deref(), Some(FIRST_LAYOUT));
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), OLD);
        assert_eq!(
            fs::read(root.join("quote.hug.toml")).unwrap(),
            b"# field settings"
        );
        assert!(pending(&root, true).unwrap().is_empty());
    }

    #[test]
    fn layout_rejects_unreviewed_paths_missing_sources_and_invalid_text() {
        let (_dir, root) = project();
        let review = |files| Transaction::layout(&root, None, Some(FIRST_LAYOUT.to_vec()), files);
        assert!(review(vec![]).is_err());
        for extra in [
            "quote.py",
            "../quote.py",
            "hug.layout.toml",
            "x.toml",
            "extra.py",
            "nested/quote.py",
        ] {
            let mut files = layout_sources(&root).unwrap();
            files.push((extra.into(), None));
            assert!(review(files).is_err(), "{extra}");
        }
        assert!(
            Transaction::prepare(&root, vec![edit(LAYOUT, None, Some(FIRST_LAYOUT))], vec![])
                .is_err()
        );
        let files = layout_sources(&root).unwrap();
        assert!(Transaction::layout(&root, None, None, files.clone()).is_err());
        let path = root.join(LAYOUT);
        for invalid in [vec![0xff], vec![b' '; LAYOUT_LIMIT + 1]] {
            assert!(
                Transaction::layout(&root, None, Some(invalid.clone()), files.clone()).is_err()
            );
            fs::write(&path, &invalid).unwrap();
            assert!(read_layout(&root).is_err());
            assert!(
                Transaction::layout(&root, Some(invalid.clone()), None, files.clone()).is_err()
            );
            assert_eq!(fs::read(&path).unwrap(), invalid);
            fs::remove_file(&path).unwrap();
        }
        fs::write(&path, vec![b' '; LAYOUT_LIMIT]).unwrap();
        assert_eq!(read_layout(&root).unwrap().unwrap().len(), LAYOUT_LIMIT);
        fs::write(root.join("nested.py"), [0xff]).unwrap();
        assert!(layout_sources(&root).is_err());
        File::create(root.join("nested.py"))
            .unwrap()
            .set_len(PROJECT_LIMIT as u64)
            .unwrap();
        assert!(layout_sources(&root).is_err());
    }

    #[test]
    fn layout_follows_discovery_and_rechecks_ignored_modules_before_save_and_undo() {
        for undo in [false, true] {
            let (_dir, root) = project();
            fs::write(root.join("_private.py"), [0xff]).unwrap();
            fs::write(root.join("test_quote.py"), [0xff]).unwrap();
            fs::write(root.join("extra.py"), NEW).unwrap();
            let ignore = root.join(".hugignore");
            fs::write(&ignore, "extra.py\n").unwrap();
            assert_eq!(
                layout_sources(&root).unwrap(),
                vec![("quote.py".into(), Some(OLD.to_vec()))]
            );
            let review = layout(&root, Some(FIRST_LAYOUT));
            let review = if undo {
                review.commit().unwrap()
            } else {
                review
            };
            fs::remove_file(ignore).unwrap();
            assert!(review.commit().is_err());
            assert_eq!(
                read_layout(&root).unwrap().as_deref(),
                undo.then_some(FIRST_LAYOUT)
            );
        }
    }

    #[test]
    fn layout_refuses_new_exclusions_on_save_and_undo() {
        for undo in [false, true] {
            for (path, rules) in [
                (".hugignore", "pkg/extra.py"),
                ("pkg/.hugignore", "extra.py"),
                (
                    "pyproject.toml",
                    "[tool.hug.discovery]\nexclude=['pkg/extra.py']",
                ),
                ("pyproject.toml", "[tool.hug.discovery]\nmax_depth=0"),
                ("pyproject.toml", "[tool.hug.discovery]\nstop=['pkg/']"),
            ] {
                let (_dir, root) = project();
                fs::create_dir(root.join("pkg")).unwrap();
                fs::write(root.join("pkg/extra.py"), NEW).unwrap();
                fs::create_dir(root.join("pkg/sub")).unwrap();
                fs::write(root.join("pkg/sub/deep.py"), NEW).unwrap();
                let review = layout(&root, Some(FIRST_LAYOUT));
                let review = if undo {
                    review.commit().unwrap()
                } else {
                    review
                };
                fs::write(root.join(path), rules).unwrap();
                assert!(review.commit().is_err(), "{path} {rules}");
                assert_eq!(
                    read_layout(&root).unwrap().as_deref(),
                    undo.then_some(FIRST_LAYOUT)
                );
            }
        }
    }

    #[test]
    fn layout_discovery_errors_keep_configuration_private() {
        let (_dir, root) = project();
        fs::write(root.join("pyproject.toml"), "private_value = [").unwrap();
        let error = layout_sources(&root).unwrap_err();
        assert!(error.contains("Check pyproject.toml"));
        assert!(!error.contains("private_value"));
        assert!(!error.contains(root.to_str().unwrap()));
    }

    #[test]
    fn layout_requires_current_nested_membership_and_companions_on_save_and_undo() {
        for undo in [false, true] {
            for external in [
                "nested/quote.py",
                "nested/helper.py",
                "other/new.py",
                "new.py",
                "nested/quote.hug.toml",
                "nested/pyvenv.cfg",
                LAYOUT,
            ] {
                let (_dir, root) = project();
                fs::create_dir(root.join("nested")).unwrap();
                fs::create_dir(root.join("other")).unwrap();
                fs::write(root.join("nested/quote.py"), OLD).unwrap();
                let mut files = layout_sources(&root).unwrap();
                files.push(("nested/quote.hug.toml".into(), None));
                let op =
                    Transaction::layout(&root, None, Some(FIRST_LAYOUT.to_vec()), files).unwrap();
                let op = if undo { op.commit().unwrap() } else { op };
                fs::write(root.join(external), NEW).unwrap();
                assert!(op.verify_current().is_err(), "{external} undo={undo}");
                assert!(op.commit().is_err(), "{external} undo={undo}");
                assert_eq!(fs::read(root.join(external)).unwrap(), NEW);
                if external != LAYOUT {
                    assert_eq!(
                        read_layout(&root).unwrap().as_deref(),
                        undo.then_some(FIRST_LAYOUT)
                    );
                }
                assert!(pending(&root, true).unwrap().is_empty());
            }
        }
    }

    #[test]
    fn layout_retries_after_child_lock_or_pending_save_clears() {
        let (_dir, root) = project();
        let nested = root.join("nested");
        fs::create_dir(&nested).unwrap();
        fs::write(nested.join("nested.py"), OLD).unwrap();
        let mut inverse = layout(&root, Some(FIRST_LAYOUT)).commit().unwrap();
        let dir = Directory::open(&nested).unwrap();
        let lock = dir.lock().unwrap();
        assert_eq!(inverse.commit_in_place().unwrap_err(), BUSY);
        drop(lock);
        let marker = nested.join(".guibuilder-0123456789abcdef0123456789abcdef.tmp");
        fs::write(&marker, b"unfinished").unwrap();
        assert_eq!(inverse.commit_in_place().unwrap_err(), RECOVERY);
        assert_eq!(read_layout(&root).unwrap().as_deref(), Some(FIRST_LAYOUT));
        assert_eq!(fs::read(&marker).unwrap(), b"unfinished");
        fs::remove_file(&marker).unwrap();
        inverse.verify_current().unwrap();
        inverse.commit_in_place().unwrap();
        assert_eq!(read_layout(&root).unwrap(), None);
    }

    #[test]
    fn shared_fields_roll_back_after_each_publication_and_retain_external_changes() {
        for (index, outside) in [(0, false), (1, false), (2, false), (1, true)] {
            let (_dir, root) = project();
            let file = root.join("quote.hug.toml");
            fs::write(&file, b"# saved").unwrap();
            fs::write(root.join(LAYOUT), FIRST_LAYOUT).unwrap();
            let mut tx = Transaction::layout_fields(
                &root,
                Path::new("quote.py"),
                Some(FIRST_LAYOUT.to_vec()),
                Some(NEXT_LAYOUT.to_vec()),
                (Some(b"# saved".to_vec()), b"# reviewed".to_vec()),
                layout_sources(&root).unwrap(),
                true,
            )
            .unwrap();
            assert!(tx
                .commit_with(|step| {
                    if step == index {
                        if outside {
                            fs::write(&file, b"# external").unwrap();
                        }
                        return Err("interrupted".into());
                    }
                    Ok(())
                })
                .is_err());
            assert_eq!(read_layout(&root).unwrap().unwrap(), FIRST_LAYOUT);
            assert_eq!(fs::read(root.join("quote.py")).unwrap(), OLD);
            let markers = pending(&root, true).unwrap();
            if outside {
                assert_eq!(markers.len(), 1);
                let folder = root.join(&markers[0]);
                let manifest = fs::read_to_string(folder.join(MANIFEST)).unwrap();
                assert!(manifest.contains("quote.hug.toml") && manifest.contains(LAYOUT));
                assert_eq!(fs::read(folder.join("0.old")).unwrap(), b"# saved");
                assert_eq!(fs::read(&file).unwrap(), b"# external");
            } else {
                assert!(markers.is_empty());
                assert_eq!(fs::read(&file).unwrap(), b"# saved");
            }
        }
    }

    #[test]
    fn layout_change_during_publication_rolls_back_only_the_layout() {
        for index in [0, 1] {
            let (_dir, root) = project();
            let folder = root.join("nested");
            fs::create_dir(&folder).unwrap();
            fs::write(folder.join("nested.py"), OLD).unwrap();
            fs::write(root.join(LAYOUT), FIRST_LAYOUT).unwrap();
            let result = layout(&root, Some(NEXT_LAYOUT)).commit_with(|at| {
                if index == at {
                    assert!(Directory::open(&folder).unwrap().lock().is_err());
                    fs::write(folder.join("extra.py"), NEW).unwrap();
                }
                Ok(())
            });
            assert!(result.is_err());
            assert_eq!(read_layout(&root).unwrap().as_deref(), Some(FIRST_LAYOUT));
            assert_eq!(fs::read(folder.join("extra.py")).unwrap(), NEW);
            assert!(pending(&root, true).unwrap().is_empty());
        }
    }

    #[cfg(unix)]
    #[test]
    fn layout_denies_identical_replacements_and_linked_inputs() {
        use std::os::unix::fs::symlink;
        let (_dir, root) = project();
        let (_other, outside) = project();
        symlink(&outside, root.join("linked")).unwrap();
        symlink(outside.join("quote.py"), root.join("link.py")).unwrap();
        assert_eq!(layout_sources(&root).unwrap().len(), 1);
        symlink(outside.join("quote.py"), root.join(LAYOUT)).unwrap();
        assert!(read_layout(&root).is_err());
        assert!(Transaction::layout(
            &root,
            Some(OLD.to_vec()),
            Some(FIRST_LAYOUT.to_vec()),
            layout_sources(&root).unwrap()
        )
        .is_err());
        fs::remove_file(root.join(LAYOUT)).unwrap();
        let folder = root.join("nested");
        fs::create_dir(&folder).unwrap();
        let source = folder.join("quote.py");
        fs::write(&source, OLD).unwrap();
        let mut review = layout(&root, Some(FIRST_LAYOUT));
        let distinct = layout(&root, Some(FIRST_LAYOUT)).commit_with(|at| {
            if at == 1 {
                fs::rename(&source, folder.join("prior")).unwrap();
                fs::write(&source, OLD).unwrap();
            }
            Ok(())
        });
        assert!(distinct.is_err());
        assert_ne!(review.digest(), layout(&root, Some(FIRST_LAYOUT)).digest());
        assert!(review.commit_in_place().is_err());
        let operation = layout(&root, Some(FIRST_LAYOUT));
        fs::rename(&folder, root.join(".prior")).unwrap();
        symlink(&outside, &folder).unwrap();
        assert!(operation.commit().is_err());
        assert_eq!(read_layout(&root).unwrap(), None);
        assert_eq!(fs::read(outside.join("quote.py")).unwrap(), OLD);
        assert!(pending(&root, true).unwrap().is_empty());
    }

    const EXAMPLES: &str = "quote.quote.examples.json";
    const CASES: &[u8] = br#"{"version":1,"cases":[{"id":"canary","inputs":{}}]}"#;
    const EMPTY: &[u8] = br#"{"version":1,"cases":[]}"#;

    fn examples(root: &Path, before: Option<&[u8]>, after: Option<&[u8]>) -> Transaction {
        Transaction::examples(
            root,
            Path::new("quote.py"),
            "quote",
            OLD.to_vec(),
            before.map(<[u8]>::to_vec),
            after.map(<[u8]>::to_vec),
        )
        .unwrap()
    }

    #[test]
    fn example_changes_only_touch_the_derived_companion() {
        let (_dir, root) = project();
        let path = root.join(EXAMPLES);
        fs::write(root.join("quote.hug.toml"), b"# presentation").unwrap();
        let initial = examples(&root, None, Some(CASES));
        assert_eq!(initial.changes().len(), 1);
        assert_eq!(initial.changes()[0].path, Path::new(EXAMPLES));
        assert_ne!(
            initial.digest(),
            examples(&root, None, Some(EMPTY)).digest()
        );
        assert!(!path.exists());
        let undo = initial.commit().unwrap();
        assert_eq!(fs::read(&path).unwrap(), CASES);
        let redo = undo.commit().unwrap();
        assert!(!path.exists());
        redo.commit().unwrap();
        let undo = examples(&root, Some(CASES), Some(EMPTY)).commit().unwrap();
        assert_eq!(fs::read(&path).unwrap(), EMPTY);
        undo.commit().unwrap();
        let undo = examples(&root, Some(CASES), None).commit().unwrap();
        assert!(!path.exists());
        undo.commit().unwrap();
        assert_eq!(fs::read(path).unwrap(), CASES);
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), OLD);
        assert_eq!(
            fs::read(root.join("quote.hug.toml")).unwrap(),
            b"# presentation"
        );
        assert!(pending(&root, false).unwrap().is_empty());
    }

    #[test]
    fn example_path_and_review_are_bound_to_the_chosen_function() {
        let (_dir, root) = project();
        let source = b"def calculate_shipping(): pass\ndef pickup(): pass\n";
        fs::write(root.join("file.py"), source).unwrap();
        let review = |function: &str| {
            Transaction::examples(
                &root,
                Path::new("file.py"),
                function,
                source.to_vec(),
                None,
                Some(CASES.to_vec()),
            )
            .unwrap()
        };
        let proposal = review("calculate_shipping");
        assert_eq!(
            proposal.changes()[0].path,
            Path::new("file.calculate_shipping.examples.json")
        );
        assert_ne!(proposal.digest(), review("pickup").digest());
        assert_eq!(proposal.digest(), review("calculate_shipping").digest());
    }

    #[test]
    fn no_untrusted_example_names_or_generic_json_writes() {
        let (_dir, root) = project();
        let review = |module: &str, function: &str| {
            Transaction::examples(
                &root,
                Path::new(module),
                function,
                OLD.to_vec(),
                None,
                Some(CASES.to_vec()),
            )
        };
        for module in [
            "./quote.py",
            "a/../quote.py",
            "a\\b.py",
            "con.py",
            "quote.hug.toml",
            EXAMPLES,
        ] {
            assert!(review(module, "quote").is_err(), "{module}");
        }
        for function in [
            "", "_hidden", "3bad", "a/b", "../quote", "a\\b", "q:stream", "q.other", "q\0", "a-b",
        ] {
            assert!(review("quote.py", function).is_err(), "{function}");
        }
        assert!(Transaction::examples(
            &root,
            Path::new("quote.py"),
            "quote",
            OLD.to_vec(),
            None,
            None
        )
        .is_err());
        assert!(
            Transaction::prepare(&root, vec![edit(EXAMPLES, None, Some(CASES))], vec![]).is_err()
        );
        assert!(Transaction::prepare(
            &root,
            vec![edit("home.py", None, Some(NEW))],
            vec![(EXAMPLES.into(), None)]
        )
        .is_err());
        assert_eq!(fs::read_dir(&root).unwrap().count(), 1);
    }

    #[test]
    fn example_source_and_companion_are_preconditions_even_during_undo() {
        for file in ["quote.py", EXAMPLES] {
            for undo in [false, true] {
                let (_dir, root) = project();
                let op = examples(&root, None, Some(CASES));
                let op = if undo { op.commit().unwrap() } else { op };
                fs::write(root.join(file), b"external").unwrap();
                assert!(op.commit().is_err());
                assert_eq!(fs::read(root.join(file)).unwrap(), b"external");
                if file != EXAMPLES {
                    assert_eq!(root.join(EXAMPLES).exists(), undo);
                }
                assert!(pending(&root, false).unwrap().is_empty());
            }
        }

        let (_dir, root) = project();
        fs::write(root.join(EXAMPLES), CASES).unwrap();
        let result = examples(&root, Some(CASES), Some(EMPTY)).commit_with(|index| {
            if index == 1 {
                fs::write(root.join("quote.py"), NEW).unwrap();
            }
            Ok(())
        });
        assert!(result.is_err());
        assert_eq!(fs::read(root.join(EXAMPLES)).unwrap(), CASES);
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), NEW);
        assert!(pending(&root, false).unwrap().is_empty());
    }

    #[test]
    fn example_recovery_retains_displaced_bytes_without_disclosing_or_overwriting() {
        let (_dir, root) = project();
        let path = root.join(EXAMPLES);
        fs::write(&path, CASES).unwrap();
        let result = examples(&root, Some(CASES), None).commit_with(|index| {
            if index == 1 {
                // A concurrent creator wins even over restoration on rollback.
                fs::write(&path, b"external").unwrap();
                return Err("stop".into());
            }
            Ok(())
        });
        let names = pending(&root, false).unwrap();
        assert_eq!(names.len(), 1);
        assert!(matches!(result, Err(msg) if msg.contains(&names[0]) && !msg.contains("canary")));
        let folder = root.join(&names[0]);
        assert_eq!(fs::read(folder.join("0.old")).unwrap(), CASES);
        let text = fs::read_to_string(folder.join(MANIFEST)).unwrap();
        assert!(!text.contains("canary") && !text.contains("def quote"));
        let manifest: serde_json::Value = serde_json::from_str(&text).unwrap();
        assert_eq!(manifest["changes"][0]["file"], EXAMPLES);
        assert_eq!(
            manifest["changes"][0]["before"],
            format!("{:x}", Sha256::digest(CASES))
        );
        assert!(manifest["changes"][0]["after"].is_null());
        fs::write(folder.join(MANIFEST), b"../malicious").unwrap();
        let retry = examples(&root, Some(b"external"), None);
        assert!(matches!(retry.commit(), Err(msg) if msg == RECOVERY));
        assert_eq!(fs::read(path).unwrap(), b"external");
    }

    #[cfg(unix)]
    #[test]
    fn linked_example_destinations_are_never_replaced() {
        let (_dir, root) = project();
        let path = root.join(EXAMPLES);
        let external = root.join("original.json");
        fs::write(&external, CASES).unwrap();
        let op = examples(&root, None, Some(EMPTY));
        std::os::unix::fs::symlink(&external, &path).unwrap();
        assert!(op.commit().is_err());
        fs::remove_file(&path).unwrap();
        fs::hard_link(&external, &path).unwrap();
        assert!(Transaction::examples(
            &root,
            Path::new("quote.py"),
            "quote",
            OLD.to_vec(),
            Some(CASES.to_vec()),
            None
        )
        .is_err());
        assert_eq!(fs::read(external).unwrap(), CASES);
    }

    #[test]
    fn review_creation_undo_and_redo_with_source_and_sibling_guards() {
        let (_dir, root) = project();
        let initial = create(&root);
        assert_eq!(initial.changes().len(), 1);
        let digest = initial.digest().to_owned();
        assert_eq!(digest, create(&root).digest());
        assert!(!root.join("home.py").exists());
        let undo = initial.commit().unwrap();
        assert_eq!(fs::read(root.join("home.py")).unwrap(), NEW);
        assert_ne!(digest, undo.digest());
        assert!(undo.changes()[0].after.is_none());
        let redo = undo.commit().unwrap();
        assert!(!root.join("home.py").exists());
        let undo = redo.commit().unwrap();
        fs::write(root.join("home.py"), b"manual").unwrap();
        assert!(undo.commit().is_err());
        assert_eq!(fs::read(root.join("home.py")).unwrap(), b"manual");
        assert!(pending(&root, false).unwrap().is_empty());
    }

    #[test]
    fn refuse_existing_new_destination_and_dependency_races() {
        for file in ["quote.py", "home.py", "home.hug.toml"] {
            for staged in [false, true] {
                let (_dir, root) = project();
                let target = root.join(file);
                let mut initial = create(&root);
                if staged {
                    assert!(initial
                        .commit_with(|_| {
                            fs::write(&target, b"manual").unwrap();
                            Ok(())
                        })
                        .is_err());
                } else {
                    fs::write(&target, b"manual").unwrap();
                    assert!(initial.commit().is_err());
                }
                assert_eq!(fs::read(target).unwrap(), b"manual");
                assert!(pending(&root, false).unwrap().is_empty());
                if file != "home.py" {
                    assert!(!root.join("home.py").exists());
                }
            }
        }
    }

    const LINK: &[u8] = br#"from dataclasses import dataclass
from typing import Annotated
import hug
@dataclass
class Activity:
    title: str
db = hug.store.sqlite('journal.sqlite3')
activities = db.collection('activities', Activity)
ActivityID = Annotated[int, hug.Reference(activities, label='title')]
@dataclass
class Draft:
    activity: int
def choose(draft: Draft) -> int: return draft.activity
"#;

    fn link_tx(root: &Path) -> Transaction {
        fs::write(root.join("quote.py"), LINK).unwrap();
        let text = std::str::from_utf8(LINK).unwrap();
        let updated = text.replace("activity: int", "activity: ActivityID");
        assert!(Transaction::isolated(root, "quote.py", text));
        Transaction::sketched_functions(
            root,
            edit("quote.py", Some(LINK), Some(updated.as_bytes())),
            vec![],
        )
        .unwrap()
        .single_source()
        .unwrap()
    }

    #[test]
    fn input_link_checks_non_module_consumers_during_save_and_history() {
        let text = std::str::from_utf8(LINK).unwrap();
        for extra in [
            "seed",
            "seed.ipynb",
            "seed.py",
            "seed.pyz",
            "draft.toml",
            "other.db",
            "journal.sqlite3.sh",
            "journal.sqlite3-wal.py",
            "__pycache__",
        ] {
            for boundary in [None, Some(0), Some(1)] {
                let (_dir, root) = project();
                let mut tx = link_tx(&root);
                for _ in 0..3 {
                    let path = root.join(extra);
                    let before = fs::read(root.join("quote.py")).unwrap();
                    let add = || {
                        fs::write(
                            &path,
                            b"from quote import db, Draft\ndrafts = db.collection('drafts', Draft)",
                        )
                        .unwrap()
                    };
                    if boundary.is_none() {
                        add()
                    }
                    let result = tx.commit_with(|index| {
                        if boundary == Some(index) {
                            add()
                        };
                        Ok(())
                    });
                    assert_eq!(result.err().as_deref(), Some(STALE), "{extra} {boundary:?}");
                    assert_eq!(fs::read(root.join("quote.py")).unwrap(), before);
                    assert!(!Transaction::isolated(&root, "quote.py", text));
                    assert!(pending(&root, false).unwrap().is_empty());
                    fs::remove_file(path).unwrap();
                    tx.commit_in_place().unwrap();
                }
            }
        }
    }

    #[test]
    fn input_link_allows_declared_sqlite_and_publication_metadata_without_reading_them() {
        let (_dir, root) = project();
        let mut tx = link_tx(&root);
        for name in [".git", "__pycache__"] {
            fs::create_dir(root.join(name)).unwrap()
        }
        for name in [
            ".gitignore",
            ".guibuilder.lock",
            "journal.sqlite3",
            "journal.sqlite3-journal",
            "journal.sqlite3-shm",
            "journal.sqlite3-wal",
        ] {
            fs::write(root.join(name), b"opaque").unwrap()
        }
        tx.commit_in_place().unwrap();
        fs::write(root.join("journal.sqlite3"), b"changed").unwrap();
        tx.commit_in_place().unwrap();
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), LINK);
        assert_eq!(fs::read(root.join("journal.sqlite3")).unwrap(), b"changed");
    }

    #[cfg(unix)]
    #[test]
    fn input_link_refuses_linked_or_executable_database_names() {
        use std::os::unix::fs::{symlink, PermissionsExt};
        let (_dir, root) = project();
        let mut tx = link_tx(&root);
        let path = root.join("journal.sqlite3");
        symlink("quote.py", &path).unwrap();
        assert!(tx.verify_current().is_err());
        fs::remove_file(&path).unwrap();
        fs::write(&path, b"#!/usr/bin/python").unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o700)).unwrap();
        assert!(tx.commit_in_place().is_err());
    }
    fn managed(root: &Path) -> Transaction {
        fs::write(root.join("policy.py"), OLD).unwrap();
        Transaction::prepare(
            root,
            vec![edit("quote.py", Some(OLD), Some(NEW))],
            vec![("policy.py".into(), Some(OLD.to_owned()))],
        )
        .unwrap()
        .with_modules(ModuleNames::new(
            ["quote.py".to_owned(), "policy.py".to_owned()].iter(),
        ))
    }

    #[test]
    fn new_callers_or_shadows_invalidate_management_at_each_commit_boundary() {
        for extra in ["caller.py", "policy", "POLICY.abi3.so", "quote.pyd", "hug"] {
            for boundary in [None, Some(0), Some(1)] {
                let (_dir, root) = project();
                let mut tx = managed(&root);
                let path = root.join(extra);
                let add = || {
                    if path.extension().is_none() {
                        fs::create_dir(&path).unwrap();
                    } else {
                        fs::write(&path, b"from quote import quote").unwrap();
                    }
                };
                if boundary.is_none() {
                    add();
                }
                let result = tx.commit_with(|index| {
                    if boundary == Some(index) {
                        add();
                    }
                    Ok(())
                });
                assert_eq!(result.err().as_deref(), Some(STALE), "{extra} {boundary:?}");
                assert!(path.exists());
                assert_eq!(fs::read(root.join("quote.py")).unwrap(), OLD);
                assert_eq!(fs::read(root.join("policy.py")).unwrap(), OLD);
                assert!(pending(&root, false).unwrap().is_empty());
            }
        }
    }

    #[test]
    fn management_inverses_retain_the_reviewed_module_set() {
        for redo in [false, true] {
            let (_dir, root) = project();
            let tx = managed(&root);
            fs::write(root.join("notes.txt"), b"unrelated").unwrap();
            fs::write(root.join("other.so"), b"unrelated").unwrap();
            let undo = tx.commit().unwrap();
            let mut inverse = if redo { undo.commit().unwrap() } else { undo };
            let before = fs::read(root.join("quote.py")).unwrap();
            let result = inverse.commit_with(|index| {
                if index == 0 {
                    fs::write(root.join("caller.py"), b"from quote import quote").unwrap();
                }
                Ok(())
            });
            assert_eq!(result.err().as_deref(), Some(STALE));
            assert_eq!(fs::read(root.join("quote.py")).unwrap(), before);
            assert!(pending(&root, false).unwrap().is_empty());
        }
        // Generic transactions have no complete caller set to preserve.
        let (_dir, root) = project();
        let ordinary = create(&root);
        fs::write(root.join("unrelated.py"), OLD).unwrap();
        ordinary.commit().unwrap();
    }

    #[test]
    fn grouped_create_replace_delete_and_undo() {
        let (_dir, root) = project();
        fs::write(root.join("third.py"), b"pass").unwrap();
        let tx = Transaction::prepare(
            &root,
            vec![
                edit("home.py", None, Some(NEW)),
                edit("quote.py", Some(OLD), Some(NEW)),
                edit("third.py", Some(b"pass"), None),
            ],
            vec![],
        )
        .unwrap();
        let undo = tx.commit().unwrap();
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), NEW);
        assert!(!root.join("third.py").exists());
        undo.commit().unwrap();
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), OLD);
        assert_eq!(fs::read(root.join("third.py")).unwrap(), b"pass");
        assert!(!root.join("home.py").exists());
        assert!(pending(&root, false).unwrap().is_empty());
    }

    fn update(root: &Path) -> Transaction {
        Transaction::prepare(
            root,
            vec![
                edit("quote.py", Some(OLD), Some(NEW)),
                edit("home.py", None, Some(NEW)),
            ],
            vec![],
        )
        .unwrap()
    }

    #[test]
    fn fail_at_each_boundary_rolls_back_verified_files_only() {
        for fail in 0..=2 {
            let (_dir, root) = project();
            let result = update(&root).commit_with(|index| {
                if index == fail {
                    Err("stopped".into())
                } else {
                    Ok(())
                }
            });
            assert!(matches!(result,Err(msg) if msg=="stopped"));
            assert_eq!(fs::read(root.join("quote.py")).unwrap(), OLD);
            assert!(!root.join("home.py").exists());
            assert!(pending(&root, false).unwrap().is_empty());
        }
    }

    #[test]
    fn concurrent_creator_wins_and_previous_entry_is_restored() {
        let (_dir, root) = project();
        let result = update(&root).commit_with(|index| {
            if index == 1 {
                fs::write(root.join("home.py"), b"from another editor").unwrap();
            }
            Ok(())
        });
        assert!(result.is_err());
        assert_eq!(
            fs::read(root.join("home.py")).unwrap(),
            b"from another editor"
        );
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), OLD);
        assert!(pending(&root, false).unwrap().is_empty());
    }

    #[test]
    fn outside_edit_during_partial_failure_is_retained_alongside_recovery_files() {
        let (_dir, root) = project();
        let result = update(&root).commit_with(|index| {
            if index == 1 {
                fs::write(root.join("quote.py"), b"private-canary").unwrap();
                return Err("stopped".into());
            }
            Ok(())
        });
        let names = pending(&root, false).unwrap();
        assert_eq!(names.len(), 1);
        assert!(matches!(result,Err(msg) if msg.contains(&names[0]) && !msg.contains("canary")));
        let folder = root.join(&names[0]);
        assert_eq!(fs::read(folder.join("0.old")).unwrap(), OLD);
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), b"private-canary");
        assert!(!root.join("home.py").exists());
    }

    #[test]
    fn refuse_changed_private_stage_before_publication() {
        let (_dir, root) = project();
        let result = create(&root).commit_with(|index| {
            if index == 0 {
                let folder = root.join(&pending(&root, false).unwrap()[0]);
                fs::write(folder.join("0.new"), b"from outside").unwrap();
            }
            Ok(())
        });
        assert!(result.is_err());
        assert!(!root.join("home.py").exists());
        let folder = root.join(&pending(&root, false).unwrap()[0]);
        assert_eq!(fs::read(folder.join("0.new")).unwrap(), b"from outside");
    }

    #[test]
    fn interrupted_process_leaves_a_local_review_but_never_replays_it() {
        const CHILD: &str = "GUIBUILDER_TRANSACTION_INTERRUPTION_TEST";
        if std::env::var_os(CHILD).is_some() {
            let root = std::env::current_dir().unwrap().canonicalize().unwrap();
            assert!(root.starts_with(std::env::temp_dir().canonicalize().unwrap()));
            let _ = update(&root).commit_with(|index| {
                if index == 1 {
                    std::process::exit(61);
                }
                Ok(())
            });
            panic!("child failed to reach interruption point");
        }
        let (_dir, root) = project();
        let status=std::process::Command::new(std::env::current_exe().unwrap())
            .current_dir(&root).env(CHILD,"yes")
            .arg("transaction::tests::interrupted_process_leaves_a_local_review_but_never_replays_it")
            .status().unwrap();
        assert_eq!(status.code(), Some(61));
        let names = pending(&root, false).unwrap();
        assert_eq!(names.len(), 1);
        let folder = root.join(&names[0]);
        let manifest = folder.join(MANIFEST);
        let text = fs::read_to_string(&manifest).unwrap();
        assert!(text.contains("quote.py") && !text.contains("def quote"));
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), NEW);
        assert_eq!(fs::read(folder.join("0.old")).unwrap(), OLD);
        assert_eq!(fs::read(folder.join("1.new")).unwrap(), NEW);
        assert!(!root.join("home.py").exists());
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            for path in [&folder, &manifest, &folder.join("1.new")] {
                assert_eq!(fs::metadata(path).unwrap().permissions().mode() & 0o077, 0);
            }
        }
        fs::write(&manifest, b"invalid malicious ../instruction").unwrap();
        assert_eq!(pending(&root, false).unwrap(), names);
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), NEW);
        assert!(!root.join("home.py").exists());
    }

    #[test]
    fn reject_traversal_aliases_devices_and_non_modules() {
        let (_dir, root) = project();
        for invalid in [
            "../quote.py",
            "/tmp/x.py",
            "a/b.py",
            "a\\b.py",
            "con.py",
            "COM2.py",
            "a.py:stream",
            "a.hug.toml",
            ".hidden.py",
            "./home.py",
        ] {
            let result = Transaction::prepare(&root, vec![edit(invalid, None, Some(NEW))], vec![]);
            assert!(result.is_err(), "{invalid}");
        }
        assert!(Transaction::prepare(
            &root,
            vec![
                edit("home.py", None, Some(NEW)),
                edit("HOME.py", None, Some(NEW))
            ],
            vec![]
        )
        .is_err());
        assert!(Transaction::prepare(
            &root,
            vec![edit("home.py", None, Some(NEW))],
            vec![("HOME.hug.toml".into(), None)]
        )
        .is_err());
        assert!(Transaction::prepare(
            &root,
            vec![edit("home.py", None, Some(NEW))],
            vec![("../quote.py".into(), Some(OLD.to_owned()))]
        )
        .is_err());
        assert_eq!(fs::read_dir(root).unwrap().count(), 1);
    }

    #[cfg(unix)]
    #[test]
    fn reject_symlinks_hard_links_swapped_roots_and_busy_lock() {
        use std::os::unix::fs::symlink;
        let (_dir, root) = project();
        let lock = File::open(&root).unwrap();
        lock.try_lock().unwrap();
        assert!(create(&root).commit().is_err());
        lock.unlock().unwrap();
        let tx = create(&root);
        let external = root.join("quote.py");
        symlink(&external, root.join("home.py")).unwrap();
        assert!(tx.commit().is_err());
        assert_eq!(fs::read(&external).unwrap(), OLD);
        symlink(&root, root.join("alias")).unwrap();
        assert!(pending(&root.join("alias"), false).is_err());
        symlink(
            &root,
            root.join(".guibuilder-123456789012345678901234567890ab.recovery"),
        )
        .unwrap();
        assert!(pending(&root, false).unwrap().is_empty());
        fs::hard_link(&external, root.join("link.py")).unwrap();
        assert!(
            Transaction::prepare(&root, vec![edit("quote.py", Some(OLD), Some(NEW))], vec![])
                .is_err()
        );

        let path = root.join("nested");
        fs::create_dir(&path).unwrap();
        fs::write(path.join("quote.py"), OLD).unwrap();
        let tx = create(&path);
        fs::rename(&path, root.join("original")).unwrap();
        fs::create_dir(&path).unwrap();
        fs::write(path.join("quote.py"), OLD).unwrap();
        assert!(tx.commit().is_err());
        assert!(!path.join("home.py").exists());
    }

    #[cfg(unix)]
    #[test]
    fn preserve_owner_execution_and_refuse_read_only_replacement() {
        use std::os::unix::fs::PermissionsExt;
        let (_dir, root) = project();
        let path = root.join("quote.py");
        fs::set_permissions(&path, fs::Permissions::from_mode(0o755)).unwrap();
        let undo = update(&root).commit().unwrap();
        assert_eq!(
            fs::metadata(&path).unwrap().permissions().mode() & 0o777,
            0o700
        );
        fs::set_permissions(&path, fs::Permissions::from_mode(0o400)).unwrap();
        assert!(undo.commit().is_err());
        assert_eq!(fs::read(&path).unwrap(), NEW);
    }

    const INTERRUPTED: &str = ".guibuilder-123456789012345678901234567890ab.recovery";

    const STAGE: &str = ".guibuilder-123456789012345678901234567890aB.tmp";

    #[test]
    fn recovery_discovery_matches_exact_names_and_entry_types() {
        let (_dir, root) = project();
        let id = "0123456789abcdef0123456789abcdef";
        for unrelated in [
            "draft.tmp".into(),
            format!("guibuilder-{id}.tmp"),
            format!(".guibuilder-{id}.tmp.bak"),
            format!(".guibuilder-{id}.TMP"),
            format!(".guibuilder-{id}0.tmp"),
            format!(".guibuilder-{}.tmp", &id[1..]),
            format!(".guibuilder-{}g.tmp", &id[1..]),
            format!(".guibuilder-{}é.tmp", &id[2..]),
            format!(".guibuilder-{id}.recovery"),
        ] {
            fs::write(root.join(unrelated), b"private-canary").unwrap();
        }
        // Matching names of the wrong type cannot initiate recovery.
        fs::create_dir(root.join(STAGE)).unwrap();
        fs::write(root.join(STAGE).join(STAGE), b"private-canary").unwrap();
        #[cfg(unix)]
        {
            let link = root.join(".guibuilder-11111111111111111111111111111111.tmp");
            std::os::unix::fs::symlink(root.join("quote.py"), link).unwrap();
            let fifo = root.join(".guibuilder-22222222222222222222222222222222.tmp");
            rustix::fs::mkfifoat(rustix::fs::CWD, fifo, rustix::fs::Mode::RWXU).unwrap();
        }
        assert!(pending(&root, true).unwrap().is_empty());
        let child = root.join("nested");
        fs::create_dir(&child).unwrap();
        fs::write(child.join(STAGE), [0xff, 0x00]).unwrap();
        assert!(pending(&root, false).unwrap().is_empty());
        assert_eq!(
            pending(&root, true).unwrap(),
            [Path::new("nested").join(STAGE).to_string_lossy()]
        );
    }

    #[test]
    fn pending_stage_blocks_every_writer_even_after_successful_review() {
        let (_dir, root) = project();
        let proposal = create(&root);
        let snapshot = crate::storage::Snapshot::read(&root.join("quote.py")).unwrap();
        let forged = b"private-canary ../other.py";
        fs::write(root.join(STAGE), forged).unwrap();
        assert_eq!(pending(&root, false).unwrap(), [STAGE]);
        assert_eq!(proposal.commit().err().as_deref(), Some(RECOVERY));
        assert_eq!(
            snapshot.save("[quote]\nbutton='Send'\n").unwrap_err(),
            RECOVERY
        );
        assert_eq!(
            snapshot
                .save_layout(snapshot.revision(), 0..0, b"# heading\n")
                .unwrap_err(),
            RECOVERY
        );
        assert_eq!(fs::read(root.join(STAGE)).unwrap(), forged);
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), OLD);
        assert!(!root.join("home.py").exists());
        assert!(!root.join("quote.hug.toml").exists());
        let backup = tempfile::tempdir().unwrap();
        fs::rename(root.join(STAGE), backup.path().join(STAGE)).unwrap();
        create(&root).commit().unwrap();
        assert_eq!(fs::read(root.join("home.py")).unwrap(), NEW);
        assert_eq!(fs::read(backup.path().join(STAGE)).unwrap(), forged);
    }

    #[test]
    fn pending_folder_stops_writers_after_review_without_reading_its_contents() {
        let (_dir, root) = project();
        let initial = create(&root);
        let snapshot = crate::storage::Snapshot::read(&root.join("quote.py")).unwrap();
        let folder = root.join(INTERRUPTED);
        fs::create_dir(&folder).unwrap();
        let forged = b"private-canary ../other.py";
        fs::write(folder.join(MANIFEST), forged).unwrap();
        assert_eq!(initial.commit().err().as_deref(), Some(RECOVERY));
        assert_eq!(
            snapshot.save("[quote]\nbutton='Send'\n").err().as_deref(),
            Some(RECOVERY)
        );
        assert_eq!(fs::read(folder.join(MANIFEST)).unwrap(), forged);
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), OLD);
        assert!(!root.join("home.py").exists());
        assert!(!root.join("quote.hug.toml").exists());
        let backup = tempfile::tempdir().unwrap();
        fs::rename(folder, backup.path().join(INTERRUPTED)).unwrap();
        create(&root).commit().unwrap();
        assert_eq!(fs::read(root.join("home.py")).unwrap(), NEW);
    }

    #[test]
    fn folder_launch_catches_an_interrupted_nested_save_even_without_remaining_targets() {
        use crate::editor::{Action, Project};
        let (_dir, root) = project();
        let project = Project::discover(&root).unwrap();
        let direct = Project::file(&root.join("quote.py")).unwrap();
        let runner = std::sync::Mutex::new(crate::run::Runner::new(&root.join("unused")));
        let nested = Path::new("app").join("missing").join(INTERRUPTED);
        fs::create_dir_all(root.join(&nested)).unwrap();
        fs::write(root.join(&nested).join(MANIFEST), b"../private-canary").unwrap();
        for excluded in [
            "build",
            "dist",
            ".git",
            "__pycache__",
            "node_modules",
            "env",
        ] {
            fs::create_dir_all(root.join(excluded).join(INTERRUPTED)).unwrap();
        }
        fs::write(root.join("env/pyvenv.cfg"), "").unwrap();
        #[cfg(unix)]
        std::os::unix::fs::symlink(root.join("app"), root.join("linked")).unwrap();
        let current = project.handle(Action::Project, &runner).unwrap();
        assert_eq!(current["recovery"], json!([nested]));
        assert!(!current.to_string().contains("private-canary"));
        let local = direct.handle(Action::Project, &runner).unwrap();
        assert_eq!(local["recovery"], json!([]));
        for action in [
            json!({"op":"run","target":0,"revision":"stale","approval":"none","trust":false}),
            json!({"op":"save","target":0,"revision":"stale","digest":"none","overrides":{}}),
            json!({"op":"layout","target":0,"revision":"stale","digest":"none","edits":[],"mode":"save"}),
        ] {
            let result = project.handle(serde_json::from_value(action).unwrap(), &runner);
            assert_eq!(result.unwrap_err(), RECOVERY);
        }
        assert_eq!(fs::read(root.join("quote.py")).unwrap(), OLD);
    }
}
