//! Explicit application operations have a separate review path. Their
//! destinations and current text come only from a selected discovered page.
use super::{Project, Target, STALE};
use crate::{
    pages::{self, Mode},
    storage::Snapshot,
    transaction::{Change, Dependency, Transaction},
};
use hug_author::{Component, Intent, Workspace};
use hug_render::preview;
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    path::Path,
    sync::{atomic::Ordering, Arc},
};

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    Route {
        route: String,
    },
    Duplicate {
        name: String,
        route: String,
    },
    Remove,
    Connect {
        path: Vec<usize>,
        binding: Option<String>,
    },
    Attach {
        intent: Intent,
    },
}

const CHECK: &str =
    "Review the selected Python module, its routes and access before applying this change.";
const MODULE: &str = "Choose an unambiguous standalone page in this project.";
fn name(path: &Path) -> Result<&str, String> {
    path.file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| MODULE.to_owned())
}

pub(super) fn inputs(
    source_path: &Path,
    snapshot: &Snapshot,
) -> Result<(Workspace, Vec<Dependency>), String> {
    let path = name(source_path)?;
    let directory = source_path.parent().ok_or(MODULE)?;
    let original = snapshot.source_bytes()?;
    let mut files = Workspace::from([(
        path.to_owned(),
        std::str::from_utf8(&original)
            .map_err(|_| MODULE)?
            .to_owned(),
    )]);
    let mut dependencies = vec![(
        Path::new(path).with_extension("hug.toml"),
        snapshot.companion_bytes(),
    )];
    // Include siblings for reference checks even when there is no
    // direct import from the page. Keep their contents on the server.
    let mut remaining = 16usize * 1024 * 1024;
    let mut siblings = std::collections::BTreeSet::new();
    for entry in std::fs::read_dir(directory).map_err(|_| MODULE)? {
        let sibling = entry.map_err(|_| MODULE)?.path();
        if sibling == source_path {
            continue;
        }
        if sibling.file_name().is_some_and(|s| s == "hug") {
            return Err(MODULE.into());
        }
        if sibling.extension().is_some_and(|e| e == "py") {
            siblings.insert(sibling);
        }
    }
    for sibling in siblings {
        let file = name(&sibling)?;
        let source = Snapshot::read(&sibling)?;
        let bytes = source.source_bytes()?;
        remaining = remaining
            .checked_sub(bytes.len())
            .ok_or("Choose a smaller project for cross-file review.")?;
        files.insert(
            file.into(),
            std::str::from_utf8(&bytes).map_err(|_| MODULE)?.to_owned(),
        );
        dependencies.push((file.into(), Some(bytes)));
        dependencies.push((
            Path::new(file).with_extension("hug.toml"),
            source.companion_bytes(),
        ));
    }
    Ok((files, dependencies))
}

// Workspace analysis needs all siblings to find references. Only currently
// selected, public catalog targets may be used for new form or table bindings.
fn selectable(root: &Component, directory: &Path, targets: &[Arc<Target>]) -> bool {
    match root {
        Component::Column { children } | Component::Row { children } => {
            children.iter().all(|c| selectable(c, directory, targets))
        }
        Component::Table { target, .. } | Component::Form { target, .. } => {
            targets.iter().any(|item| {
                !item.removed.load(Ordering::Relaxed)
                    && item.name == target.name
                    && item.source.parent() == Some(directory)
                    && item
                        .source
                        .file_name()
                        .is_some_and(|name| name == target.path.as_str())
            })
        }
        _ => true,
    }
}

impl Project {
    pub fn manage(
        &self,
        id: usize,
        revision: &str,
        op: Operation,
        mode: Mode,
        digest: Option<String>,
        acknowledged: bool,
    ) -> Result<Value, String> {
        let selected = self.target(id)?;
        let path = name(&selected.source)?;
        let directory = selected.source.parent().ok_or(MODULE)?;
        let snapshot = Snapshot::read(&selected.source)?;
        if pages::revision(&selected.source, &snapshot)? != revision {
            return Err(STALE.into());
        }
        let (files, dependencies) = inputs(&selected.source, &snapshot)?;
        let page = &selected.name;
        if !hug_source::pages_in_workspace(Path::new(path), &files[path], &files)?
            .iter()
            .any(|p| &p.name == page)
        {
            return Err(MODULE.into());
        }
        let mut focus = Some(page.as_str());
        let proposal = match &op {
            Operation::Route { route } => hug_author::change_route(&files, path, page, route),
            Operation::Duplicate { name, route } => {
                focus = Some(name);
                hug_author::duplicate_page(&files, path, page, name, route)
            }
            Operation::Remove => {
                focus = None;
                hug_author::remove_page(&files, path, page)
            }
            Operation::Connect {
                path: indices,
                binding,
            } => hug_author::connect(&files, path, page, indices, binding.as_deref()),
            Operation::Attach { intent } => {
                let Intent::CreatePage {
                    path: entry,
                    name,
                    root,
                    ..
                } = intent;
                if entry != path {
                    return Err(MODULE.into());
                }
                if !selectable(root, directory, &self.targets.lock().map_err(|_| STALE)?) {
                    return Err(
                        "Reopen the full project to select public functions from sibling modules."
                            .into(),
                    );
                }
                focus = Some(name);
                hug_author::attach_page(&files, intent)
            }
        }
        .map_err(|e| e.join(" "))?;
        if proposal.files.len() != 1 {
            return Err(CHECK.into());
        }
        let after = proposal.files.get(path).ok_or(CHECK)?;
        let tx = Transaction::prepare(
            directory,
            vec![Change {
                path: path.into(),
                before: Some(files[path].as_bytes().to_vec()),
                after: Some(after.as_bytes().to_vec()),
            }],
            dependencies,
        )?;
        if matches!(mode, Mode::Save) {
            if digest.as_deref() != Some(tx.digest()) || !acknowledged {
                return Err(CHECK.into());
            }
            return self.commit_management(&selected, focus, tx, proposal.review);
        }
        let next = focus.and_then(|name| proposal.pages.iter().find(|p| p.name == name));
        let mut response =
            json!({"html":next.map(preview::page),"page":next,"settings":path,"name":focus});
        if matches!(mode, Mode::Review) {
            response["review"] = json!(proposal.review);
            response["diff"] = json!(similar::TextDiff::from_lines(&files[path], after)
                .unified_diff()
                .context_radius(0)
                .to_string());
            response["digest"] = json!(tx.digest());
        }
        Ok(response)
    }

    // Indices survive additions and removals. Another tab cannot silently
    // start editing a different target when its selected page disappears.
    pub(super) fn refresh_module(&self, path: &Path, focus: Option<&str>) -> Result<Value, String> {
        let available = hug_source::discover_file(path.parent().ok_or(MODULE)?, path)?;
        let mut targets = self.targets.lock().map_err(|_| STALE)?;
        let mut next = None;
        let mut visible = std::collections::BTreeSet::new();
        for target in targets.iter().filter(|t| t.source == *path) {
            if !target.removed.swap(true, Ordering::Relaxed) {
                visible.insert(target.name.clone());
            }
        }
        for symbol in available
            .into_iter()
            .filter(|s| s.public && s.path == *path)
        {
            let requested = focus == Some(symbol.name.as_str());
            let index = targets
                .iter()
                .position(|t| t.source == *path && t.name == symbol.name);
            if !requested && !visible.contains(&symbol.name) {
                continue;
            }
            let target = Arc::new(Target::from(symbol));
            let index = if let Some(index) = index {
                targets[index] = target;
                index
            } else {
                targets.push(target);
                targets.len() - 1
            };
            if requested {
                next = Some(index);
            }
        }
        Ok(json!({"target":next}))
    }
}
