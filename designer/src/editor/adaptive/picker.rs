//! Project picker settings only narrow discovery. Keep the complete public
//! inventory available to restore excluded modules without importing them.
use super::{json, settings, slash, BTreeSet, Path, Value};
use settings::ModuleSelection;

pub(super) fn sources<'a>(paths: impl Iterator<Item = &'a Path>) -> BTreeSet<String> {
    let public = settings::Membership::default();
    paths
        .filter_map(slash)
        .filter(|file| public.allows(file))
        .collect()
}

pub(super) fn describe(
    text: &str,
    scope: &str,
    sources: &BTreeSet<String>,
) -> Result<Option<Value>, String> {
    let prefix = if scope == super::PROJECT {
        String::new()
    } else {
        format!("{}/", scope.trim_end_matches(':'))
    };
    let available: Vec<_> = sources
        .range(prefix.clone()..)
        .take_while(|file| file.starts_with(&prefix))
        .collect();
    // Private and non-importable folders can still have layout preferences.
    if available.is_empty() && settings::module_selection("", scope).is_err() {
        return Ok(None);
    }
    let local = settings::module_selection(text, scope)?;
    let others = settings::membership_without(text, scope)?;
    let inherited: Vec<_> = available
        .iter()
        .filter(|file| !others.allows(file))
        .collect();
    Ok(Some(json!({
        "included_modules": local.included_modules, "excluded_modules": local.excluded_modules,
        "available": available, "inherited_exclusions": inherited,
    })))
}

pub(super) fn plan(
    text: &str,
    scope: &str,
    sources: &BTreeSet<String>,
    selection: &ModuleSelection,
) -> Result<String, String> {
    let current = settings::module_selection(text, scope)?;
    let others = settings::membership_without(text, scope)?;
    // Retain stale entries in their original list until explicitly removed.
    // Moving one between modes would give a missing module a new meaning.
    for (new, old, include) in [
        (
            selection.included_modules.as_deref().unwrap_or_default(),
            current.included_modules.as_deref().unwrap_or_default(),
            true,
        ),
        (
            selection.excluded_modules.as_slice(),
            current.excluded_modules.as_slice(),
            false,
        ),
    ] {
        let saved: BTreeSet<_> = old.iter().collect();
        for path in new {
            if saved.contains(path) {
                continue;
            }
            if !sources.contains(path) {
                return Err(
                    "Choose a listed public module. Refresh the project if it changed.".into(),
                );
            }
            if include && !others.allows(path) {
                return Err("Another scope excludes this module. Review that scope first.".into());
            }
        }
    }
    settings::plan_selection(text, scope, selection)
}

#[cfg(test)]
mod tests {
    use crate::{editor::Project, run::Runner};
    use serde_json::{json, Value};
    use std::{fs, path::Path, sync::Mutex};

    fn api(session: &Project, request: Value) -> Result<Value, String> {
        session.handle(
            serde_json::from_value(request).unwrap(),
            &Mutex::new(Runner::new(Path::new("unused"))),
        )
    }

    const SOURCE:&str="from pathlib import Path\nPath(__file__).with_suffix('.touched').touch()\ndef cost(weight: int): return weight\n";
    const SETTINGS:&str="# keep\r\n[project]\r\nexcluded_modules = ['pkg/a.py'] # local\r\n[packages.pkg]\r\nincluded_modules = ['pkg/b.py','pkg/gone.py']\r\n";

    fn fixture() -> tempfile::TempDir {
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path();
        fs::create_dir(root.join("pkg")).unwrap();
        for path in ["other.py", "pkg/a.py", "pkg/b.py", "pkg/_private.py"] {
            fs::write(root.join(path), SOURCE).unwrap();
        }
        fs::write(root.join("pkg/__init__.py"), "").unwrap();
        fs::write(root.join("hug.layout.toml"), SETTINGS).unwrap();
        temp
    }

    fn edit(scope: &str, include: Value) -> Value {
        json!({"op":"adaptive_layout","scope":scope,"layout":if scope=="project" {"auto"} else {"inherit"},"order":[],
            "module_selection":{"included_modules":include,"excluded_modules":[]}})
    }

    #[test]
    fn restore_and_review_without_imports_then_undo_exactly() {
        let temp = fixture();
        let root = temp.path();
        let project = Project::discover(root).unwrap();
        let path = root.join("hug.layout.toml");
        let start = api(&project, json!({"op":"project"})).unwrap();
        let choices = &start["adaptive"]["module_selection"];
        assert_eq!(
            choices["available"],
            json!(["other.py", "pkg/__init__.py", "pkg/a.py", "pkg/b.py"])
        );
        assert_eq!(choices["excluded_modules"], json!(["pkg/a.py"]));
        assert_eq!(
            choices["inherited_exclusions"],
            json!(["pkg/__init__.py", "pkg/a.py"])
        );
        let package = json!({"op":"adaptive_scope","scope":"pkg"});
        let current = api(&project, package.clone()).unwrap();
        assert_eq!(
            current["adaptive"]["module_selection"],
            json!({
            "available":["pkg/__init__.py","pkg/a.py","pkg/b.py"],
            "inherited_exclusions":["pkg/a.py"],"included_modules":["pkg/b.py","pkg/gone.py"],"excluded_modules":[]})
        );
        let mut change = edit("pkg", json!(["pkg/__init__.py", "pkg/b.py"]));
        change["layout"] = json!("stack");
        let review = api(&project, change.clone()).unwrap();
        assert!(review["diff"]
            .as_str()
            .unwrap()
            .contains("included_modules"));
        assert_eq!(fs::read_to_string(&path).unwrap(), SETTINGS);
        change["digest"] = review["digest"].clone();
        api(&project, change).unwrap();
        let updated = fs::read_to_string(&path).unwrap();
        assert!(updated.starts_with(SETTINGS.split("[packages").next().unwrap()));
        assert!(updated.contains("layout = \"stack\"\r\n"));
        let fresh = Project::discover(root).unwrap();
        assert_eq!(
            api(&fresh, package).unwrap()["adaptive"]["module_selection"],
            review["adaptive"]["module_selection"]
        );
        let undo = api(&project, json!({"op":"adaptive_undo"})).unwrap();
        api(
            &project,
            json!({"op":"adaptive_undo","digest":undo["digest"]}),
        )
        .unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), SETTINGS);
        assert!(!root.join("pkg/b.touched").exists());
        assert_eq!(fs::read_to_string(root.join("pkg/b.py")).unwrap(), SOURCE);
    }

    #[test]
    fn disallow_invented_paths_widening_and_stale_approval() {
        let temp = fixture();
        let root = temp.path();
        let project = Project::discover(root).unwrap();
        for file in [
            "other.py",
            "pkg/a.py",
            "pkg/_private.py",
            "pkg/new.py",
            "../outside.py",
        ] {
            assert!(api(&project, edit("pkg", json!([file]))).is_err(), "{file}");
        }
        assert!(api(&project, edit("pkg/b.py", json!([]))).is_err());
        assert!(api(&project, edit("pkg", json!(["pkg/gone.py"]))).is_ok());
        let mut change = edit("pkg", json!([]));
        let review = api(&project, change.clone()).unwrap();
        change["digest"] = review["digest"].clone();
        fs::write(root.join("pkg/new.py"), "").unwrap();
        assert!(api(&project, change).is_err());
        assert!(api(&project, edit("pkg", json!([]))).is_err());
        assert_eq!(
            fs::read_to_string(root.join("hug.layout.toml")).unwrap(),
            SETTINGS
        );
    }

    #[test]
    fn empty_picker_does_not_override_explicit_launch_or_publish_pages() {
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path();
        let file = root.join("file.py");
        fs::write(&file, SOURCE).unwrap();
        let project = Project::discover(root).unwrap();
        let mut change = edit("project", json!([]));
        let review = api(&project, change.clone()).unwrap();
        assert_eq!(review["adaptive"]["editable"], false);
        assert!(review["adaptive"]["run_scope"].is_null());
        change["digest"] = review["digest"].clone();
        api(&project, change).unwrap();
        let direct = Project::file(&file).unwrap();
        let view = api(&direct, json!({"op":"project"})).unwrap();
        assert!(view["adaptive"].get("module_selection").is_none());
        assert_eq!(view["adaptive"]["run_scope"], "file.py");
        fs::write(
            &file,
            "import hug\n@hug.page('/')\ndef home(): return hug.text('Welcome')\n",
        )
        .unwrap();
        let authored = Project::discover(root).unwrap();
        assert!(api(&authored, edit("project", Value::Null)).is_err());
    }
}
