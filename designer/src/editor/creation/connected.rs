//! A single reviewed module, built entirely in memory. Only the explicitly
//! listed pages become public, and only their routes can be linked.
use super::{Component, Draft, Intent, Workspace, INVALID};
use hug_author::{Proposal, Site};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

fn allowed(node: &Component, include_controls: bool) -> bool {
    match node {
        Component::Heading { .. } | Component::Text { .. } => true,
        Component::Column { children } | Component::Row { children } => children
            .iter()
            .all(|child| allowed(child, include_controls)),
        Component::Form { .. } | Component::Table { .. } => include_controls,
        _ => false,
    }
}

impl Draft {
    pub(super) fn site(&self) -> Result<Option<Site>, String> {
        let Self::Connected {
            intent,
            siblings,
            navigation,
            include_controls,
        } = self
        else {
            return Ok(None);
        };
        if !(1..16).contains(&siblings.len()) {
            return Err("Create between two and sixteen connected pages at a time.".into());
        }
        let Intent::CreatePage { path: entry, .. } = intent;
        let mut routes = BTreeSet::new();
        for Intent::CreatePage {
            path, route, root, ..
        } in std::iter::once(intent).chain(siblings)
        {
            if path != entry || !allowed(root, *include_controls) {
                return Err("Use one new module for connected pages. Explicitly include public controls to add forms or tables.".into());
            }
            if !routes.insert(route) {
                return Err("Choose a different route for each page.".into());
            }
        }
        let site = Site {
            navigation: navigation.clone(),
            ..Site::default()
        };
        site.validate()?;
        if navigation.len() != routes.len()
            || navigation.iter().any(|(_, route)| !routes.contains(route))
        {
            return Err(
                "Choose a navigation label and destination for every new page exactly once.".into(),
            );
        }
        Ok(Some(site))
    }
}

// Recheck current declarations on every preview, review and commit.
// Importing a sibling also executes registrations on unrelated functions.
pub(super) fn review_placements<'a>(
    files: &Workspace,
    pages: impl Iterator<Item = &'a Intent>,
    review: &mut Vec<String>,
    promoted: bool,
) -> Result<(), String> {
    let mut modules = BTreeMap::new();
    for (path, source) in files {
        let symbols = hug_source::symbols_from_text(Path::new(path), source)?;
        if !hug_author::routes::inspect(path, source)?.is_empty()
            || symbols.iter().any(|s| !s.authored_surfaces.is_empty())
        {
            return Err("Choose standalone logic modules without existing registrations.".into());
        }
        let mut available = BTreeMap::new();
        for symbol in symbols {
            if symbol.public
                && symbol.placeholder_line.is_none()
                && !symbol.has_private_input
                && !matches!(symbol.fields.as_slice(), [field] if field.name == "request")
            {
                available.insert(symbol.name.clone(), symbol);
            }
        }
        modules.insert(path, available);
    }
    for Intent::CreatePage { route, root, .. } in pages {
        let mut pending = vec![root];
        while let Some(component) = pending.pop() {
            let target = match component {
                Component::Row { children } | Component::Column { children } => {
                    pending.extend(children.iter().rev());
                    continue;
                }
                Component::Form { target, .. } | Component::Table { target, .. } => target,
                _ => continue,
            };
            let symbol = modules
                .get(&target.path)
                .and_then(|module| module.get(&target.name))
                .ok_or("Choose public implementations without private inputs or providers.")?;
            let location = format!("{}:{}", target.path, target.name);
            match component {
                Component::Form { binding, .. } => {
                    review.push(format!("On {route} anyone can submit {binding} to {location}. Check writes and public results."));
                }
                Component::Table {
                    columns,
                    refresh_on,
                    refresh_every,
                    ..
                } => {
                    // Only promotion checks the exact saved visual projection.
                    // It can include output-only fields such as an automatic timestamp.
                    let declared = if promoted {
                        symbol.display_rows().map(|rows| &rows.columns)
                    } else {
                        symbol.output_fields.as_ref().filter(|_| {
                            symbol.return_type.as_deref().is_some_and(|t| {
                                t.starts_with("list[") || t.starts_with("hug.Page[")
                            })
                        })
                    };
                    let Some(fields) = declared else {
                        return Err(
                            "Choose a table reader with declared public record columns.".into()
                        );
                    };
                    if !columns
                        .iter()
                        .all(|name| fields.iter().any(|f| &f.name == name && f.fields.is_none()))
                    {
                        return Err(
                            "Choose only declared public scalar columns for the table.".into()
                        );
                    }
                    if promoted
                        && symbol.display_rows().is_some_and(|rows| {
                            rows.after.is_empty() && !rows.passive_after.is_empty()
                        })
                    {
                        review.push(format!("The module can show a passive snapshot without calling {location}. The new public page calls that function on opening and after a successful submission. Check its effects. The table starts at the beginning of the returned list instead of showing the last entries first."));
                    }
                    let mut note = format!("Opening {route} automatically calls {location} for this public table. Anyone can see {}.", columns.join(", "));
                    if let Some(binding) = refresh_on {
                        note.push_str(&format!(" Read again after {binding} succeeds."));
                    }
                    if let Some(seconds) = refresh_every {
                        note.push_str(&format!(" Poll every {seconds} seconds while visible."));
                    }
                    review.push(note);
                }
                _ => unreachable!(),
            }
        }
    }
    Ok(())
}

pub(super) fn plan(
    inputs: &Workspace,
    intent: &Intent,
    siblings: &[Intent],
    site: &Site,
) -> Result<Proposal, Vec<String>> {
    let Intent::CreatePage { path, .. } = intent;
    let mut files = inputs.clone();
    let mut current = hug_author::plan(&files, intent)?;
    let mut review = current.review;
    files.extend(current.files);
    for page in siblings {
        current = hug_author::attach_page(&files, page)?;
        files.extend(current.files);
        for note in current.review {
            if !review.contains(&note) {
                review.push(note);
            }
        }
    }
    let mut proposal = hug_author::set_site(&files, path, Some(site))?;
    review_placements(
        inputs,
        std::iter::once(intent).chain(siblings),
        &mut review,
        false,
    )
    .map_err(|e| vec![e])?;
    review.push("All listed pages and navigation links will be public. No sign-in is required on any route.".into());
    review.append(&mut proposal.review);
    proposal.review = review;
    if proposal.pages.len() != siblings.len() + 1
        || std::iter::once(intent)
            .chain(siblings)
            .zip(&proposal.pages)
            .any(|(Intent::CreatePage { name, route, .. }, page)| {
                &page.name != name || page.route.as_ref() != Some(route)
            })
    {
        return Err(vec![INVALID.into()]);
    }
    Ok(proposal)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        editor::{Action, Project},
        run::Runner,
    };
    use serde_json::{json, Value};
    use std::{fs, sync::Mutex};

    fn request() -> Value {
        json!({
            "op":"create","mode":"review",
            "intent":{"kind":"create_page","path":"app.py","name":"home","route":"/",
                "root":{"kind":"column","children":[
                    {"kind":"heading","level":1,"text":"Tool exchange"},
                    {"kind":"text","text":"Bring a tool."}]}},
            "siblings":[{"kind":"create_page","path":"app.py","name":"hours","route":"/hours",
                "root":{"kind":"row","children":[{"kind":"text","text":"Open Saturdays."}]}}],
            "navigation":[["Welcome","/"],["Opening hours","/hours"]]
        })
    }

    fn api(project: &Project, payload: Value) -> Result<Value, String> {
        let action: Action = serde_json::from_value(payload).unwrap();
        project.handle(
            action,
            &Mutex::new(Runner::new(&project.root.join("unused"))),
        )
    }

    const WRITER: &str = r#"raise RuntimeError('unexpected import')
def save(title: str) -> str:
    return title
"#;

    const READER: &str = r#"from dataclasses import dataclass

@dataclass
class Entry:
    title: str

def recent() -> list[Entry]:
    raise RuntimeError('unexpected read')
"#;

    fn connected(root: &Path) -> Value {
        fs::write(root.join("actions.py"), WRITER).unwrap();
        fs::write(root.join("records.py"), READER).unwrap();
        let mut payload = request();
        payload["include_controls"] = json!(true);
        payload["intent"]["root"]["children"][1] = json!({
            "kind":"form","target":{"path":"actions.py","name":"save"},
            "binding":"writer","clear_on_success":["title"]
        });
        let reader = json!({"kind":"table","target":{"path":"records.py","name":"recent"},
            "columns":["title"],"page_size":10,"refresh_every":60,"refresh_on":null});
        payload["siblings"][0]["root"]["children"][0] = reader;
        payload
    }

    #[test]
    fn linked_forms_refuse_lookups_even_inside_records() {
        let folder = tempfile::tempdir().unwrap();
        let root = folder.path();
        let mut payload = connected(root);
        payload["intent"]["root"]["children"][1]["clear_on_success"] = json!([]);
        let project = Project::discover(root).unwrap();
        for owner in ["", ", owner='_owner'"] {
            for parameter in ["ProjectID", "Draft"] {
                let source = format!(
                    r#"from dataclasses import dataclass
from typing import Annotated
import hug

projects = dangerous()
ProjectID = Annotated[int, hug.Reference(projects, label='title'{owner})]

@dataclass
class Draft:
    project: ProjectID

def save(title: {parameter}) -> int:
    return 1
"#
                );
                fs::write(root.join("actions.py"), source).unwrap();
                let single = json!({"op":"create", "mode":"review","intent":payload["intent"]});
                for request in [single, payload.clone()] {
                    let err = api(&project, request).unwrap_err();
                    // Dotted record parameters can already fail the ordinary
                    // author planner before placement review.
                    assert!(
                        err.contains("record lookups")
                            || (parameter == "Draft" && err.contains("original bindings")),
                        "{parameter} {owner} {err}"
                    );
                    assert!(!err.contains("_owner"));
                }
            }
        }
    }

    #[test]
    fn linked_controls_reject_unverified_publication_at_preview() {
        let folder = tempfile::tempdir().unwrap();
        let root = folder.path();
        let mut request = connected(root);
        request["mode"] = json!("preview");
        let project = Project::discover(root).unwrap();
        for (pointer, value) in [
            ("/intent/root/children/1/target/name", json!("_save")),
            ("/siblings/0/root/children/0/columns/0", json!("missing")),
            ("/siblings/0/root/children/0/refresh_on", json!("writer")),
            ("/siblings/0/route", json!("/")),
            ("/actor", json!({"path":"actions.py","name":"save"})),
        ] {
            let mut broken = request.clone();
            if pointer == "/actor" {
                broken["actor"] = value;
            } else {
                *broken.pointer_mut(pointer).unwrap() = value;
            }
            assert!(api(&project, broken).is_err(), "{pointer}");
        }
        for source in [
            "def save(title: str): raise NotImplementedError",
            "def save(title): return title",
            "def save(request: str) -> str: return request",
            "def save(title: str, *, _actor: str = 'guest'): return title",
            "import hug\n@hug.post('/save')\ndef save(title: str): return title",
            "import hug\n@hug.page('/')\ndef home(): return hug.text('Other')\ndef save(title: str): return title",
            "def save(title: str): return title\nsave = None",
        ] {
            fs::write(root.join("actions.py"), source).unwrap();
            assert!(api(&project, request.clone()).is_err(), "{source}");
        }
        fs::write(root.join("actions.py"), WRITER).unwrap();
        fs::write(root.join("records.py"), "def recent(): return []").unwrap();
        assert!(api(&project, request).is_err());
        assert!(!root.join("app.py").exists());
    }

    #[test]
    fn reject_shadowed_controls_even_with_an_eligible_definition() {
        let folder = tempfile::tempdir().unwrap();
        let root = folder.path();
        let draft = connected(root);
        let project = Project::discover(root).unwrap();
        for declaration in [
            "def save(title: str): return title",
            "def save(title: str): raise NotImplementedError",
            "def save(title: str, *, _actor: str): return title",
            "from elsewhere import save",
            "save = None",
        ] {
            for source in [
                format!("{WRITER}{declaration}\n"),
                format!("{declaration}\n{WRITER}"),
            ] {
                fs::write(root.join("actions.py"), &source).unwrap();
                assert!(api(&project, draft.clone()).is_err(), "{source}");
            }
        }
        fs::write(root.join("actions.py"), WRITER).unwrap();
        fs::write(
            root.join("records.py"),
            format!("{READER}def recent(): raise NotImplementedError\n"),
        )
        .unwrap();
        assert!(api(&project, draft).is_err());
    }

    #[test]
    fn catalog_exposes_only_presence_of_private_inputs_and_rescans_it() {
        let folder = tempfile::tempdir().unwrap();
        let file = folder.path().join("actions.py");
        fs::write(&file, WRITER).unwrap();
        let project = Project::discover(folder.path()).unwrap();
        assert_eq!(
            api(&project, json!({"op":"project"})).unwrap()["targets"][0]["has_private_input"],
            false
        );
        fs::write(
            file,
            "def save(title: str, *, _guard: str='private-canary'): return title",
        )
        .unwrap();
        let catalog = api(&project, json!({"op":"actors"})).unwrap();
        assert_eq!(catalog["targets"][0]["has_private_input"], true);
        assert!(
            !catalog.to_string().contains("_guard")
                && !catalog.to_string().contains("private-canary")
        );
    }

    #[test]
    fn public_controls_require_consent_and_bind_all_dependencies_across_history() {
        let folder = tempfile::tempdir().unwrap();
        let root = folder.path();
        let app = root.join("app.py");
        let mut payload = connected(root);
        let project = Project::discover(root).unwrap();
        let mut declined = payload.clone();
        declined.as_object_mut().unwrap().remove("include_controls");
        assert!(api(&project, declined).is_err());

        payload["mode"] = json!("preview");
        let preview = api(&project, payload.clone()).unwrap();
        assert!(preview.get("digest").is_none());
        assert_eq!(preview["pages"][0]["root"]["children"][1]["kind"], "form");
        assert_eq!(preview["pages"][1]["root"]["children"][0]["kind"], "table");
        assert!(!preview.to_string().contains("unexpected"));
        payload["mode"] = json!("review");
        let review = api(&project, payload.clone()).unwrap();
        let notes = review["review"].to_string();
        assert!(notes.contains("On / anyone can submit writer to actions.py:save"));
        assert!(notes.contains("Opening /hours automatically calls records.py:recent"));
        assert!(notes.contains("Poll every 60 seconds"));
        assert!(!app.exists());
        payload["mode"] = json!("save");
        payload["digest"] = review["digest"].clone();
        assert!(api(&project, payload.clone()).is_err());
        payload["acknowledged"] = json!(true);
        for (path, before) in [("actions.py", WRITER), ("records.py", READER)] {
            let source = root.join(path);
            fs::write(&source, format!("{before}# changed\n")).unwrap();
            assert!(api(&project, payload.clone()).is_err());
            fs::write(&source, before).unwrap();
        }
        let sidecar = root.join("records.hug.toml");
        fs::write(&sidecar, "# changed").unwrap();
        assert!(api(&project, payload.clone()).is_err());
        fs::remove_file(&sidecar).unwrap();
        assert!(!app.exists());
        let saved = api(&project, payload).unwrap();
        let id = saved["target"].as_u64().unwrap() as usize;
        let text = fs::read_to_string(&app).unwrap();
        let reopened = Project::file(&app).unwrap();
        for (id, kind, index) in [(0, "form", 1), (1, "table", 0)] {
            let page = reopened.open_target(id).unwrap();
            assert_eq!(page["page"]["root"]["children"][index]["kind"], kind);
        }
        assert!(
            text.contains("from actions import save")
                && text.contains("from records import recent")
        );
        let undo = project.history(id, None).unwrap()["digest"]
            .as_str()
            .unwrap()
            .to_owned();
        fs::write(root.join("records.py"), format!("{READER}# changed\n")).unwrap();
        assert!(project.history(id, Some(undo)).is_err());
        assert_eq!(fs::read_to_string(&app).unwrap(), text);
        fs::write(root.join("records.py"), READER).unwrap();
        for removing in [true, false] {
            let digest = project.history(id, None).unwrap()["digest"]
                .as_str()
                .unwrap()
                .to_owned();
            project.history(id, Some(digest)).unwrap();
            assert_eq!(app.exists(), !removing);
        }
        assert_eq!(fs::read_to_string(app).unwrap(), text);
    }

    #[test]
    fn each_table_placement_names_its_own_trigger_and_route() {
        let folder = tempfile::tempdir().unwrap();
        let mut payload = connected(folder.path());
        let mut reader = payload["siblings"][0]["root"]["children"][0].clone();
        reader["refresh_on"] = json!("writer");
        payload["intent"]["root"]["children"]
            .as_array_mut()
            .unwrap()
            .push(reader);
        let project = Project::discover(folder.path()).unwrap();
        let review = api(&project, payload).unwrap();
        let notes = review["review"].to_string();
        assert_eq!(
            notes
                .matches("automatically calls records.py:recent")
                .count(),
            2
        );
        assert!(notes.contains("Read again after writer succeeds."));
    }

    #[test]
    fn review_one_new_file_open_both_routes_reverse_and_restore_exact_bytes() {
        let folder = tempfile::tempdir().unwrap();
        let project = Project::discover(folder.path()).unwrap();
        let file = folder.path().join("app.py");
        let mut draft = request();
        draft["mode"] = json!("preview");
        let preview = api(&project, draft.clone()).unwrap();
        assert!(preview.get("digest").is_none());
        assert!(preview["html"].as_str().unwrap().contains("Opening hours"));
        assert_eq!(preview["pages"][1]["route"], "/hours");
        assert_eq!(preview["site"]["navigation"], draft["navigation"]);
        draft["mode"] = json!("review");
        let review = api(&project, draft.clone()).unwrap();
        let notes = review["review"].to_string();
        for item in [
            "home for GET and POST /",
            "hours for GET and POST /hours",
            "No access provider",
            "public",
        ] {
            assert!(notes.contains(item), "{notes}");
        }
        let diff = review["diff"].as_str().unwrap();
        assert!(diff.starts_with("--- /dev/null\n+++ app.py\n"));
        let expected: String = diff
            .split_inclusive('\n')
            .skip(3)
            .map(|s| s.strip_prefix('+').unwrap())
            .collect();
        assert_eq!(expected.matches("@hug.page(").count(), 2);
        assert_eq!(expected.matches("hug.site(").count(), 1);
        draft["mode"] = json!("save");
        draft["digest"] = review["digest"].clone();
        assert!(api(&project, draft.clone()).is_err());
        draft["acknowledged"] = json!(true);
        for pointer in ["/navigation/1/0", "/siblings/0/root/children/0/text"] {
            let mut changed = draft.clone();
            *changed.pointer_mut(pointer).unwrap() = json!("Different");
            assert!(api(&project, changed).is_err());
        }
        assert!(!file.exists());
        let saved = api(&project, draft).unwrap();
        assert_eq!(saved["target"], 0);
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
        for session in [&project, &Project::discover(folder.path()).unwrap()] {
            assert_eq!(session.open_target(0).unwrap()["page"]["route"], "/");
            assert_eq!(session.open_target(1).unwrap()["page"]["route"], "/hours");
        }
        let history = project.history(0, None).unwrap();
        let undo = history["digest"].as_str().unwrap().to_owned();
        assert!(project.history(0, Some(undo)).unwrap()["removed"]
            .as_bool()
            .unwrap());
        assert!(!file.exists());
        assert!(project.open_target(0).is_err() && project.open_target(1).is_err());
        let redo = project.history(0, None).unwrap()["digest"]
            .as_str()
            .unwrap()
            .to_owned();
        project.history(0, Some(redo)).unwrap();
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
        assert_eq!(project.open_target(1).unwrap()["page"]["route"], "/hours");
    }

    #[test]
    fn reject_hidden_routes_foreign_files_behavior_and_unverified_authority() {
        let folder = tempfile::tempdir().unwrap();
        let project = Project::discover(folder.path()).unwrap();
        for (pointer, value) in [
            ("/siblings/0/path", json!("other.py")),
            ("/siblings/0/name", json!("home")),
            ("/siblings/0/route", json!("/")),
            (
                "/siblings/0/root/children/0",
                json!({"kind":"image","path":"/assets/logo.png","alt":"New"}),
            ),
            (
                "/intent/root",
                json!({"kind":"link","path":"/hours","label":"Hours"}),
            ),
            (
                "/siblings/0/root/children/0",
                json!({"kind":"form","target":{"path":"logic.py","name":"submit"},
                       "binding":"submit_form","clear_on_success":[]}),
            ),
            (
                "/intent/root",
                json!({"kind":"table","target":{"path":"logic.py","name":"recent"},
                       "columns":["title"],"page_size":5}),
            ),
            ("/navigation", json!([["Welcome", "/"]])),
            ("/navigation/1/0", json!("Welcome")),
            ("/navigation/1/1", json!("/other")),
            ("/siblings", json!([])),
            ("/navigation", json!([])),
        ] {
            let mut draft = request();
            *draft.pointer_mut(pointer).unwrap() = value;
            assert!(api(&project, draft).is_err(), "{pointer}");
        }
        for (key, value) in [
            ("actor", json!({"path":"access.py","name":"identify"})),
            ("filters", json!([{"path":[],"names":["type"]}])),
        ] {
            let mut draft = request();
            draft[key] = value;
            assert!(api(&project, draft).is_err());
        }
        let mut draft = request();
        draft["mode"] = json!("save");
        draft["digest"] = api(&project, request()).unwrap()["digest"].clone();
        draft["acknowledged"] = json!(true);
        let file = folder.path().join("app.py");
        fs::write(&file, "# Concurrent edit").unwrap();
        assert!(api(&project, draft).is_err());
        assert_eq!(fs::read_to_string(file).unwrap(), "# Concurrent edit");
    }

    #[test]
    fn receipt_round_trip_retains_all_choices_and_rechecks_serialized_input() {
        let mut data = request();
        for key in ["mode", "op"] {
            data.as_object_mut().unwrap().remove(key);
        }
        let receipt: Draft = serde_json::from_value(data.clone()).unwrap();
        assert_eq!(serde_json::to_value(&receipt).unwrap(), data);
        assert_eq!(receipt.site().unwrap().unwrap().navigation.len(), 2);
        data["actor"] = json!({"path":"access.py","name":"identify"});
        assert!(serde_json::from_value::<Draft>(data).is_err());
    }

    #[cfg(unix)]
    #[test]
    fn restart_history_rechecks_every_route_before_restore() {
        use std::os::unix::fs::PermissionsExt;
        const CHILD: &str = "HUG_STUDIO_TEST_CONNECTED_HISTORY";
        // Isolate the opt-in history location from concurrent editor tests.
        if std::env::var_os(CHILD).is_none() {
            let directory = tempfile::tempdir().unwrap();
            let state = directory.path().canonicalize().unwrap();
            fs::set_permissions(&state, fs::Permissions::from_mode(0o700)).unwrap();
            let status = std::process::Command::new(std::env::current_exe().unwrap())
                .env(CHILD, "1")
                .env("HUG_DESIGNER_HISTORY_DIR", state)
                .arg("restart_history_rechecks_every_route_before_restore")
                .status()
                .unwrap();
            assert!(status.success());
            return;
        }
        let folder = tempfile::tempdir().unwrap();
        let fresh = || Project::discover(folder.path()).unwrap();
        let mut payload = request();
        let mut third = payload["siblings"][0].clone();
        third["name"] = json!("about");
        third["route"] = json!("/about");
        payload["siblings"].as_array_mut().unwrap().push(third);
        payload["navigation"]
            .as_array_mut()
            .unwrap()
            .push(json!(["About", "/about"]));
        let project = fresh();
        let review = api(&project, payload.clone()).unwrap();
        payload["mode"] = json!("save");
        payload["digest"] = review["digest"].clone();
        payload["acknowledged"] = json!(true);
        payload["remember"] = json!(true);
        let result = api(&project, payload).unwrap();
        assert!(result.get("history_warning").is_none());
        let path = folder.path().join("app.py");
        let source = fs::read(&path).unwrap();
        assert!(Project::one(&path, "home").unwrap().history_info().is_err());
        for removing in [true, false] {
            let project = fresh();
            let info = project.history_info().unwrap();
            assert_eq!(info["removing"], removing);
            let target = info["target"].as_u64().unwrap() as usize;
            let digest = project.history(target, None).unwrap()["digest"]
                .as_str()
                .unwrap()
                .to_owned();
            project.history(target, Some(digest)).unwrap();
            for index in 0..3 {
                assert_eq!(project.open_target(index).is_err(), removing);
            }
            assert_ne!(path.exists(), removing);
        }
        assert_eq!(fs::read(path).unwrap(), source);
    }
}
