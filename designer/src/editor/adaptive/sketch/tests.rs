use super::*;
use crate::{editor::Action, run::Runner};
use std::{fs, path::PathBuf, sync::Mutex};

fn session() -> (tempfile::TempDir, PathBuf, Project) {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path().canonicalize().unwrap();
    let project = Project::discover(&root).unwrap();
    (temp, root, project)
}

fn api(project: &Project, action: Value) -> Result<Value, String> {
    let action: Action =
        serde_json::from_value(action).map_err(|e| format!("Invalid action: {e}"))?;
    project.handle(action, &Mutex::new(Runner::new(Path::new("unused"))))
}

fn proposal() -> Value {
    json!({"op":"sketch","mode":"review","path":"activities.py","record":"Activity",
       "writer":"create_activity","reader":"activities","parameter":"activity",
       "fields":[{"name":"title","kind":"str"},{"name":"minutes","kind":"int"},
                 {"name":"cost","kind":"float"},{"name":"finished","kind":"bool"}],
       "timestamp":"recorded","order":[1,0],"layout":"stack",
       "organization":{"hidden":[],"groups":{"activities.py:create_activity":"New entries"}},
       "visual":{"blocks":[{"kind":"heading","id":"welcome","text":"Log activity"},
          {"kind":"tool","id":"new","target":"activities.py:create_activity"}],
          "results":{"activities.py:activities":{"wide":{"kind":"table","fields":["title","recorded"]},
              "narrow":{"kind":"cards","title":"title"}}}}})
}

fn approval(project: &Project) -> Value {
    let mut action = proposal();
    let reviewed = api(project, action.clone()).unwrap();
    action["mode"] = json!("save");
    action["acknowledged"] = json!(true);
    action["digest"] = reviewed["digest"].clone();
    action
}

fn reverse(project: &Project) -> Value {
    let review = api(project, json!({"op":"adaptive_undo"})).unwrap();
    api(
        project,
        json!({"op":"adaptive_undo","digest":review["digest"]}),
    )
    .unwrap()
}

#[test]
fn inert_preview_review_grouped_save_jump_and_reversal() {
    let (_tmp, root, project) = session();
    let file = root.join("activities.py");
    let layout = root.join(transaction::LAYOUT);
    let initial = "# Other modules stay intact\r\n[modules.\"other.py\"]\r\nlayout = \"grid\"\r\n";
    fs::write(&layout, initial).unwrap();
    let mut preview = proposal();
    preview["mode"] = json!("preview");
    let response = api(&project, preview).unwrap();
    assert!(response.get("digest").is_none());
    let visual = &response["visual"];
    assert_eq!(visual["sketch"], true);
    assert_eq!(visual["order"], json!([1, 0]));
    assert_eq!(
        visual["results"]["activities.py:activities"]["columns"],
        json!(["title", "minutes", "cost", "finished", "recorded"])
    );
    assert_eq!(
        visual["tools"]["activities.py:create_activity"]["fields"]
            .as_array()
            .unwrap()
            .len(),
        4
    );
    assert!(!file.exists());
    assert_eq!(fs::read_to_string(&layout).unwrap(), initial);
    let review = api(&project, proposal()).unwrap();
    let diff = review["diff"].as_str().unwrap();
    assert!(
        diff.contains("activities.py")
            && diff.contains("hug.layout.toml")
            && diff.contains("raise NotImplementedError")
    );
    assert!(!file.exists());
    let mut save = approval(&project);
    save["acknowledged"] = json!(false);
    assert!(api(&project, save.clone()).is_err());
    assert!(!file.exists());
    save["acknowledged"] = json!(true);
    let created = api(&project, save.clone()).unwrap();
    assert!(api(&project, save).is_err());
    let saved = fs::read_to_string(&file).unwrap();
    assert_eq!(response["source"], saved);
    let target = created["target"].as_u64().unwrap() as usize;
    let revision = Snapshot::read(&file).unwrap().revision().to_owned();
    let line = project.unfinished_line(target, &revision).unwrap();
    assert_eq!(created["body_line"], line);
    assert_eq!(
        saved.lines().nth(line - 1),
        Some("    raise NotImplementedError")
    );
    let after = fs::read_to_string(&layout).unwrap();
    assert!(after.starts_with(initial));
    assert_eq!(reverse(&project)["history"], "redo");
    assert_eq!(
        api(&project, json!({"op":"rescan"})).unwrap()["adaptive_history"],
        "redo"
    );
    assert!(!file.exists());
    assert_eq!(fs::read_to_string(&layout).unwrap(), initial);
    assert_eq!(reverse(&project)["history"], "undo");
    assert_eq!(fs::read_to_string(&file).unwrap(), saved);
    assert_eq!(fs::read_to_string(&layout).unwrap(), after);
    fs::write(
        &file,
        saved.replace("raise NotImplementedError", "_items.append(activity)"),
    )
    .unwrap();
    assert!(project.unfinished_line(target, &revision).is_none());
    assert!(api(&project, json!({"op":"adaptive_undo"})).is_err());
    assert!(fs::read_to_string(&file)
        .unwrap()
        .contains("_items.append(activity)"));
}

#[test]
fn no_timestamp_or_layout_leaves_only_explicit_python() {
    let (_tmp, root, project) = session();
    let mut request = proposal();
    for key in ["timestamp", "layout", "visual", "order", "organization"] {
        request.as_object_mut().unwrap().remove(key);
    }
    let review = api(&project, request.clone()).unwrap();
    assert!(!review["source"].as_str().unwrap().contains("datetime"));
    request["mode"] = json!("save");
    request["digest"] = review["digest"].clone();
    request["acknowledged"] = json!(true);
    api(&project, request).unwrap();
    assert!(!root.join(transaction::LAYOUT).exists());
    assert!(root.join("activities.py").exists());
    reverse(&project);
    assert_eq!(fs::read_dir(root).unwrap().count(), 0);
}

#[test]
fn malformed_or_sensitive_fields_and_unsafe_or_existing_modules_denied() {
    let (_tmp, root, project) = session();
    for (pointer, bad) in [
        ("/fields/0/name", "title\n    injected: str"),
        ("/fields/1/name", "title"),
        ("/fields/0/name", "api_key"),
        ("/fields/0/name", "class"),
        ("/fields/0/kind", "str = side_effect()"),
        ("/record", "dataclass"),
        ("/writer", "activities"),
        ("/reader", "_reader"),
        ("/parameter", "NotImplementedError"),
        ("/timestamp", "minutes"),
        ("/path", "../activities.py"),
        ("/path", "class.py"),
        ("/path", "dataclasses.py"),
        ("/path", "datetime.py"),
        ("/path", "hug.py"),
        ("/path", "nul.py"),
        (
            "/visual/results/activities.py:activities/wide/fields/0",
            "_private",
        ),
    ] {
        let mut bad_request = proposal();
        *bad_request.pointer_mut(pointer).unwrap() = json!(bad);
        assert!(api(&project, bad_request).is_err(), "{pointer} {bad}");
    }
    for path in ["dataclasses.py", "datetime.py"] {
        let mut shadow = proposal();
        shadow["path"] = json!(path);
        for key in ["organization", "visual", "order"] {
            shadow.as_object_mut().unwrap().remove(key);
        }
        assert!(api(&project, shadow).unwrap_err().contains("shadow"));
    }
    assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
    for collision in [
        "activities.py",
        "ACTIVITIES.py",
        "activities.hug.toml",
        "activities.activities.hug.json",
        "activities.writer.examples.json",
        "activities.so",
        "datetime.py",
        "dataclasses.py",
    ] {
        let path = root.join(collision);
        fs::write(&path, []).unwrap();
        assert!(api(&project, proposal()).is_err(), "{collision}");
        assert_eq!(fs::read(&path).unwrap(), Vec::<u8>::new());
        fs::remove_file(path).unwrap();
    }
    for layout in [
        "[modules.'activities.py']\nlayout='auto'\n",
        "[visual.'activities.py']\nversion=1\n",
        "[project]\norder=['activities.py:activities']\n",
    ] {
        fs::write(root.join(transaction::LAYOUT), layout).unwrap();
        assert!(api(&project, proposal()).is_err());
    }
}

#[test]
fn changing_reviewed_bytes_or_importers_requires_fresh_consent() {
    let (_tmp, root, project) = session();
    let previous = approval(&project);
    let mut mismatch = approval(&project);
    assert!(api(&project, previous).is_err());
    mismatch["record"] = json!("Alternate");
    assert!(api(&project, mismatch).is_err());
    assert!(!root.join("activities.py").exists());
    for (name, change) in [
        (transaction::LAYOUT, "# edit outside studio"),
        ("activities.py", ""),
        ("current.py", "import activities\n"),
        ("activities.hug.toml", "# presentation"),
        ("dataclasses.so", ""),
    ] {
        let save = approval(&project);
        let file = root.join(name);
        fs::write(&file, change).unwrap();
        assert!(api(&project, save.clone()).is_err(), "{name}");
        assert_eq!(fs::read_to_string(&file).unwrap(), change);
        fs::remove_file(file).unwrap();
        assert!(api(&project, save).is_err());
        assert!(!root.join("activities.py").exists());
    }
    api(&project, approval(&project)).unwrap();
    let undo = api(&project, json!({"op":"adaptive_undo"})).unwrap();
    fs::write(
        root.join("caller.py"),
        "from activities import activities\n",
    )
    .unwrap();
    assert!(api(
        &project,
        json!({"op":"adaptive_undo","digest":undo["digest"]})
    )
    .is_err());
    assert!(root.join("activities.py").exists());
    assert!(root.join(transaction::LAYOUT).exists());
}

#[test]
fn reopen_keeps_the_exact_placeholder_inert_and_mapped_until_implemented() {
    let (_tmp, root, project) = session();
    let saved = api(&project, approval(&project)).unwrap();
    let reopened = Project::discover(&root).unwrap();
    let full = reopened.catalog(false).unwrap();
    let visual = &full["adaptive"]["visual"];
    let revision = Snapshot::read(&root.join("activities.py"))
        .unwrap()
        .revision()
        .to_owned();
    assert_eq!(
        reopened.unfinished_line(0, &revision),
        saved["body_line"].as_u64().map(|v| v as usize)
    );
    assert_eq!(
        visual["unfinished"]["body_line"], saved["body_line"],
        "{full}"
    );
    assert_eq!(
        visual["targets"],
        json!(["activities.py:activities", "activities.py:create_activity"])
    );
    assert!(full["adaptive"]["run_scope"].is_null());
    let mut action = json!({"op":"adaptive_layout","scope":"activities.py","layout":"grid",
        "order":visual["order"],"organization":visual["organization"],"visual":visual["design"],"visual_revision":visual["revision"]});
    action["digest"] = api(&reopened, action.clone()).unwrap()["digest"].clone();
    api(&reopened, action).unwrap();
    let file = root.join("activities.py");
    let original = fs::read_to_string(&file).unwrap();
    fs::write(&file, format!("# edited\n{original}")).unwrap();
    let edited = reopened.catalog(true).unwrap();
    assert!(edited["adaptive"]["run_scope"].is_null());
    assert!(edited["adaptive"]["visual"].is_null());
    fs::write(
        &file,
        original.replace("raise NotImplementedError", "_items.append(activity)"),
    )
    .unwrap();
    let implemented = reopened.catalog(true).unwrap();
    assert_eq!(implemented["adaptive"]["run_scope"], "activities.py");
    assert!(implemented["adaptive"]["visual"]["unfinished"].is_null());
    assert_eq!(
        implemented["adaptive"]["visual"]["design"],
        visual["design"]
    );
}
