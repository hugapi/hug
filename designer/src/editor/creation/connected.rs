//! A single reviewed module, built entirely in memory. Only the explicitly
//! listed display pages become public, and only their routes can be linked.
use super::{Component, Draft, Intent, Workspace, INVALID};
use hug_author::{Proposal, Site};
use std::collections::BTreeSet;

fn display(node: &Component) -> bool {
    match node {
        Component::Heading { .. } | Component::Text { .. } => true,
        Component::Column { children } | Component::Row { children } => {
            children.iter().all(display)
        }
        _ => false,
    }
}

impl Draft {
    pub(super) fn site(&self) -> Result<Option<Site>, String> {
        let Self::Connected {
            intent,
            siblings,
            navigation,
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
            if path != entry || !display(root) {
                return Err("Start connected pages in one new module with only headings, text, rows and columns.".into());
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

pub(super) fn plan(
    intent: &Intent,
    siblings: &[Intent],
    site: &Site,
) -> Result<Proposal, Vec<String>> {
    let Intent::CreatePage { path, .. } = intent;
    let mut current = hug_author::plan(&Workspace::new(), intent)?;
    let mut review = current.review;
    for page in siblings {
        current = hug_author::attach_page(&current.files, page)?;
        for note in current.review {
            if !review.contains(&note) {
                review.push(note);
            }
        }
    }
    let mut proposal = hug_author::set_site(&current.files, path, Some(site))?;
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
