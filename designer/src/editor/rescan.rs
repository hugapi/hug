//! Refresh discovery only on an explicit request. A target index identifies
//! one file and public Python name throughout this editor process.
use super::{Project, Target, STALE};
use crate::transaction;
use hug_source::Symbol;
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, BTreeSet},
    io,
    path::{Path, PathBuf},
    sync::{atomic::Ordering, Arc},
};

const CHECK: &str = "Could not refresh the project. The previous list is unchanged. Check Python syntax, duplicate names and file permissions.";
const MOVED: &str =
    "The project folder or selected file is no longer a regular local path. Reopen the project.";

pub(super) enum Scope {
    Directory,
    File(PathBuf),
    Function(PathBuf, String),
}

impl Scope {
    pub(super) fn recursive(&self) -> bool {
        matches!(self, Self::Directory)
    }

    fn scan(
        &self,
        root: &Path,
        prior: &[(Arc<Target>, bool)],
    ) -> Result<(Vec<Symbol>, bool), String> {
        if !root.is_dir() || root.canonicalize().as_deref().ok() != Some(root) {
            return Err(MOVED.into());
        }
        let (mut symbols, page) =
            match self {
                Self::Directory => super::adaptive::scan(root).map_err(|_| CHECK)?,
                Self::File(primary) | Self::Function(primary, _) => {
                    // Explicitly authored pages and functions can live beside a
                    // restricted launch. Keep those names without listing others.
                    let mut allowed: BTreeMap<&Path, BTreeSet<&str>> = BTreeMap::new();
                    let original = allowed.entry(primary).or_default();
                    if let Self::Function(_, name) = self {
                        original.insert(name);
                    }
                    for (target, removed) in prior {
                        // A temporarily missing authored name can return.
                        // Undo and unconfirmed history entries stay dormant.
                        if !removed || target.retired_by_scan {
                            allowed
                                .entry(&target.source)
                                .or_default()
                                .insert(&target.name);
                        }
                    }
                    let mut symbols = Vec::new();
                    let mut page = false;
                    for (path, names) in allowed {
                        match path.symlink_metadata() {
                            Err(e) if e.kind() == io::ErrorKind::NotFound => continue,
                            Ok(meta)
                                if meta.is_file()
                                    && path.canonicalize().as_deref().ok() == Some(path) => {}
                            _ => return Err(MOVED.into()),
                        }
                        let whole = matches!(self, Self::File(file) if path == file);
                        let (current, declared) =
                            hug_source::adaptive::module(path).map_err(|_| CHECK)?;
                        page |= declared;
                        symbols.extend(current.into_iter().filter(|s| {
                            s.path == path && (whole || names.contains(s.name.as_str()))
                        }));
                    }
                    (symbols, page)
                }
            };
        symbols.retain(|s| s.public && s.path.starts_with(root));
        Ok((symbols, page))
    }
}

impl Project {
    pub(super) fn catalog(&self, refresh: bool) -> Result<Value, String> {
        let recovery = transaction::pending(&self.root, self.scope.recursive())?;
        let mut added = vec![];
        let mut updated = vec![];
        let mut removed = vec![];
        let targets = if refresh {
            let previous: Vec<_> = self
                .targets
                .lock()
                .map_err(|_| STALE)?
                .iter()
                .map(|t| (Arc::clone(t), t.removed.load(Ordering::Relaxed)))
                .collect();
            let (mut symbols, page) = self.scope.scan(&self.root, &previous)?;
            let overview = if matches!(self.scope, Scope::Function(..)) {
                None
            } else {
                super::adaptive::Overview::build(
                    &self.root,
                    &mut symbols,
                    self.scope.recursive(),
                    page,
                )
            };
            let fresh: BTreeMap<_, _> = symbols
                .iter()
                .enumerate()
                .map(|(i, s)| ((s.path.as_path(), s.name.as_str()), i))
                .collect();
            if fresh.len() != symbols.len() {
                return Err(CHECK.into());
            }
            let mut positions = vec![None; symbols.len()];
            for (index, (old, retired)) in previous.iter().enumerate() {
                if let Some(&id) = fresh.get(&(old.source.as_path(), old.name.as_str())) {
                    if positions[id].replace(index).is_some() {
                        return Err(CHECK.into());
                    }
                } else if !retired {
                    removed.push(index);
                }
            }
            let mut next: Vec<_> = previous.iter().map(|(t, _)| Arc::clone(t)).collect();
            for (symbol, position) in symbols.into_iter().zip(positions) {
                let mut target = Target::from(symbol);
                let Some(index) = position else {
                    added.push(next.len());
                    next.push(Arc::new(target));
                    continue;
                };
                let (old, retired) = &previous[index];
                if *retired {
                    added.push(index);
                } else if old.line != target.line
                    || old.fields != target.fields
                    || old.filters != target.filters
                    || old.table_columns != target.table_columns
                    || old.has_private_input != target.has_private_input
                    || old.standalone_only != target.standalone_only
                    || old.success_inputs != target.success_inputs
                    || old.surfaces != target.surfaces
                {
                    // Preserve a prior public companion baseline for a
                    // subsequent explicit rename repair, even if the
                    // parameters changed. Retired targets start fresh.
                    target.baseline = Arc::clone(&old.baseline);
                    updated.push(index);
                } else {
                    continue;
                }
                next[index] = Arc::new(target);
            }
            let mut slots = self.targets.lock().map_err(|_| STALE)?;
            // Avoid publishing a stale replacement if another tab updated
            // authoring or history while discovery was in progress.
            if slots.len() != previous.len()
                || slots.iter().zip(&previous).any(|(now, (old, retired))| {
                    !Arc::ptr_eq(now, old) || now.removed.load(Ordering::Relaxed) != *retired
                })
            {
                return Err(STALE.into());
            }
            for &index in &removed {
                let old = &previous[index].0;
                old.removed.store(true, Ordering::Relaxed);
                // Preserve the identifier without pinning a presentation
                // baseline or listing previously visible fields indefinitely.
                next[index] = Arc::new(Target {
                    source: old.source.clone(),
                    name: old.name.clone(),
                    removed: true.into(),
                    retired_by_scan: true,
                    line: old.line,
                    fields: vec![],
                    filters: vec![],
                    table_columns: vec![],
                    standalone_only: false,
                    has_private_input: false,
                    success_inputs: vec![],
                    surfaces: vec![],
                    baseline: Arc::default(),
                });
            }
            *self.overview.lock().map_err(|_| STALE)? = overview;
            *slots = next;
            slots
        } else {
            self.targets.lock().map_err(|_| STALE)?
        };
        let items: Vec<_> = targets
            .iter()
            .map(|target| {
                let file = target.source.strip_prefix(&self.root).map_err(|_| MOVED)?;
                let mut item = json!({
                    "name":target.name, "file":file.to_string_lossy(), "line":target.line,
                    "surfaces":target.surfaces, "fields":target.fields, "filters":target.filters,
                    "has_private_input":target.has_private_input,
                    "standalone_only":target.standalone_only, "success_inputs":target.success_inputs,
                    "removed":target.removed.load(Ordering::Relaxed)
                });
                if !target.table_columns.is_empty() {
                    item["table_columns"] = json!(target.table_columns);
                }
                Ok(item)
            })
            .collect::<Result<_, &str>>()?;
        let mut response = json!({"version":1,"targets":items,"recovery":recovery});
        if recovery.is_empty() {
            if self.scope.recursive() {
                response["project_browser"] = json!(true);
            }
            if let Some(mut model) = self
                .overview
                .lock()
                .map_err(|_| STALE)?
                .as_ref()
                .and_then(|plan| plan.describe(&self.root, &targets))
            {
                let state = self.arrangement.lock().map_err(|_| STALE)?;
                model["history"] = json!(state.history());
                if !self.scope.recursive() {
                    model["editable"] = json!(false);
                }
                response["adaptive"] = model;
            } else if let Some(history) = self.arrangement.lock().map_err(|_| STALE)?.history() {
                response["adaptive_history"] = json!(history);
            }
        }
        if refresh {
            added.sort_unstable();
            updated.sort_unstable();
            response["added"] = json!(added);
            response["updated"] = json!(updated);
            response["removed"] = json!(removed);
        }
        Ok(response)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{editor::Action, run::Runner};
    use std::{fs, sync::Mutex};

    const FIRST: &str = "def quote(weight:float): raise RuntimeError('private-canary')\n";
    const EXTRA: &str = "def other(label:str): return label\n";

    fn directory() -> (tempfile::TempDir, PathBuf) {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("main.py");
        fs::write(&file, FIRST).unwrap();
        (dir, file)
    }

    fn api(project: &Project, request: Value) -> Result<Value, String> {
        project.handle(
            serde_json::from_value::<Action>(request).unwrap(),
            &Mutex::new(Runner::new(&project.root.join("unused"))),
        )
    }

    fn scan(project: &Project) -> Value {
        api(project, json!({"op":"rescan"})).unwrap()
    }

    #[test]
    fn earlier_file_reordering_rename_and_restoration_never_reassign_an_old_id() {
        let (_dir, file) = directory();
        let project = Project::discover(file.parent().unwrap()).unwrap();
        let start = api(&project, json!({"op":"project"})).unwrap();
        let earlier = file.with_file_name("aaa.py");
        fs::write(&earlier, EXTRA).unwrap();
        assert_eq!(api(&project, json!({"op":"project"})).unwrap(), start);
        let added = scan(&project);
        assert_eq!(added["added"], json!([1]));
        assert_eq!(added["targets"][0], start["targets"][0]);
        assert_eq!(added["targets"][1]["name"], "other");
        assert!(!added.to_string().contains("private-canary"));
        fs::write(&file, FIRST.replace("quote", "price")).unwrap();
        let changed = scan(&project);
        assert_eq!(changed["added"], json!([2]));
        assert_eq!(changed["removed"], json!([0]));
        assert_eq!(changed["targets"][2]["name"], "price");
        assert!(project.open_target(0).is_err());
        fs::write(&file, FIRST).unwrap();
        fs::remove_file(&earlier).unwrap();
        let restored = scan(&project);
        assert_eq!(restored["added"], json!([0]));
        assert_eq!(restored["removed"], json!([1, 2]));
        assert_eq!(restored["targets"].as_array().unwrap().len(), 3);
        assert_eq!(project.open_target(0).unwrap()["name"], "quote");
        assert!(project.open_target(1).is_err());
        assert!(project.open_target(2).is_err());
    }

    #[test]
    fn new_registration_and_changed_fields_update_one_slot_but_private_names_retire() {
        let (_dir, file) = directory();
        let project = Project::file(&file).unwrap();
        let form = project.open_target(0).unwrap();
        fs::write(
            &file,
            "import hug\n@hug.page('/quote')\ndef quote(): return hug.text('Request')\n",
        )
        .unwrap();
        let page = scan(&project);
        assert_eq!(page["updated"], json!([0]));
        assert_eq!(page["targets"][0]["surfaces"], json!(["page"]));
        assert_eq!(page["targets"][0]["fields"], json!([]));
        let opened = project.open_target(0).unwrap();
        assert_ne!(opened["revision"], form["revision"]);
        assert_eq!(opened["page"]["route"], "/quote");
        fs::write(&file, format!("__all__ = ['other']\n{FIRST}{EXTRA}")).unwrap();
        let private = scan(&project);
        assert_eq!(private["removed"], json!([0]));
        assert_eq!(private["targets"][0]["surfaces"], json!([]));
        assert_eq!(private["targets"][0]["fields"], json!([]));
        assert_eq!(private["added"], json!([1]));
        assert!(project.open_target(0).is_err());
        assert_eq!(project.target(1).unwrap().name, "other");
    }

    #[test]
    fn declared_row_names_refresh_without_revealing_values_or_private_fields() {
        let (_dir, file) = directory();
        let source = r#"from dataclasses import dataclass
@dataclass
class Entry:
    _contact: str
    résumé: str
    title: str
    count: int

def entries() -> list[Entry]: raise RuntimeError("private-canary")
def one() -> Entry: pass
def untyped(): return [{"guessed": 42}]
@wrapper
def decorated() -> list[Entry]: pass
"#;
        fs::write(&file, source).unwrap();
        let project = Project::file(&file).unwrap();
        let original = project.catalog(false).unwrap();
        let items = original["targets"].as_array().unwrap();
        assert_eq!(items.len(), 4);
        assert_eq!(items[0]["table_columns"], json!(["title", "count"]));
        for item in &items[1..] {
            assert!(item.get("table_columns").is_none());
        }
        for hidden in ["_contact", "private-canary", "guessed"] {
            assert!(!original.to_string().contains(hidden));
        }
        fs::write(&file, source.replace("title:", "name:")).unwrap();
        let fresh = scan(&project);
        assert_eq!(fresh["updated"], json!([0]));
        assert_eq!(
            fresh["targets"][0]["table_columns"],
            json!(["name", "count"])
        );
        fs::write(
            &file,
            source
                .replace("count:", "_count:")
                .replace("title:", "_title:"),
        )
        .unwrap();
        let hidden = scan(&project);
        assert_eq!(hidden["updated"], json!([0]));
        assert!(hidden["targets"][0].get("table_columns").is_none());
        fs::write(&file, source).unwrap();
        scan(&project);
        fs::write(&file, EXTRA).unwrap();
        let removed = scan(&project);
        assert!(removed["targets"][0].get("table_columns").is_none());
    }

    #[test]
    fn file_and_single_launch_retain_their_exact_scope_across_disappearance() {
        let (_dir, file) = directory();
        let all = Project::file(&file).unwrap();
        let single = Project::one(&file, "quote").unwrap();
        fs::write(file.with_file_name("other.py"), "def outside(): pass\n").unwrap();
        fs::remove_file(&file).unwrap();
        for project in [&all, &single] {
            let before = scan(project);
            assert_eq!(before["removed"], json!([0]));
            assert_eq!(before["targets"].as_array().unwrap().len(), 1);
        }
        fs::write(&file, format!("{EXTRA}{FIRST}")).unwrap();
        let current = scan(&single);
        assert_eq!(current["targets"].as_array().unwrap().len(), 1);
        assert_eq!(current["targets"][0]["name"], "quote");
        assert_eq!(current["targets"][0]["line"], 2);
        let current = scan(&all);
        assert_eq!(current["added"], json!([0, 1]));
        assert_eq!(current["targets"][1]["name"], "other");
        assert!(!current.to_string().contains("outside"));
        assert!(serde_json::from_value::<Action>(json!({"op":"rescan","root":".."})).is_err());
    }

    #[test]
    fn failed_partial_directory_or_selected_file_scan_keeps_the_previous_list() {
        let (_dir, file) = directory();
        let project = Project::discover(file.parent().unwrap()).unwrap();
        let single = Project::file(&file).unwrap();
        let original = project.catalog(false).unwrap();
        let broken = file.with_file_name("other.py");
        for invalid in [
            "def bad( # private-canary",
            "def duplicate(): pass\ndef duplicate(): pass\n",
        ] {
            fs::write(&broken, invalid).unwrap();
            let err = project.catalog(true).unwrap_err();
            assert!(!err.contains("private-canary"));
            assert_eq!(project.catalog(false).unwrap(), original);
            assert_eq!(scan(&single)["targets"], original["targets"]);
        }
        fs::rename(&file, file.with_file_name("previous.py")).unwrap();
        fs::create_dir(&file).unwrap();
        assert!(single.catalog(true).is_err());
        let cached = single.catalog(false).unwrap();
        assert_eq!(cached["targets"], original["targets"]);
        assert!(cached["adaptive"]["visual_warning"].is_string());
        assert!(cached["adaptive"]["run_scope"].is_null());
        let moved = tempfile::tempdir().unwrap();
        let other = moved.path().join("moved");
        fs::rename(&project.root, &other).unwrap();
        assert!(project.catalog(true).is_err());
        assert_eq!(project.target(0).unwrap().name, "quote");
    }

    #[test]
    fn another_tab_cannot_apply_review_after_metadata_edits_or_retirement() {
        let (_dir, file) = directory();
        let project = Project::file(&file).unwrap();
        let snapshot = project.open_target(0).unwrap();
        let draft = json!({"op":"review","target":0,"revision":snapshot["revision"],"overrides":{"button":"Get quote"}});
        let review = api(&project, draft.clone()).unwrap();
        let mut save = draft;
        save["op"] = json!("save");
        save["digest"] = review["digest"].clone();
        fs::write(&file, FIRST.replace("weight", "cost")).unwrap();
        let changed = scan(&project);
        assert_eq!(changed["updated"], json!([0]));
        assert_eq!(changed["targets"][0]["fields"], json!(["cost"]));
        assert!(api(&project, save.clone()).is_err());
        fs::write(&file, EXTRA).unwrap();
        let runner = Mutex::new(Runner::new(&project.root.join("unused")));
        let active = runner.lock().unwrap();
        assert!(project.handle(Action::Rescan {}, &runner).is_err());
        assert_eq!(project.target(0).unwrap().name, "quote");
        drop(active);
        scan(&project);
        assert!(api(&project, save).is_err());
        assert!(!file.with_extension("hug.toml").exists());
        assert_eq!(fs::read_to_string(file).unwrap(), EXTRA);
    }

    #[test]
    fn signature_checks_do_not_reserve_or_replace_files() {
        let (_dir, file) = directory();
        let project = Project::one(&file, "quote").unwrap();
        let before = fs::read(&file).unwrap();
        let mut request = json!({"op":"sketch_signature","signature":{
            "path":file.file_name().unwrap().to_str().unwrap(),"name":"order","fields":[]}});
        assert_eq!(
            api(&project, request.clone()).unwrap(),
            json!({"valid":true})
        );
        request["signature"]["name"] = json!("not valid");
        assert!(api(&project, request).is_err());
        assert_eq!(fs::read(&file).unwrap(), before);
    }

    #[test]
    fn session_authored_names_survive_single_function_rescan_without_discovering_their_siblings() {
        let (_dir, file) = directory();
        let project = Project::one(&file, "quote").unwrap();
        let request = json!({"op":"stub","mode":"review","signature":{"path":"actions.py","name":"order","fields":[]}});
        let review = api(&project, request.clone()).unwrap();
        let mut save = request;
        save["mode"] = json!("save");
        save["digest"] = review["digest"].clone();
        save["acknowledged"] = json!(true);
        let result = api(&project, save).unwrap();
        assert_eq!(result["target"], 1);
        assert_eq!(scan(&project)["added"], json!([]));
        let path = file.with_file_name("actions.py");
        let source = fs::read_to_string(&path).unwrap();
        fs::remove_file(&path).unwrap();
        assert_eq!(scan(&project)["removed"], json!([1]));
        assert!(project.open_target(1).is_err());
        fs::write(&path, format!("{EXTRA}{source}")).unwrap();
        let revised = scan(&project);
        assert_eq!(revised["added"], json!([1]));
        assert_eq!(revised["targets"].as_array().unwrap().len(), 2);
        assert!(!revised.to_string().contains("other"));
        assert_eq!(project.target(1).unwrap().name, "order");
        assert!(project
            .reverse_stub(result["reverse"].as_str().unwrap(), None, false)
            .is_err());
    }

    #[test]
    fn refresh_keeps_validated_form_evidence_until_retirement() {
        let (_dir, file) = directory();
        let settings = file.with_extension("hug.toml");
        let saved = r#"[quote.fields.weight]
label = "Weight (kg)"
"#;
        fs::write(&settings, saved).unwrap();
        let project = Project::file(&file).unwrap();
        project.open_target(0).unwrap();
        let renamed = FIRST.replace("weight", "mass");
        fs::write(&file, &renamed).unwrap();
        assert_eq!(scan(&project)["updated"], json!([0]));
        let notice = project.open_target(0).unwrap();
        assert_eq!(notice["repair"]["stale"]["weight"], json!(["label"]));
        let evidence = Arc::downgrade(&project.target(0).unwrap().baseline);
        fs::remove_file(&file).unwrap();
        assert_eq!(scan(&project)["removed"], json!([0]));
        assert!(evidence.upgrade().is_none());
        fs::write(&file, &renamed).unwrap();
        assert_eq!(scan(&project)["added"], json!([0]));
        assert!(project.open_target(0).is_err());
        assert_eq!(fs::read_to_string(settings).unwrap(), saved);
    }

    #[test]
    fn retired_target_cannot_start_a_run_even_if_source_bytes_match() {
        let (_dir, file) = directory();
        let nested = file.with_file_name("nested");
        fs::create_dir(&nested).unwrap();
        fs::rename(&file, nested.join("main.py")).unwrap();
        let project = Project::discover(file.parent().unwrap()).unwrap();
        let revision = project.open_target(0).unwrap()["revision"].clone();
        fs::write(nested.join("pyvenv.cfg"), "home = unused").unwrap();
        assert_eq!(scan(&project)["removed"], json!([0]));
        for payload in [
            json!({"op":"runreview","target":0,"revision":revision}),
            json!({"op":"run","target":0,"revision":revision,"approval":"unused","trust":true}),
        ] {
            assert_eq!(api(&project, payload).unwrap_err(), crate::editor::MISSING);
        }
    }

    #[test]
    fn authored_page_reappears_but_undo_does_not_admit_new_python() {
        let (_dir, file) = directory();
        let project = Project::one(&file, "quote").unwrap();
        let mut request = json!({"op":"create","mode":"review","intent":{
            "kind":"create_page","path":"welcome.py","name":"welcome","route":"/",
            "root":{"kind":"heading","text":"Welcome","level":1}
        }});
        let review = api(&project, request.clone()).unwrap();
        request["mode"] = json!("save");
        request["acknowledged"] = json!(true);
        request["digest"] = review["digest"].clone();
        assert_eq!(api(&project, request).unwrap()["target"], 1);
        let path = file.with_file_name("welcome.py");
        let saved = fs::read(&path).unwrap();
        let backup = path.with_extension("pending");
        fs::rename(&path, &backup).unwrap();
        assert_eq!(scan(&project)["removed"], json!([1]));
        fs::rename(&backup, &path).unwrap();
        assert!(project.history(1, None).is_err());
        assert_eq!(scan(&project)["added"], json!([1]));
        assert_eq!(project.open_target(1).unwrap()["page"]["route"], "/");
        let review = project.history(1, None).unwrap();
        let approval = review["digest"].as_str().unwrap().to_owned();
        fs::write(&path, "# external edit").unwrap();
        assert!(project.history(1, Some(approval.clone())).is_err());
        fs::write(&path, &saved).unwrap();
        assert!(project.history(1, Some(approval)).is_err());
        assert_eq!(fs::read(&path).unwrap(), saved);
        let fresh = project.history(1, None).unwrap()["digest"]
            .as_str()
            .unwrap()
            .to_owned();
        project.history(1, Some(fresh)).unwrap();
        fs::write(&path, &saved).unwrap();
        assert_eq!(scan(&project)["added"], json!([]));
        assert!(project.target(1).is_err());
        assert!(project.history(1, None).is_err());
        assert_eq!(fs::read(&path).unwrap(), saved);
    }

    #[cfg(unix)]
    #[test]
    fn selected_file_replaced_with_link_is_never_followed() {
        let (_dir, file) = directory();
        let project = Project::file(&file).unwrap();
        let private = file.with_file_name("unselected.py");
        fs::write(&private, EXTRA).unwrap();
        fs::remove_file(&file).unwrap();
        std::os::unix::fs::symlink(&private, &file).unwrap();
        assert!(project.catalog(true).is_err());
        assert_eq!(
            project.catalog(false).unwrap()["targets"]
                .as_array()
                .unwrap()
                .len(),
            1
        );
        assert_eq!(project.target(0).unwrap().name, "quote");
    }
}
