//! Read through Hug, edit sparse TOML, then ask Hug to validate the exact candidate.
use crate::{layout, pages, storage::Snapshot};
use hug_render::{describe_presentation, load_presentation, preview, Presentation};
use hug_source::Symbol;
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use similar::TextDiff;
use std::path::{Path, PathBuf};

const STALE: &str = "The source or settings changed. Compare with disk before saving.";
const MISSING: &str =
    "Function unavailable. Check for a rename or a change to __all__, then reopen the project.";

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "lowercase", deny_unknown_fields)]
pub enum Action {
    Project,
    Layout {
        target: usize,
        revision: String,
        edits: Vec<layout::Edit>,
        mode: pages::Mode,
        digest: Option<String>,
    },
    Open {
        target: usize,
    },
    Status {
        target: usize,
    },
    Preview {
        target: usize,
        revision: String,
        overrides: Value,
    },
    Review {
        target: usize,
        revision: String,
        overrides: Value,
    },
    Save {
        target: usize,
        revision: String,
        overrides: Value,
        digest: String,
    },
}

pub struct Project {
    root: PathBuf,
    targets: Vec<Target>,
}

struct Target {
    source: PathBuf,
    name: String,
    line: usize,
}

impl From<Symbol> for Target {
    fn from(s: Symbol) -> Self {
        Self {
            source: s.path,
            name: s.name,
            line: s.line,
        }
    }
}

impl Project {
    pub fn discover(path: &Path) -> Result<Self, String> {
        let root = path
            .canonicalize()
            .map_err(|_| "Select a readable project directory.")?;
        let targets = hug_source::discover(&root)?
            .into_iter()
            .filter(|s| s.public && s.path.starts_with(&root))
            .map(Target::from)
            .collect();
        Ok(Self { root, targets })
    }

    pub fn file(path: &Path) -> Result<Self, String> {
        let root = path
            .parent()
            .filter(|_| path.is_absolute())
            .ok_or(MISSING)?
            .to_owned();
        if path.canonicalize().as_deref().ok() != Some(path) {
            return Err(MISSING.into());
        }
        let targets = hug_source::discover_file(&root, path)?
            .into_iter()
            .filter(|s| s.public && s.path == path)
            .map(Target::from)
            .collect();
        Ok(Self { root, targets })
    }

    pub fn one(path: &Path, name: &str) -> Result<Self, String> {
        let root = path
            .parent()
            .filter(|_| path.is_absolute())
            .ok_or(MISSING)?
            .to_owned();
        let symbol = find(path, name)?;
        Ok(Self {
            root,
            targets: vec![symbol.into()],
        })
    }

    fn target(&self, id: usize) -> Result<&Target, String> {
        self.targets.get(id).ok_or_else(|| MISSING.into())
    }

    pub fn handle(&self, action: Action) -> Result<Value, String> {
        let (id, revision, overrides, digest) = match action {
            Action::Project => {
                let targets = self
                    .targets
                    .iter()
                    .map(|t| {
                        let file = t.source.strip_prefix(&self.root).unwrap_or(&t.source);
                        json!({"name": t.name, "file": file.to_string_lossy(), "line": t.line})
                    })
                    .collect::<Vec<_>>();
                return Ok(json!({"version":1, "targets":targets}));
            }
            Action::Layout {
                target,
                revision,
                edits,
                mode,
                digest,
            } => {
                let t = self.target(target)?;
                return pages::change(&t.source, &t.name, &revision, &edits, mode, digest);
            }
            Action::Status { target } => {
                let snapshot = Snapshot::read(&self.target(target)?.source)?;
                return Ok(json!({"revision":snapshot.revision()}));
            }
            Action::Open { target } => return self.target(target)?.open(),
            Action::Preview {
                target,
                revision,
                overrides,
            } => {
                let change = self.target(target)?.change(&revision, overrides)?;
                return Ok(json!({"html":change.html}));
            }
            Action::Review {
                target,
                revision,
                overrides,
            } => (target, revision, overrides, None),
            Action::Save {
                target,
                revision,
                overrides,
                digest,
            } => (target, revision, overrides, Some(digest)),
        };
        let target = self.target(id)?;
        let change = target.change(&revision, overrides)?;
        let expected = format!(
            "{:x}",
            Sha256::new()
                .chain_update(&revision)
                .chain_update(target.name.as_bytes())
                .chain_update([0])
                .chain_update(&change.text)
                .finalize()
        );
        if let Some(digest) = digest {
            if digest != expected {
                return Err("Draft changed. Review the latest changes before saving.".into());
            }
            change.snapshot.save(&change.text)?;
            return target.open();
        }
        // No unchanged lines from other functions or nearby comments.
        let diff = TextDiff::from_lines(change.snapshot.toml(), &change.text)
            .unified_diff()
            .context_radius(0)
            .to_string();
        Ok(json!({"diff":diff,"digest":expected}))
    }
}

struct Change {
    snapshot: Snapshot,
    html: String,
    text: String,
}

fn find(path: &Path, name: &str) -> Result<Symbol, String> {
    if path.canonicalize().as_deref().ok() != Some(path) {
        return Err(MISSING.into());
    }
    let mut symbols = hug_source::discover_file(path.parent().ok_or(MISSING)?, path)?
        .into_iter()
        .filter(|s| s.public && s.path == path && s.name == name);
    let symbol = symbols.next().ok_or(MISSING)?;
    if symbols.next().is_some() {
        return Err(MISSING.into());
    }
    Ok(symbol)
}

impl Target {
    fn open(&self) -> Result<Value, String> {
        let before = Snapshot::read(&self.source)?;
        let symbol = find(&self.source, &self.name)?;
        if let Some(page) = pages::describe(&self.source, &self.name, &before)? {
            return Ok(page);
        }
        let fields = &symbol.fields;
        let names: Vec<_> = fields.iter().map(|f| f.name.clone()).collect();
        let overrides = load_presentation(&self.source, &self.name, &names)?;
        let saved = preview::candidate(&symbol, before.toml())?;
        let html = preview::render(&symbol, &saved)?;
        let defaults =
            describe_presentation(&names, &self.name, &Presentation::default(), "inferred");
        let settings = self.source.with_extension("hug.toml");
        if Snapshot::read(&self.source)?.revision() != before.revision() {
            return Err(STALE.into());
        }
        Ok(json!({
            "revision":before.revision(), "name":self.name,
            "settings":settings.file_name().unwrap_or_default().to_string_lossy(),
            "line":symbol.line, "fields":fields, "warnings":symbol.warnings,
            "overrides":overrides, "defaults":defaults, "html":html
        }))
    }

    fn change(&self, revision: &str, overrides: Value) -> Result<Change, String> {
        let snapshot = Snapshot::read(&self.source)?;
        if snapshot.revision() != revision {
            return Err(STALE.into());
        }
        let symbol = find(&self.source, &self.name)?;
        if pages::describe(&self.source, &self.name, &snapshot)?.is_some() {
            return Err("Use the page layout inspector for this function.".into());
        }
        // Never turn a malformed or stale file into an implicit reset.
        preview::candidate(&symbol, snapshot.toml())?;
        serde_json::from_value::<Presentation>(overrides.clone())
            .map_err(|_| "Use only Hug presentation properties supported by this form.")?;
        let text = snapshot.edit(&self.name, &overrides)?;
        let presentation = preview::candidate(&symbol, &text)?;
        let html = preview::render(&symbol, &presentation)?;
        if Snapshot::read(&self.source)?.revision() != revision {
            return Err(STALE.into());
        }
        Ok(Change {
            snapshot,
            text,
            html,
        })
    }
}
