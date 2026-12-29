//! Edit one function's display settings and commit exactly the reviewed text.
//! hug owns presentation validation. Neither paths nor file bodies come from the browser.

use serde_json::Value as Json;
use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use toml_edit::{Array, DocumentMut, Item, Table, TableLike, Value};

const LIMIT: usize = 64 * 1024;
const TOO_LARGE: &str = "Limit presentation settings to 64 KiB.";
const READ: &str =
    "Check that the Python file and its settings are readable regular files without links.";
const CHANGED: &str =
    "The Python file or its settings changed. Review your draft against the current files.";
const BUSY: &str = "Cannot lock this directory for saving. Check for another save and try again.";
const WRITE: &str = "Cannot save the file. Check directory permissions and available disk space.";
const INVALID: &str = "Check the presentation tables and values before editing.";
const FORMAT: &str = "This TOML layout cannot be preserved. Edit it in your text editor.";

// Constructed only from server-side snapshots. A browser cannot supply a
// destination, previous content, or a ready-to-write file.
struct Change<'a> {
    path: PathBuf,
    previous: Option<&'a [u8]>,
    reviewed: &'a [u8],
    #[cfg(unix)]
    executable: bool,
}

pub struct Snapshot {
    source_meta: std::fs::Metadata,
    source: PathBuf,
    #[cfg(unix)]
    directory: File,
    revision: String,
    settings: Option<String>,
    readonly: bool,
}

impl Snapshot {
    /// The caller selects a canonical source file through hug discovery.
    pub fn read(source: &Path) -> Result<Self, String> {
        Self::read_into(source, None)
    }

    // The ordinary settings path streams the Python file into the hash.
    fn read_into(source: &Path, capture: Option<&mut Vec<u8>>) -> Result<Self, String> {
        if !source.extension().is_some_and(|ext| ext == "py")
            || source.canonicalize().as_deref().ok() != Some(source)
        {
            return Err(READ.into());
        }
        let dir = platform::directory(source).map_err(|_| READ)?;
        let python = platform::open(&dir, source).map_err(|_| READ)?;
        let meta = python.metadata().map_err(|_| READ)?;
        if !meta.is_file() {
            return Err(READ.into());
        }
        let mut hash = Sha256::new();
        hash.update(source.as_os_str().as_encoded_bytes());
        hash.update([0]);
        #[cfg(unix)]
        {
            use std::os::unix::fs::MetadataExt;
            hash.update(meta.mode().to_le_bytes());
            hash.update(meta.nlink().to_le_bytes());
            let meta = dir.metadata().map_err(|_| READ)?;
            hash.update(meta.dev().to_le_bytes());
            hash.update(meta.ino().to_le_bytes());
        }
        hash.update([u8::from(meta.permissions().readonly())]);
        hash.update(meta.len().to_le_bytes());
        let mut reader = python.take(meta.len().saturating_add(1));
        let length = if let Some(bytes) = capture {
            let length = reader.read_to_end(bytes).map_err(|_| READ)?;
            hash.update(bytes);
            length as u64
        } else {
            io::copy(&mut reader, &mut hash).map_err(|_| READ)?
        };
        if length != meta.len() {
            return Err(CHANGED.into());
        }
        // A form's controls and example choices may depend on adjacent
        // hints. Invalidate open drafts on addition, removal or replacement.
        match platform::open(&dir, &source.with_extension("pyi")) {
            Err(e) if e.kind() == io::ErrorKind::NotFound => hash.update([0]),
            Err(_) => return Err(READ.into()),
            Ok(file) => {
                let meta = file.metadata().map_err(|_| READ)?;
                if !meta.is_file() || meta.len() > 1 << 20 {
                    return Err("Use a regular adjacent stub of at most 1 MiB.".into());
                }
                hash.update([1]);
                hash.update(meta.len().to_le_bytes());
                if io::copy(&mut file.take(meta.len() + 1), &mut hash).map_err(|_| READ)?
                    != meta.len()
                {
                    return Err(CHANGED.into());
                }
            }
        }
        let mut readonly = false;
        let settings = match platform::open(&dir, &source.with_extension("hug.toml")) {
            Err(e) if e.kind() == io::ErrorKind::NotFound => None,
            Err(_) => return Err(READ.into()),
            Ok(file) => {
                let meta = file.metadata().map_err(|_| READ)?;
                if !meta.is_file() {
                    return Err(READ.into());
                }
                #[cfg(unix)]
                if std::os::unix::fs::MetadataExt::nlink(&meta) != 1 {
                    return Err(READ.into());
                }
                readonly = meta.permissions().readonly();
                let mut bytes = Vec::new();
                file.take((LIMIT + 1) as u64)
                    .read_to_end(&mut bytes)
                    .map_err(|_| READ)?;
                if bytes.len() > LIMIT {
                    return Err(TOO_LARGE.into());
                }
                hash.update([1]);
                hash.update(&bytes);
                Some(String::from_utf8(bytes).map_err(|_| "Use UTF-8 for presentation settings.")?)
            }
        };
        Ok(Self {
            source: source.to_owned(),
            source_meta: meta,
            #[cfg(unix)]
            directory: dir,
            revision: format!("{:x}", hash.finalize()),
            settings,
            readonly,
        })
    }

    pub fn revision(&self) -> &str {
        &self.revision
    }

    pub fn toml(&self) -> &str {
        self.settings.as_deref().unwrap_or_default()
    }

    /// Apply a complete sparse set of overrides for just the selected function.
    pub fn edit(&self, function: &str, overrides: &Json) -> Result<String, String> {
        self.edit_document(|root| update(root, function, overrides, 0))
    }

    /// Merge only the reviewed field tables. Leave other settings, including
    /// defaults from unrelated functions, out of the request and untouched.
    pub(crate) fn edit_fields(
        &self,
        changes: &std::collections::BTreeMap<(&str, &str), Json>,
    ) -> Result<String, String> {
        self.edit_document(|root| {
            for (&(function, name), values) in changes {
                let section = child_table(root, function)?;
                let fields = child_table(section, "fields")?;
                update(fields, name, values, 2)?;
                if fields.is_empty() {
                    section.remove("fields");
                }
                if section.is_empty() {
                    root.remove(function);
                }
            }
            Ok(())
        })
    }

    fn edit_document(
        &self,
        apply: impl FnOnce(&mut dyn TableLike) -> Result<(), String>,
    ) -> Result<String, String> {
        let original = self.toml();
        let mut doc = original.parse::<DocumentMut>().map_err(|_| INVALID)?;
        let render = |mut text: String| {
            if !original.is_empty() && !original.ends_with('\n') && text.ends_with('\n') {
                text.pop();
            }
            if original.contains("\r\n") {
                text = text.replace('\n', "\r\n");
            }
            text
        };
        // toml_edit can reorder interleaved dotted keys. Decline if even an
        // untouched document would change bytes on serialization.
        if render(doc.to_string()) != original {
            return Err(FORMAT.into());
        }
        apply(doc.as_table_mut())?;
        let mut next = doc.to_string();
        keep_comments(original, &mut next);
        let text = render(next);
        if text.len() > LIMIT {
            return Err(TOO_LARGE.into());
        }
        text.parse::<DocumentMut>().map_err(|_| FORMAT)?;
        Ok(text)
    }

    /// Recheck both files under a short-lived lock after staging and syncing.
    pub fn save(&self, reviewed: &str) -> Result<(), String> {
        if reviewed.len() > LIMIT {
            return Err(TOO_LARGE.into());
        }
        if self.toml() == reviewed {
            return self.check_current();
        }
        if self.readonly {
            return Err("Settings are read-only. Check permissions before saving.".into());
        }
        reviewed.parse::<DocumentMut>().map_err(|_| INVALID)?;
        platform::save(self, &self.settings_change(reviewed))
    }

    fn settings_change<'a>(&'a self, reviewed: &'a str) -> Change<'a> {
        Change {
            path: self.source.with_extension("hug.toml"),
            previous: self.settings.as_deref().map(str::as_bytes),
            reviewed: reviewed.as_bytes(),
            #[cfg(unix)]
            executable: false,
        }
    }

    fn check_current(&self) -> Result<(), String> {
        self.verify(Self::read(&self.source)?)
    }

    fn verify(&self, now: Self) -> Result<(), String> {
        if self.revision != now.revision || self.readonly != now.readonly {
            return Err(CHANGED.into());
        }
        Ok(())
    }

    fn stage(&self, mut file: &File, reviewed: &[u8]) -> Result<(), String> {
        file.write_all(reviewed)
            .and_then(|_| file.sync_all())
            .map_err(|_| WRITE)?;
        #[cfg(test)]
        if tests::INTERRUPT_AFTER_SYNC.load(std::sync::atomic::Ordering::Relaxed) {
            std::process::exit(59);
        }
        self.check_current()
    }
}

impl Snapshot {
    pub fn companion_bytes(&self) -> Option<Vec<u8>> {
        self.settings.as_ref().map(|s| s.as_bytes().to_vec())
    }

    pub fn examples(&self, function: &str) -> Result<Option<String>, String> {
        self.test_file(
            function,
            "examples",
            "Use one regular, unlinked UTF-8 examples file up to 64 KiB.",
        )
    }

    pub fn fixture(&self, function: &str) -> Result<String, String> {
        self.test_file(
            function,
            "hug",
            "Use one regular, unlinked UTF-8 interface fixture up to 64 KiB.",
        )?
        .ok_or_else(|| {
            "Declare interface cases in FILE.FUNCTION.hug.json beside the saved Python file.".into()
        })
    }

    fn test_file(
        &self,
        function: &str,
        suffix: &str,
        unsafe_file: &str,
    ) -> Result<Option<String>, String> {
        if !hug_render::public_identifier(function) {
            return Err(unsafe_file.into());
        }
        let path = self
            .source
            .with_extension(format!("{function}.{suffix}.json"));
        #[cfg(unix)]
        let dir = &self.directory;
        #[cfg(not(unix))]
        let dir = &platform::directory(&self.source).map_err(|_| unsafe_file)?;
        let file = match platform::open(dir, &path) {
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(None),
            Err(_) => return Err(unsafe_file.into()),
            Ok(file) => file,
        };
        let meta = file.metadata().map_err(|_| unsafe_file)?;
        if !meta.is_file() || meta.len() > hug_source::EXAMPLE_LIMIT as u64 {
            return Err(unsafe_file.into());
        }
        #[cfg(unix)]
        if std::os::unix::fs::MetadataExt::nlink(&meta) != 1 {
            return Err(unsafe_file.into());
        }
        let mut text = String::new();
        file.take(hug_source::EXAMPLE_LIMIT as u64 + 1)
            .read_to_string(&mut text)
            .map_err(|_| unsafe_file)?;
        if text.len() as u64 != meta.len() {
            return Err(CHANGED.into());
        }
        Ok(Some(text))
    }

    pub fn source_bytes(&self) -> Result<Vec<u8>, String> {
        let mut original = Vec::new();
        self.verify(Self::read_into(&self.source, Some(&mut original))?)?;
        Ok(original)
    }

    /// Both the scope (a UTF-8 byte range) and replacement are computed by Rust.
    /// This layer preserves unrelated bytes. It cannot establish layout semantics.
    pub fn save_layout(
        &self,
        expected_revision: &str,
        scope: std::ops::Range<usize>,
        replacement: &[u8],
    ) -> Result<(), String> {
        const INVALID_SCOPE: &str = "Select a single layout expression in a UTF-8 source file.";
        if self.revision != expected_revision {
            return Err(CHANGED.into());
        }
        let meta = &self.source_meta;
        if meta.permissions().readonly() {
            return Err("The Python file is read-only.".into());
        }
        #[cfg(unix)]
        let executable = {
            use std::os::unix::fs::MetadataExt;
            if meta.nlink() != 1 || meta.mode() & 0o6200 != 0o200 {
                return Err(
                    "Use a writable, single-link Python file without special privileges.".into(),
                );
            }
            meta.mode() & 0o100 != 0
        };
        let original = self.source_bytes()?;
        let text = std::str::from_utf8(&original).map_err(|_| INVALID_SCOPE)?;
        let selected = text.get(scope.clone()).ok_or(INVALID_SCOPE)?;
        if selected.len() == original.len()
            || replacement.contains(&0)
            || std::str::from_utf8(replacement).is_err()
        {
            return Err(INVALID_SCOPE.into());
        }
        if selected.as_bytes() == replacement {
            return Ok(());
        }
        let reviewed = [
            &original[..scope.start],
            replacement,
            &original[scope.end..],
        ]
        .concat();
        platform::save(
            self,
            &Change {
                path: self.source.clone(),
                previous: Some(&original),
                reviewed: &reviewed,
                #[cfg(unix)]
                executable,
            },
        )
    }
}

fn child_table<'a>(
    parent: &'a mut dyn TableLike,
    name: &str,
) -> Result<&'a mut dyn TableLike, String> {
    if !parent.contains_key(name) {
        let mut table = Table::new();
        table.set_implicit(true);
        parent.insert(name, Item::Table(table));
    }
    parent
        .get_mut(name)
        .and_then(Item::as_table_like_mut)
        .ok_or_else(|| INVALID.into())
}

fn update(parent: &mut dyn TableLike, name: &str, data: &Json, depth: usize) -> Result<(), String> {
    let entries = data.as_object().filter(|_| depth <= 2).ok_or(INVALID)?;
    let table = child_table(parent, name)?;
    let had_values = !table.get_values().is_empty();
    let removed = table
        .iter()
        .filter(|(key, _)| !entries.contains_key(*key))
        .map(|(key, _)| key.to_owned())
        .collect::<Vec<_>>();
    for key in removed {
        table.remove(&key);
    }
    for (key, value) in entries {
        if value.is_object() {
            update(table, key, value, depth + 1)?;
            continue;
        }
        let mut replacement = match value {
            Json::String(s) => Value::from(s.as_str()),
            Json::Bool(wrap) if depth == 0 && key == "wrap_result" => Value::from(*wrap),
            Json::Number(rows) if depth == 2 && key == "rows" => {
                Value::from(rows.as_i64().ok_or(INVALID)?)
            }
            Json::Array(values) => {
                let mut array = Array::new();
                for value in values {
                    array.push(value.as_str().ok_or(INVALID)?);
                }
                Value::from(array)
            }
            _ => return Err(INVALID.into()),
        };
        if let Some(item) = table.get_mut(key) {
            let current = item.as_value_mut().ok_or(INVALID)?;
            if let (Some(old), Some(new)) = (current.as_array_mut(), replacement.as_array()) {
                if old.len() == new.len() {
                    for (index, next) in new.iter().enumerate() {
                        if old.get(index).and_then(Value::as_str) != next.as_str() {
                            old.replace(index, next.clone());
                        }
                    }
                    continue;
                }
            }
            // Keep the original spelling and decoration of equal scalars.
            let unchanged = match &replacement {
                Value::String(v) => current.as_str() == Some(v.value().as_str()),
                Value::Integer(v) => current.as_integer() == Some(*v.value()),
                Value::Boolean(v) => current.as_bool() == Some(*v.value()),
                _ => false,
            };
            if !unchanged {
                *replacement.decor_mut() = current.decor().clone();
                *current = replacement;
            }
        } else {
            table.insert(key, Item::Value(replacement));
        }
    }
    if table.is_empty() {
        parent.remove(name);
    } else if had_values && table.get_values().is_empty() {
        // The last direct setting was reset but a nested field still exists.
        if let Some(section) = parent.get_mut(name).and_then(Item::as_table_mut) {
            section.set_implicit(true);
        }
    }
    Ok(())
}

// A reset can remove the key that owns a comment. Retain those notes as
// standalone lines. Use TOML tokens so '#' in a quoted label stays private.
fn keep_comments(original: &str, next: &mut String) {
    fn comments(text: &str) -> impl Iterator<Item = &str> {
        toml_parser::Source::new(text)
            .lex()
            .filter(|token| token.kind() == toml_parser::lexer::TokenKind::Comment)
            .map(|token| &text[token.span().start()..token.span().end()])
    }
    let mut surviving = comments(next).peekable();
    let mut notes = String::new();
    for comment in comments(original) {
        if surviving.next_if_eq(&comment).is_none() {
            notes.push_str(comment);
            notes.push('\n');
        }
    }
    drop(surviving);
    if !notes.is_empty() && !next.is_empty() && !next.ends_with('\n') {
        next.push('\n');
    }
    next.push_str(&notes);
}

// Use the same recognizable, unpredictable name on every platform.
// A surviving file may be a proposal or a displaced original.
fn staging_name() -> Result<String, String> {
    let mut bytes = [0; 16];
    getrandom::fill(&mut bytes).map_err(|_| WRITE)?;
    Ok(format!(
        ".guibuilder-{:032x}.tmp",
        u128::from_be_bytes(bytes)
    ))
}

#[cfg(unix)]
mod platform {
    use super::*;
    use rustix::fs::{openat, unlinkat, AtFlags, Mode, OFlags};

    const READ_FLAGS: OFlags = OFlags::RDONLY
        .union(OFlags::NOFOLLOW)
        .union(OFlags::CLOEXEC)
        .union(OFlags::NONBLOCK);

    pub(super) fn directory(path: &Path) -> io::Result<File> {
        let mut dir = File::open("/")?;
        for part in path.parent().unwrap().iter().skip(1) {
            dir = openat(&dir, part, READ_FLAGS | OFlags::DIRECTORY, Mode::empty())?.into();
        }
        Ok(dir)
    }

    pub(super) fn open(dir: &File, path: &Path) -> io::Result<File> {
        Ok(openat(dir, path.file_name().unwrap(), READ_FLAGS, Mode::empty())?.into())
    }

    pub(super) fn save(before: &Snapshot, change: &Change<'_>) -> Result<(), String> {
        // Keep the original directory pinned. Independently opened descriptors
        // contend even if two threads save from the very same snapshot.
        let dir: File = openat(
            &before.directory,
            ".",
            READ_FLAGS | OFlags::DIRECTORY,
            Mode::empty(),
        )
        .map_err(|_| READ)?
        .into();
        dir.try_lock().map_err(|_| BUSY)?;
        let result = save_locked(before, &dir, change);
        // A concurrent fork may briefly share the descriptor until exec.
        let _ = dir.unlock();
        result
    }

    fn save_locked(before: &Snapshot, dir: &File, change: &Change<'_>) -> Result<(), String> {
        crate::transaction::check_locked(dir)?;
        let tmp = staging_name()?;
        let flags = OFlags::WRONLY | OFlags::CREATE | OFlags::EXCL | OFlags::CLOEXEC;
        let mut mode = Mode::RUSR | Mode::WUSR;
        if change.executable {
            mode |= Mode::XUSR;
        }
        let file: File = openat(dir, &tmp, flags, mode).map_err(|_| WRITE)?.into();
        let staged = rustix::fs::fchmod(&file, mode)
            .map_err(|_| WRITE.to_owned())
            .and_then(|_| before.stage(&file, change.reviewed));
        if let Err(error) = staged {
            let _ = unlinkat(dir, &tmp, AtFlags::empty());
            return Err(error);
        }
        commit(change, dir, &tmp)
    }

    pub(super) fn commit(change: &Change<'_>, dir: &File, tmp: &str) -> Result<(), String> {
        let name = change.path.file_name().unwrap();
        let publish = || {
            #[cfg(any(target_os = "linux", target_os = "macos"))]
            {
                use rustix::fs::{renameat_with, RenameFlags};
                let flags = if change.previous.is_none() {
                    RenameFlags::NOREPLACE
                } else {
                    RenameFlags::EXCHANGE
                };
                renameat_with(dir, tmp, dir, name, flags).map_err(|err| match err {
                    rustix::io::Errno::EXIST | rustix::io::Errno::NOENT => CHANGED.to_string(),
                    _ => WRITE.to_string(),
                })?;
            }
            #[cfg(not(any(target_os = "linux", target_os = "macos")))]
            {
                if change.previous.is_none() {
                    rustix::fs::linkat(dir, tmp, dir, name, AtFlags::empty())
                        .map_err(|_| CHANGED.to_owned())?;
                } else {
                    rustix::fs::renameat(dir, tmp, dir, name).map_err(|_| WRITE.to_owned())?;
                }
            }
            Ok::<(), String>(())
        };
        if let Err(error) = publish() {
            let _ = unlinkat(dir, tmp, AtFlags::empty());
            return Err(error);
        }
        #[cfg(any(target_os = "linux", target_os = "macos"))]
        if let Some(previous) = change.previous {
            // An external editor need not honor our lock. Check the displaced
            // bytes before deleting them, even after the last revision check.
            let mut old = Vec::new();
            if open(dir, Path::new(tmp))
                .and_then(|f| f.take(previous.len() as u64 + 1).read_to_end(&mut old))
                .is_err()
                || old != previous
            {
                let _ = dir.sync_all();
                return Err(format!("An external edit overlapped Save. Compare the saved file with the displaced file in {tmp} before editing again."));
            }
            unlinkat(dir, tmp, AtFlags::empty())
                .map_err(|_| format!("File replaced. Check the previous file left in {tmp}."))?;
        }
        #[cfg(not(any(target_os = "linux", target_os = "macos")))]
        if change.previous.is_none() {
            let _ = unlinkat(dir, tmp, AtFlags::empty());
        }
        dir.sync_all()
            .map_err(|_| "File replaced. Check the file because directory sync failed.".into())
    }
}

#[cfg(not(unix))]
mod platform {
    use super::*;
    #[cfg(windows)]
    use std::os::windows::fs::{MetadataExt, OpenOptionsExt};

    pub(super) fn directory(source: &Path) -> io::Result<PathBuf> {
        source.parent().unwrap().canonicalize()
    }

    pub(super) fn open(dir: &Path, path: &Path) -> io::Result<File> {
        let mut options = File::options();
        options.read(true);
        #[cfg(windows)]
        options.custom_flags(0x0020_0000); // FILE_FLAG_OPEN_REPARSE_POINT
        let file = options.open(dir.join(path.file_name().unwrap()))?;
        #[cfg(windows)]
        if file.metadata()?.file_attributes() & 0x400 != 0 {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        Ok(file)
    }

    pub(super) fn save(before: &Snapshot, change: &Change<'_>) -> Result<(), String> {
        before.check_current()?;
        let dir = directory(&before.source).map_err(|_| READ)?;
        let mut lock = File::options();
        lock.write(true).create_new(true);
        #[cfg(windows)]
        lock.custom_flags(0x0400_0000); // FILE_FLAG_DELETE_ON_CLOSE
        let _lock = lock.open(dir.join(".guibuilder.lock")).map_err(|_| BUSY)?;
        crate::transaction::check_locked(&dir)?;
        let name = staging_name()?;
        let temp = tempfile::Builder::new()
            .prefix(&name)
            .rand_bytes(0)
            .tempfile_in(&dir)
            .map_err(|_| WRITE)?;
        before.stage(temp.as_file(), change.reviewed)?;
        let destination = &change.path;
        if change.previous.is_none() {
            temp.persist_noclobber(destination).map_err(|_| CHANGED)?;
        } else {
            temp.persist(destination).map_err(|_| WRITE)?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::fs;
    use tempfile::{tempdir, TempDir};

    const SCRIPT: &str = "raise RuntimeError('designer imported my script')\n";

    fn project(settings: Option<&str>) -> (TempDir, PathBuf, PathBuf) {
        let dir = tempdir().unwrap();
        let source = dir.path().join("file.py");
        fs::write(&source, SCRIPT).unwrap();
        let source = source.canonicalize().unwrap();
        let path = source.with_extension("hug.toml");
        if let Some(text) = settings {
            fs::write(&path, text).unwrap();
        }
        (dir, source, path)
    }

    #[test]
    fn preview_save_reopen_and_reset_through_hug() {
        let (_dir, source, path) = project(None);
        let before = Snapshot::read(&source).unwrap();
        assert_eq!(before.toml(), "");
        before
            .save(&before.edit("quote", &json!({})).unwrap())
            .unwrap();
        assert!(!path.exists());
        let fields = ["weight".to_string(), "postal.code".to_string()];
        let settings = json!({
            "button": "Get \"quote\"",
            "order": ["postal.code", "weight"],
            "fields": {"postal.code": {"label": "Postal code", "hint": "〒"}}
        });
        let next = before.edit("quote", &settings).unwrap();
        assert!(next.contains("[quote.fields.\"postal.code\"]"));
        assert!(!next.contains("[quote.fields]"));
        assert!(!path.exists());
        before.save(&next).unwrap();
        assert_eq!(
            hug_render::load_presentation(&source, "quote", &fields).unwrap(),
            settings
        );
        let saved = Snapshot::read(&source).unwrap();
        assert_ne!(saved.revision(), before.revision());
        assert_eq!(saved.edit("quote", &settings).unwrap(), next);
        let empty = saved.edit("quote", &json!({})).unwrap();
        assert_eq!(empty, "");
        saved.save(&empty).unwrap();
        assert_eq!(
            hug_render::load_presentation(&source, "quote", &fields).unwrap(),
            json!({})
        );
        assert_eq!(fs::read_to_string(source).unwrap(), SCRIPT);
    }

    #[test]
    fn multiline_height_and_wrapping_retain_comments_and_number_format() {
        let original = "[quote]\r\nwrap_result=false # align\r\n[quote.fields.text]\r\nrows=0x08 # roomy\r\n[other]\r\nbutton='Keep'\r\n";
        let (_dir, source, _path) = project(Some(original));
        let before = Snapshot::read(&source).unwrap();
        let options = |wrap, rows| json!({"wrap_result":wrap,"fields":{"text":{"rows":rows}}});
        assert_eq!(before.edit("quote", &options(false, 8)).unwrap(), original);
        assert_eq!(
            before.edit("quote", &options(true, 8)).unwrap(),
            original.replace("false", "true")
        );
        assert_eq!(
            before.edit("quote", &options(false, 15)).unwrap(),
            original.replace("0x08", "15")
        );
        let reset = before.edit("quote", &json!({})).unwrap();
        assert!(
            reset.contains("# roomy") && reset.contains("# align") && reset.contains("[other]")
        );
        assert!(!reset.contains("rows="));
    }

    #[test]
    fn edit_one_value_preserves_spacing_siblings_and_endings() {
        let input = "# project\n[other]\nbutton='Other'\n\n[\"quote\"] # header\nbutton = 'Call'   # submit\n\n[\"quote\".fields.\"a.b\"]\nlabel  =   'Old'  # units\nhint='Keep'\n# footer";
        let changes = json!({"button":"Call","fields":{"a.b":{"label":"New","hint":"Keep"}}});
        for raw in [
            input.to_string(),
            input.replace('\n', "\r\n"),
            format!("{input}\n"),
        ] {
            let (_dir, source, _path) = project(Some(&raw));
            let snapshot = Snapshot::read(&source).unwrap();
            let after = snapshot.edit("quote", &changes).unwrap();
            assert_eq!(after, raw.replace("'Old'", "\"New\""));
        }
    }

    #[test]
    fn reset_last_direct_setting_keeps_only_the_nested_field() {
        let text =
            "[quote]\r\nbutton = 'Get quote' # call\r\n\r\n[quote.fields.weight]\r\nlabel='kg'\r\n";
        let (_dir, source, _path) = project(Some(text));
        let before = Snapshot::read(&source).unwrap();
        let edited = before
            .edit("quote", &json!({"fields":{"weight":{"label":"kg"}}}))
            .unwrap();
        assert!(!edited.contains("[quote]"));
        assert!(edited.contains("[quote.fields.weight]\r\nlabel='kg'\r\n"));
        assert!(edited.ends_with("# call\r\n"), "{edited:?}");
        assert!(!edited.contains("\r\r"));
    }

    #[test]
    fn sparse_edits_round_trip_inline_and_dotted_keys() {
        let (_dir, path, side) = project(None);
        let fields = ["item".to_string(), "x.y".to_string()];
        for syntax in [
            "",
            "[quote]\n",
            "[quote.fields.item]\nlabel='A'\n",
            "# notes\n[quote]\nbutton = 'Go'\n[quote.fields.item]\nlabel='A'\n",
            "quote={button = 'go'}\n",
            "quote.button='Go'\n",
            "[quote]\nfields.item.label='A'\n",
            "quote.fields.item.label='A'\n",
            "quote = {fields.item.label='A',button='B'}\n",
            "quote = {fields={item={label='A'}}, button='B'}\n",
            "quote = {fields={item.label='A'}, button='B'}\n",
            "[quote.fields]\nitem.label='A'\n",
            "[quote.fields]\nitem={label='A'}\n",
            "[quote]\nbutton='B'\nfields={item={label='A'}}\n",
        ] {
            let sibling = "[other]\nbutton='Sibling'\n";
            let source = format!("{syntax}{sibling}");
            // Exercise every subset of the five changes against each layout.
            for mask in 0..32 {
                fs::write(&side, &source).unwrap();
                let snap = Snapshot::read(&path).unwrap();
                let mut data = json!({});
                if mask & 1 != 0 {
                    data["fields"]["item"]["label"] = json!("Cargo");
                }
                if mask & 2 != 0 {
                    data["fields"]["x.y"]["label"] = json!("日本");
                }
                if mask & 4 != 0 {
                    data["fields"]["item"]["hint"] = json!("A \"\\ #");
                }
                if mask & 8 != 0 {
                    data["button"] = json!("Go");
                }
                if mask & 16 != 0 {
                    data["order"] = json!(["x.y", "item"]);
                }
                let text = snap.edit("quote", &data).unwrap();
                fs::write(&side, &text).unwrap();
                assert_eq!(
                    hug_render::load_presentation(&path, "quote", &fields).unwrap(),
                    data,
                    "{syntax:?} -> {text:?}"
                );
                assert!(text.contains(sibling), "{syntax:?} {text:?}");
                assert_eq!(
                    Snapshot::read(&path).unwrap().edit("quote", &data).unwrap(),
                    text
                );
            }
        }
    }

    #[test]
    fn retain_real_comments_when_resetting_commented_properties() {
        let text = "# notes\n[quote] # panel\nbutton='Price # secret'  # label\norder = [\n  'b', # keep this\n  'a',\n]\n\n[other]\nbutton='Other'\n";
        let (_dir, source, _path) = project(Some(text));
        let before = Snapshot::read(&source).unwrap();
        let changed = before
            .edit("quote", &json!({"button":"Cost","order":["a","b"]}))
            .unwrap();
        assert!(changed.contains("  \"a\", # keep this\n  \"b\",\n]"));
        let reset = before.edit("quote", &json!({})).unwrap();
        assert!(!reset.contains("secret"));
        assert!(!reset.contains("[quote]"));
        assert!(reset.contains("[other]\nbutton='Other'\n"));
        for comment in ["# notes", "# panel", "# label", "# keep this"] {
            assert_eq!(reset.matches(comment).count(), 1);
        }
    }

    #[test]
    fn malformed_or_lossy_edits_do_not_write_or_leak() {
        for text in [
            "[quote]\nbutton = 'private'\nbutton = 'other'\n",
            "[quote]\r\nbutton = 'private'\n",
            "quote.button='private'\nother.button='Two'\nquote.fields.a.label='A'\n",
        ] {
            let (_dir, source, path) = project(Some(text));
            let before = Snapshot::read(&source).unwrap();
            let error = before.edit("quote", &json!({"button":"X"})).unwrap_err();
            assert!(!error.contains("private"));
            assert_eq!(fs::read_to_string(path).unwrap(), text);
        }
    }

    #[test]
    fn invalid_or_oversize_content_is_rejected() {
        let (_dir, source, path) = project(None);
        let before = Snapshot::read(&source).unwrap();
        for data in [
            json!(true),
            json!({"order":[1]}),
            json!({"button":"x".repeat(LIMIT)}),
        ] {
            assert!(before.edit("quote", &data).is_err());
        }
        assert_eq!(before.save(&" ".repeat(LIMIT + 1)).unwrap_err(), TOO_LARGE);
        assert!(before.save("[").is_err());
        assert!(!path.exists());
        for invalid in [vec![0xff], vec![b' '; LIMIT + 1]] {
            fs::write(&path, invalid).unwrap();
            assert!(Snapshot::read(&source).is_err());
        }
        fs::remove_file(&path).unwrap();
        fs::create_dir(&path).unwrap();
        assert!(Snapshot::read(&source).is_err());
    }

    #[test]
    fn conflicting_saves_preserve_external_changes_and_clean_temporary_files() {
        let (dir, source, path) = project(None);
        let missing = Snapshot::read(&source).unwrap();
        fs::write(&path, "").unwrap();
        let blank = Snapshot::read(&source).unwrap();
        assert_ne!(blank.revision(), missing.revision());
        assert_eq!(missing.save("[quote]").unwrap_err(), CHANGED);
        fs::write(&path, "# changed").unwrap();
        assert_eq!(blank.save("[quote]").unwrap_err(), CHANGED);
        let stale = Snapshot::read(&source).unwrap();
        fs::write(&source, SCRIPT.replace("raise", "print")).unwrap();
        assert_eq!(stale.save("[quote]").unwrap_err(), CHANGED);
        assert_eq!(fs::read_to_string(&path).unwrap(), "# changed");
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 2);
        let modified = Snapshot::read(&source).unwrap();
        fs::remove_file(&path).unwrap();
        assert_eq!(modified.save("[quote]").unwrap_err(), CHANGED);
        assert!(!path.exists());
    }

    #[test]
    fn only_one_browser_can_save_a_shared_revision() {
        for original in [None, Some("[quote]\n")] {
            let (_dir, source, path) = project(original);
            let snapshots = [
                Snapshot::read(&source).unwrap(),
                Snapshot::read(&source).unwrap(),
            ];
            let barrier = std::sync::Barrier::new(2);
            let successes = std::thread::scope(|s| {
                let [a, b] = snapshots;
                let submit = |snap: Snapshot, text: &str| {
                    barrier.wait();
                    snap.save(text).is_ok()
                };
                let first = s.spawn(move || submit(a, "# browser one"));
                let second = s.spawn(move || submit(b, "# browser two"));
                usize::from(first.join().unwrap()) + usize::from(second.join().unwrap())
            });
            assert_eq!(successes, 1);
            assert!(matches!(
                fs::read_to_string(path).unwrap().as_str(),
                "# browser one" | "# browser two"
            ));
        }
    }

    pub(super) static INTERRUPT_AFTER_SYNC: std::sync::atomic::AtomicBool =
        std::sync::atomic::AtomicBool::new(false);

    #[test]
    fn interrupted_stage_leaves_original_usable() {
        // Exit without destructors after flushing but before replacement.
        const CHILD: &str = "GUIBUILDER_TEST_INTERRUPTED_STAGE";
        if std::env::var_os(CHILD).is_some() {
            let before = Snapshot::read(&Path::new("file.py").canonicalize().unwrap()).unwrap();
            assert_eq!(before.source_bytes().unwrap(), SCRIPT.as_bytes());
            assert_eq!(before.toml(), "# original");
            INTERRUPT_AFTER_SYNC.store(true, std::sync::atomic::Ordering::Relaxed);
            before.save("# draft").unwrap();
            panic!("did not reach the staged write");
        }
        let (dir, source, path) = project(Some("# original"));
        let status = std::process::Command::new(std::env::current_exe().unwrap())
            .current_dir(dir.path())
            .env(CHILD, "1")
            .arg("--exact")
            .arg("storage::tests::interrupted_stage_leaves_original_usable")
            .status()
            .unwrap();
        assert_eq!(status.code(), Some(59));
        assert_eq!(fs::read_to_string(&path).unwrap(), "# original");
        let root = source.parent().unwrap();
        let artifacts = crate::transaction::pending(root, false).unwrap();
        let [name] = artifacts.as_slice() else {
            panic!("expected only one stage")
        };
        assert!(name.ends_with(".tmp"));
        let snapshot = Snapshot::read(&source).unwrap();
        assert_eq!(
            snapshot.save("# resume").unwrap_err(),
            crate::transaction::RECOVERY
        );
        assert_eq!(fs::read_to_string(&path).unwrap(), "# original");
        assert_eq!(fs::read_to_string(root.join(name)).unwrap(), "# draft");
        let backup = tempfile::tempdir().unwrap();
        fs::rename(root.join(name), backup.path().join(name)).unwrap();
        Snapshot::read(&source).unwrap().save("# resumed").unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), "# resumed");
        assert_eq!(
            fs::read_to_string(backup.path().join(name)).unwrap(),
            "# draft"
        );
        assert!(crate::transaction::pending(root, false).unwrap().is_empty());
    }

    #[cfg(any(target_os = "linux", target_os = "macos"))]
    #[test]
    fn retain_an_external_write_that_raced_the_last_comparison() {
        for original in [None, Some("# initial")] {
            let (dir, source, path) = project(original);
            let before = Snapshot::read(&source).unwrap();
            let tmp = &staging_name().unwrap();
            let staged = File::create_new(dir.path().join(tmp)).unwrap();
            before.stage(&staged, b"# reviewed").unwrap();
            fs::write(&path, "# outside").unwrap();
            let error = platform::commit(
                &before.settings_change("# reviewed"),
                &before.directory,
                tmp,
            )
            .unwrap_err();
            if original.is_some() {
                assert!(error.contains(tmp));
                assert_eq!(
                    fs::read_to_string(dir.path().join(tmp)).unwrap(),
                    "# outside"
                );
                assert_eq!(fs::read_to_string(&path).unwrap(), "# reviewed");
                assert_eq!(
                    crate::transaction::pending(source.parent().unwrap(), false).unwrap(),
                    [tmp.as_str()]
                );
                assert_eq!(
                    Snapshot::read(&source).unwrap().save("# next").unwrap_err(),
                    crate::transaction::RECOVERY
                );
                assert_eq!(
                    fs::read_to_string(dir.path().join(tmp)).unwrap(),
                    "# outside"
                );
            } else {
                assert_eq!(error, CHANGED);
                assert_eq!(fs::read_to_string(&path).unwrap(), "# outside");
            }
        }
    }

    #[cfg(unix)]
    #[test]
    fn refuse_links_and_directory_replacement() {
        use std::os::unix::fs::symlink;
        let (_dir, source, path) = project(None);
        let before = Snapshot::read(&source).unwrap();
        symlink("missing", &path).unwrap();
        assert!(Snapshot::read(&source).is_err());
        assert!(before.save("[quote]").is_err());
        assert!(path.is_symlink());
        fs::remove_file(&path).unwrap();
        fs::hard_link(&source, &path).unwrap();
        assert!(Snapshot::read(&source).is_err());
        fs::remove_file(&path).unwrap();
        let other = tempdir().unwrap();
        let original = other.path().join("old");
        fs::rename(source.parent().unwrap(), &original).unwrap();
        symlink(&original, source.parent().unwrap()).unwrap();
        assert!(before.save("[quote]").is_err());
        assert!(!path.exists());
        fs::remove_file(source.parent().unwrap()).unwrap();
        fs::create_dir(source.parent().unwrap()).unwrap();
        fs::write(&source, SCRIPT).unwrap();
        assert!(before.save("[quote]").is_err());
        assert!(!path.exists());
    }

    #[cfg(unix)]
    #[test]
    fn respect_locks_and_read_only_files() {
        use std::os::unix::fs::PermissionsExt;
        let (dir, source, path) = project(Some("# current"));
        let before = Snapshot::read(&source).unwrap();
        let hold = File::open(dir.path()).unwrap();
        hold.try_lock().unwrap();
        assert_eq!(before.save("[quote]").unwrap_err(), BUSY);
        hold.unlock().unwrap();
        drop(hold);
        fs::set_permissions(&path, fs::Permissions::from_mode(0o400)).unwrap();
        assert!(before.save("[quote]").is_err());
        let readonly = Snapshot::read(&source).unwrap();
        assert!(readonly.save("[quote]").is_err());
        assert_eq!(fs::read_to_string(path).unwrap(), "# current");
    }

    #[test]
    fn selected_layout_save_reopen_and_second_edit_preserve_other_bytes() {
        let (_dir, source, settings) = project(Some("# handwritten\r\n"));
        let prefix = format!("\u{feff}# café\r\n{}\r\n@hug.page('/')\r\ndef home():\r\n    return hug.column(hug.heading('Board'), hug.heading('", "#".repeat(LIMIT));
        let suffix = "'))  # right heading\r\n";
        let raw = format!("{prefix}Board{suffix}");
        fs::write(&source, &raw).unwrap();
        let before = Snapshot::read(&source).unwrap();
        assert_eq!(before.source_bytes().unwrap(), raw.as_bytes());
        let start = prefix.len();
        before
            .save_layout(before.revision(), start..start + 5, "Équipe".as_bytes())
            .unwrap();
        let saved = Snapshot::read(&source).unwrap();
        assert_ne!(saved.revision(), before.revision());
        assert_eq!(
            saved.source_bytes().unwrap(),
            format!("{prefix}Équipe{suffix}").as_bytes()
        );
        saved
            .save_layout(saved.revision(), start..start + "Équipe".len(), b"Posts")
            .unwrap();
        assert_eq!(
            fs::read(&source).unwrap(),
            format!("{prefix}Posts{suffix}").as_bytes()
        );
        assert_eq!(fs::read(&settings).unwrap(), b"# handwritten\r\n");
    }

    #[test]
    fn invalid_layout_ranges_and_versions_leave_both_files_intact() {
        let (_dir, source, settings) = project(None);
        let raw = "# é\n@hug.page('/')\ndef home():\n    return hug.heading('Items')\n";
        fs::write(&source, raw).unwrap();
        let before = Snapshot::read(&source).unwrap();
        let revision = before.revision();
        for span in [0..raw.len(), 0..usize::MAX, 2..3, 3..4] {
            assert!(before.save_layout(revision, span, b"Other").is_err());
        }
        let start = raw.find("Items").unwrap();
        let span = start..start + 5;
        for replacement in [b"\0", b"\xff"] {
            assert!(before
                .save_layout(revision, span.clone(), replacement)
                .is_err());
        }
        assert_eq!(
            before
                .save_layout("old", span.clone(), b"Other")
                .unwrap_err(),
            CHANGED
        );
        assert!(!settings.exists());
        fs::write(&settings, "# updated").unwrap();
        assert_eq!(
            before
                .save_layout(revision, span.clone(), b"Other")
                .unwrap_err(),
            CHANGED
        );
        assert_eq!(fs::read_to_string(&source).unwrap(), raw);
        let latest = Snapshot::read(&source).unwrap();
        let outside = raw.replace("Items", "Stock");
        fs::write(&source, &outside).unwrap();
        assert_eq!(
            latest
                .save_layout(latest.revision(), span, b"Other")
                .unwrap_err(),
            CHANGED
        );
        assert_eq!(fs::read_to_string(&source).unwrap(), outside);
        assert_eq!(fs::read_to_string(&settings).unwrap(), "# updated");
    }

    #[cfg(unix)]
    #[test]
    fn preserve_owner_executable_and_protect_private_or_linked_sources() {
        use std::os::unix::fs::PermissionsExt;
        let (dir, source, _settings) = project(None);
        let page = "@hug.page('/')\ndef home():\n    return hug.heading('Board')\n";
        let start = page.find("Board").unwrap();
        let change = || {
            let before = Snapshot::read(&source).unwrap();
            before.save_layout(before.revision(), start..start + 5, b"Posts")
        };
        for mode in [0o700, 0o600] {
            fs::write(&source, page).unwrap();
            fs::set_permissions(&source, fs::Permissions::from_mode(mode)).unwrap();
            change().unwrap();
            assert_eq!(
                fs::metadata(&source).unwrap().permissions().mode() & 0o777,
                mode
            );
        }
        fs::write(&source, page).unwrap();
        fs::set_permissions(&source, fs::Permissions::from_mode(0o400)).unwrap();
        assert!(change().is_err());
        fs::set_permissions(&source, fs::Permissions::from_mode(0o600)).unwrap();
        fs::hard_link(&source, dir.path().join("also.py")).unwrap();
        assert!(change().is_err());
        assert_eq!(fs::read_to_string(source).unwrap(), page);
    }
}
