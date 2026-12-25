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
    collections::BTreeSet,
    path::Path,
    sync::{atomic::Ordering, Arc},
};

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    Route {
        route: String,
    },
    Rename {
        name: String,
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
        intent: Box<Intent>,
        actor: Option<hug_author::Target>,
    },
}

const CHECK: &str =
    "Review the selected Python module, its routes and access before applying this change.";
const ACCESS: &str =
    "Check the page's access provider and imports in Python before changing connections.";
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
    let mut siblings = BTreeSet::new();
    for entry in std::fs::read_dir(directory).map_err(|_| MODULE)? {
        let sibling = entry.map_err(|_| MODULE)?.path();
        if sibling != source_path && sibling.extension().is_some_and(|e| e == "py") {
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
    check_imports(directory, &files)?;
    Ok((files, dependencies))
}

// A package, native extension or alternate spelling can win import
// resolution. Never descend into a sibling directory or follow links.
pub(crate) fn check_imports(directory: &Path, files: &Workspace) -> Result<(), String> {
    let mut names: BTreeSet<_> = files
        .keys()
        .filter_map(|key| key.strip_suffix(".py"))
        .map(str::to_ascii_lowercase)
        .collect();
    names.insert("hug".to_owned());
    for entry in std::fs::read_dir(directory).map_err(|_| MODULE)? {
        let entry = entry.map_err(|_| MODULE)?;
        let label = entry.file_name();
        let file = label.to_string_lossy();
        let lower = file.to_ascii_lowercase();
        if lower == "__init__.py" || lower == "hug.py" || lower == "hug" {
            return Err(MODULE.into());
        }
        if names.contains(&lower) && !entry.file_type().map_err(|_| MODULE)?.is_file() {
            return Err(MODULE.into());
        }
        if let Some((stem, ext)) = lower.split_once('.') {
            if names.contains(stem)
                && (ext
                    .rsplit('.')
                    .next()
                    .is_some_and(|suffix| matches!(suffix, "so" | "pyd"))
                    || (ext == "py" && !files.contains_key(file.as_ref())))
            {
                return Err(MODULE.into());
            }
        }
    }
    Ok(())
}

// Workspace analysis needs all siblings to find references. Only currently
// selected, public catalog targets may be used for new form or table bindings.
fn visible(target: &hug_author::Target, directory: &Path, targets: &[Arc<Target>]) -> bool {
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

fn selectable(root: &Component, directory: &Path, targets: &[Arc<Target>]) -> bool {
    match root {
        Component::Column { children } | Component::Row { children } => {
            children.iter().all(|c| selectable(c, directory, targets))
        }
        Component::Table { target, .. } | Component::Form { target, .. } => {
            visible(target, directory, targets)
        }
        _ => true,
    }
}

fn guarded(
    files: &Workspace,
    path: &str,
    text: &str,
    name: &str,
) -> Result<Option<hug_source::ActorPageLayout>, String> {
    let mut pages = hug_source::pages_with_actor_in_workspace(Path::new(path), text, files)?
        .into_iter()
        .filter(|p| p.layout.name == name);
    let page = pages.next();
    if pages.next().is_some() {
        return Err(ACCESS.into());
    }
    Ok(page)
}

// Missing guarded layout evidence can also mean a computed provider or
// unresolved import. Only a separately verified public route can use connect.
fn provider(
    files: &Workspace,
    path: &str,
    page: &str,
) -> Result<Option<hug_author::Target>, String> {
    let text = &files[path];
    let mut routes = hug_author::routes::inspect(path, text)?
        .into_iter()
        .filter(|route| route.name == page);
    let protected = routes
        .next()
        .and_then(|route| route.provider_declared)
        .ok_or(ACCESS)?;
    if routes.next().is_some() {
        return Err(ACCESS.into());
    }
    if !protected {
        return Ok(None);
    }
    let actor = guarded(files, path, text, page)?.ok_or(ACCESS)?.actor;
    Ok(Some(hug_author::Target {
        name: actor.name,
        path: actor.path,
    }))
}

pub(super) fn preview_page(
    files: &Workspace,
    path: &str,
    text: &str,
    page: Option<&hug_source::PageLayout>,
) -> Result<Value, String> {
    let resolved = page
        .map(|p| guarded(files, path, text, &p.name))
        .transpose()?
        .flatten();
    let page = resolved.as_ref().map(|p| &p.layout).or(page);
    let mut value = json!({"page":page,"html":page.map(preview::page),"settings":path});
    if let Some(guarded) = resolved {
        let actor = guarded.actor;
        let source = if actor.path == path {
            text
        } else {
            files.get(&actor.path).ok_or(ACCESS)?
        };
        let prefix = source.get(..actor.definition.start).ok_or(ACCESS)?;
        let line = 1 + prefix.replace("\r\n", "\n").matches(['\r', '\n']).count();
        value["actor"] = json!({"path":actor.path,"name":actor.name,"line":line});
    }
    Ok(value)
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
            Operation::Rename { name } => {
                focus = Some(name);
                hug_author::rename_page(&files, path, page, name)
            }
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
            } => match provider(&files, path, page)? {
                None => hug_author::connect(&files, path, page, indices, binding.as_deref()),
                Some(actor) => hug_author::connect_with_actor(
                    &files, path, page, indices, binding.as_deref(), &actor,
                ).map(|mut proposal| {
                    proposal.review.push(format!(
                        "The page retains {} from {}. Review access to the refreshed data independently.",
                        actor.name, actor.path
                    ));
                    proposal
                }),
            },
            Operation::Attach { intent, actor } => {
                let Intent::CreatePage {
                    path: entry,
                    name,
                    root,
                    ..
                } = intent.as_ref();
                if entry != path {
                    return Err(MODULE.into());
                }
                let targets = self.targets.lock().map_err(|_| STALE)?;
                if !selectable(root, directory, &targets)
                    || actor
                        .as_ref()
                        .is_some_and(|a| !visible(a, directory, &targets))
                {
                    return Err(
                        "Reopen the full project to select public functions from sibling modules."
                            .into(),
                    );
                }
                drop(targets);
                focus = Some(name);
                match actor {
                    Some(actor) => hug_author::attach_with_actor(&files, intent, actor),
                    None => hug_author::attach_page(&files, intent),
                }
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
        let mut response = preview_page(&files, path, after, next)?;
        response["name"] = json!(focus);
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
        let mut visible = BTreeSet::new();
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
