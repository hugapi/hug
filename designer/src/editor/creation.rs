//! Create a new module only from Hug's pure, typed proposal. No project
//! content supplied by the client is interpreted as Python or a disk path.
use crate::{
    editor::{self, Project},
    pages::Mode,
    storage::Snapshot,
    transaction::{Change, Dependency, Transaction},
};
use hug_author::{Component, Intent, Workspace};
use hug_render::preview;
use serde_json::{json, Value};
use similar::TextDiff;
use std::{
    collections::BTreeSet,
    path::{Path, PathBuf},
};

const STALE: &str =
    "The selected functions or the new file changed. Review the latest project before saving.";
const UNKNOWN: &str = "Select public functions in Python modules beside the new page.";
const INVALID: &str = "Check the proposed Python module and route.";
const REVIEW: &str = "Review the exact file and acknowledge its imports and access before saving.";

pub struct History {
    inverse: Transaction,
    pub target: usize,
    removing: bool,
}

fn sources(node: &Component, names: &mut BTreeSet<(String, String)>) {
    match node {
        Component::Column { children } | Component::Row { children } => {
            for child in children {
                sources(child, names);
            }
        }
        Component::Form { target, .. } | Component::Table { target, .. } => {
            names.insert((target.path.clone(), target.name.clone()));
        }
        _ => (),
    }
}

fn diff(tx: &Transaction) -> Result<String, String> {
    let mut result = String::new();
    for change in tx.changes() {
        let before = std::str::from_utf8(change.before.as_deref().unwrap_or_default())
            .map_err(|_| INVALID)?;
        let after = std::str::from_utf8(change.after.as_deref().unwrap_or_default())
            .map_err(|_| INVALID)?;
        let path = change.path.to_str().ok_or(INVALID)?;
        result.push_str(
            &TextDiff::from_lines(before, after)
                .unified_diff()
                .header(
                    if change.before.is_some() {
                        path
                    } else {
                        "/dev/null"
                    },
                    if change.after.is_some() {
                        path
                    } else {
                        "/dev/null"
                    },
                )
                .to_string(),
        );
    }
    Ok(result)
}

impl Project {
    fn workspace(&self, root: &Component) -> Result<(Workspace, Vec<Dependency>), String> {
        let mut names = BTreeSet::new();
        sources(root, &mut names);
        let mut inputs = Workspace::new();
        let mut dependencies = Vec::new();
        let targets = self.targets.lock().map_err(|_| STALE)?;
        for (path, name) in names {
            if Path::new(&path).file_name().and_then(|v| v.to_str()) != Some(path.as_str()) {
                return Err(UNKNOWN.into());
            }
            let t = targets
                .iter()
                .find(|t| {
                    t.name == name
                        && t.source.parent() == Some(&self.root)
                        && t.source.file_name().is_some_and(|s| s == path.as_str())
                })
                .ok_or(UNKNOWN)?;
            if inputs.contains_key(&path) {
                continue;
            }
            let snapshot = Snapshot::read(&t.source)?;
            let bytes = snapshot.source_bytes()?;
            let text = String::from_utf8(bytes).map_err(|_| UNKNOWN)?;
            let relative = PathBuf::from(&path);
            dependencies.push((
                relative.with_extension("hug.toml"),
                snapshot.companion_bytes(),
            ));
            dependencies.push((relative, Some(text.as_bytes().to_vec())));
            inputs.insert(path, text);
        }
        Ok((inputs, dependencies))
    }

    pub fn create(
        &self,
        intent: Intent,
        mode: Mode,
        digest: Option<String>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        let Intent::CreatePage {
            path, name, root, ..
        } = &intent;
        let (inputs, deps) = self.workspace(root)?;
        // Do not follow project links or inspect package contents. Local
        // modules or packages can otherwise shadow the proposed imports.
        for entry in std::fs::read_dir(&self.root).map_err(|_| STALE)? {
            let file = entry.map_err(|_| STALE)?.file_name();
            let file = file.to_string_lossy();
            if ["hug", "hug.py", "__init__.py"]
                .iter()
                .any(|key| file.eq_ignore_ascii_case(key))
                || inputs.keys().chain(std::iter::once(path)).any(|key| {
                    file.eq_ignore_ascii_case(key.trim_end_matches(".py"))
                        || (file.eq_ignore_ascii_case(key) && (key == path || file != *key))
                })
            {
                return Err("Choose a standalone project and a new, unambiguous file name. Check for an existing module, package or local copy of hug.".into());
            }
        }
        let proposal = hug_author::plan(&inputs, &intent).map_err(|errors| errors.join(" "))?;
        let [page] = proposal.pages.as_slice() else {
            return Err(INVALID.into());
        };
        if proposal.files.len() != 1 || &page.name != name || inputs.contains_key(path) {
            return Err(INVALID.into());
        }
        let text = proposal.files.get(path).ok_or(INVALID)?;
        let tx = Transaction::prepare(
            &self.root,
            vec![Change {
                path: path.into(),
                before: None,
                after: Some(text.as_bytes().to_vec()),
            }],
            deps,
        )?;
        if matches!(mode, Mode::Save) {
            if !acknowledged || digest.as_deref() != Some(tx.digest()) {
                return Err(REVIEW.into());
            }
            let mut history = self.history.lock().map_err(|_| STALE)?;
            let inverse = tx.commit()?;
            let source = self.root.join(path);
            let symbol = editor::find(&source, name)?;
            let mut targets = self.targets.lock().map_err(|_| STALE)?;
            let target = targets
                .iter()
                .position(|t| t.source == source && t.name == *name)
                .unwrap_or_else(|| {
                    targets.push(std::sync::Arc::new(symbol.into()));
                    targets.len() - 1
                });
            *history = Some(History {
                inverse,
                target,
                removing: true,
            });
            return Ok(json!({"target":target}));
        }
        let mut response = json!({"page":page,"html":preview::page(page),"settings":path,"name":name,"line":page.line});
        if matches!(mode, Mode::Review) {
            response["review"] = json!(proposal.review);
            response["digest"] = json!(tx.digest());
            response["diff"] = json!(diff(&tx)?);
        }
        Ok(response)
    }

    // An undo is itself a source change. Require a separate review and
    // refuse replacement when the project has moved on since the save.
    pub fn history(&self, target: usize, digest: Option<String>) -> Result<Value, String> {
        let mut slot = self.history.lock().map_err(|_| STALE)?;
        let history = slot.as_ref().filter(|h| h.target == target).ok_or(STALE)?;
        if let Some(digest) = digest {
            if history.inverse.digest() != digest {
                return Err(REVIEW.into());
            }
            let entry = slot.take().ok_or(STALE)?;
            let inverse = entry.inverse.commit()?;
            *slot = Some(History {
                inverse,
                target,
                removing: !entry.removing,
            });
            Ok(json!({"removed":entry.removing,"target":target}))
        } else {
            Ok(
                json!({"target":target,"removing":history.removing,"digest":history.inverse.digest(),"diff":diff(&history.inverse)?}),
            )
        }
    }
}
