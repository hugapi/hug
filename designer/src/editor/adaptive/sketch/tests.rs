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

fn sqlite() -> Value {
    let mut request = proposal();
    request["storage"] = json!("sqlite");
    request
}

fn sqlite_approval(project: &Project) -> Value {
    let mut request = sqlite();
    let review = api(project, request.clone()).unwrap();
    request["mode"] = json!("save");
    request["acknowledged"] = json!(true);
    request["digest"] = review["digest"].clone();
    request
}

#[test]
fn sqlite_creates_reviewed_wired_python_only_and_reopens_ready_to_run() {
    let (_tmp, root, project) = session();
    let mut request = sqlite();
    request["mode"] = json!("preview");
    let preview = api(&project, request).unwrap();
    assert!(preview.get("digest").is_none());
    assert!(preview["visual"].get("unfinished").is_none());
    let storage = &preview["visual"]["storage"];
    assert_eq!(
        storage,
        &json!([{"provider":"sqlite","model":"Activity","operations":[
            {"function":"create_activity","method":"add","effect":"write"},
            {"function":"activities","method":"recent","effect":"read"}
        ]}])
    );
    let after = &preview["visual"]["results"]["activities.py:activities"]["after"];
    assert_eq!(after, &json!(["activities.py:create_activity"]));
    let reviewed = api(&project, sqlite()).unwrap();
    assert_eq!(reviewed["source"], preview["source"]);
    assert!(reviewed["review"].to_string().contains("working directory"));
    assert!(reviewed["review"].to_string().contains("No sign-in"));
    let source = reviewed["source"].as_str().unwrap();
    for line in [
        "from datetime import UTC, datetime",
        "    recorded: datetime = field(default_factory=lambda: datetime.now(UTC), init=False)",
        "_items = hug.store.sqlite(\"activities.sqlite3\").collection(\"items\", Activity)",
        "    _items.add(activity)",
        "    return list(_items.recent().items)",
        "hug.refresh(activities, after=create_activity)",
    ] {
        assert!(source.lines().any(|actual| actual == line), "{source}");
        assert!(reviewed["diff"].as_str().unwrap().contains(line));
    }
    assert!(!source.contains("NotImplementedError"));
    assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
    let saved = api(&project, sqlite_approval(&project)).unwrap();
    assert!(saved["body_line"].is_null());
    assert_eq!(
        fs::read_to_string(root.join("activities.py")).unwrap(),
        source
    );
    assert_eq!(reverse(&project)["removed_module"], true);
    assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
    assert_eq!(reverse(&project)["removed_module"], false);
    let reopened = Project::discover(&root).unwrap().catalog(false).unwrap();
    let adaptive = &reopened["adaptive"];
    assert_eq!(adaptive["run_scope"], "activities.py");
    assert_eq!(
        &adaptive["visual"]["results"]["activities.py:activities"]["after"],
        after
    );
    assert_eq!(&adaptive["visual"]["storage"], storage);
    assert!(adaptive["visual"]["unfinished"].is_null());
    assert_eq!(fs::read_dir(&root).unwrap().count(), 2);
    let db = root.join("activities.sqlite3");
    fs::write(&db, b"existing local records").unwrap();
    assert!(api(&project, json!({"op":"adaptive_undo"})).is_err());
    assert_eq!(fs::read(&db).unwrap(), b"existing local records");
    assert!(root.join("activities.py").is_file());
}

#[test]
fn sqlite_does_not_adopt_existing_data_or_reuse_storage_consent() {
    let (_tmp, root, project) = session();
    for file in [
        "activities.sqlite3",
        "ACTIVITIES.SQLITE3",
        "activities.sqlite3-wal",
        "activities.sqlite3-journal",
        "activities.sqlite3-shm",
        "sqlite3.py",
    ] {
        let pending = sqlite_approval(&project);
        let path = root.join(file);
        fs::write(&path, b"unrelated").unwrap();
        assert!(api(&project, pending).is_err(), "{file}");
        assert!(api(&project, sqlite()).is_err(), "{file}");
        assert_eq!(fs::read(&path).unwrap(), b"unrelated");
        assert_eq!(fs::read_dir(&root).unwrap().count(), 1);
        fs::remove_file(path).unwrap();
    }
    #[cfg(unix)]
    {
        let pending = sqlite_approval(&project);
        let db = root.join("activities.sqlite3");
        std::os::unix::fs::symlink(root.join("missing"), &db).unwrap();
        assert!(api(&project, pending).is_err());
        assert!(api(&project, sqlite()).is_err());
        assert!(db.is_symlink());
        fs::remove_file(db).unwrap();
    }
    let mut pending = approval(&project);
    pending["storage"] = json!("sqlite");
    assert!(api(&project, pending).is_err());
    let mut pending = sqlite_approval(&project);
    pending["storage"] = json!("memory");
    assert!(api(&project, pending).is_err());
    for (key, bad) in [
        ("storage", "sqlite:other"),
        ("database", "../../external"),
        ("reader", "hug"),
        ("record", "UTC"),
        ("path", "../file.py"),
    ] {
        let mut request = sqlite();
        request[key] = json!(bad);
        assert!(api(&project, request).is_err(), "{key}: {bad}");
    }
    let mut no_timestamp = sqlite();
    for key in ["timestamp", "visual", "organization", "order", "layout"] {
        no_timestamp.as_object_mut().unwrap().remove(key);
    }
    let review = api(&project, no_timestamp).unwrap();
    assert!(!review["source"].as_str().unwrap().contains("datetime"));
    assert_eq!(fs::read_dir(root).unwrap().count(), 0);
}
#[test]
fn occupied_filename_projects_only_the_new_record_and_never_grants_a_write() {
    let (_temp, root, _) = session();
    let module = root.join("activities.py");
    let saved="from pathlib import Path\nPath('imported').touch()\n\ndef private_example(title:str):return title\n";
    fs::write(&module, saved).unwrap();
    fs::write(
        root.join("activities.hug.toml"),
        "[private_example]\ntitle='Existing title'\n",
    )
    .unwrap();
    let settings =
        "[modules.\"activities.py\"]\nlayout='sidebar'\nhidden=['activities.py:private_example']\n";
    fs::write(root.join("hug.layout.toml"), settings).unwrap();
    let project = Project::discover(&root).unwrap();
    let mut preview = proposal();
    preview["mode"] = json!("preview");
    let response = api(&project, preview.clone()).unwrap();
    assert_eq!(response["visual"]["attach_only"], true);
    assert_eq!(
        response["visual"]["results"]["activities.py:activities"]["output_only"],
        json!(["recorded"])
    );
    assert_eq!(
        response["visual"]["tools"]["activities.py:create_activity"]["record"]["name"],
        "Activity"
    );
    assert_eq!(response["visual"]["targets"].as_array().unwrap().len(), 2);
    for word in ["private_example", "Existing title", "sidebar"] {
        assert!(!response.to_string().contains(word), "{word}");
    }
    for key in ["digest", "diff", "source"] {
        assert!(response.get(key).is_none());
    }
    assert!(api(&project, proposal()).is_err());
    preview["mode"] = json!("save");
    preview["acknowledged"] = json!(true);
    preview["digest"] = json!("preview");
    assert!(api(&project, preview).is_err());
    assert_eq!(fs::read_to_string(&module).unwrap(), saved);
    assert_eq!(
        fs::read_to_string(root.join("hug.layout.toml")).unwrap(),
        settings
    );
    assert!(!root.join("imported").exists());
}

fn unique_sketch() -> Value {
    let mut draft = sqlite();
    draft["fields"][0]["unique"] = json!("exact");
    draft["fields"]
        .as_array_mut()
        .unwrap()
        .push(json!({"name":"code","kind":"str","unique":"folded"}));
    draft
}

#[test]
fn unique_text_is_independent_reviewed_and_visible_after_reopening() {
    let (_temp, root, project) = session();
    let mut request = unique_sketch();
    let review = api(&project, request.clone()).unwrap();
    let source = review["source"].as_str().unwrap();
    assert_eq!(source.matches("from typing import Annotated").count(), 1);
    assert!(source.contains("    title: Annotated[str, hug.Unique()]\n"));
    assert!(source.contains("    code: Annotated[str, hug.Unique(case_sensitive=False)]\n"));
    assert_eq!(source.matches("hug.Unique(").count(), 2);
    let notices = review["review"].to_string();
    for message in [
        "title must be unique in items",
        "exact text",
        "code must be unique in items",
        "case folding",
        "NFC",
        "archived",
        "Empty text",
        "Whitespace",
        "independently",
        "No existing data is migrated",
    ] {
        assert!(notices.contains(message), "{message}");
    }
    let verify = |visual: &Value| {
        let fields = &visual["modeling"]["records"][0]["fields"];
        assert_eq!(fields[0]["unique"]["case_sensitive"], true);
        assert_eq!(fields[4]["unique"]["case_sensitive"], false);
        assert!(fields[1].get("unique").is_none());
        let inputs = &visual["tools"]["activities.py:create_activity"]["fields"];
        assert_eq!(inputs[0]["control"], "text");
        assert_eq!(inputs[4]["required"], true);
        let rows = &visual["results"]["activities.py:activities"];
        assert_eq!(rows["after"], json!(["activities.py:create_activity"]));
        assert_eq!(
            rows["columns"],
            json!(["title", "minutes", "cost", "finished", "code", "recorded"])
        );
    };
    verify(&review["visual"]);
    assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
    request["digest"] = review["digest"].clone();
    request["mode"] = json!("save");
    request["acknowledged"] = json!(true);
    api(&project, request).unwrap();
    assert_eq!(
        fs::read_to_string(root.join("activities.py")).unwrap(),
        source
    );
    reverse(&project);
    reverse(&project);
    let catalog = Project::discover(&root).unwrap().catalog(false).unwrap();
    assert_eq!(catalog["adaptive"]["run_scope"], "activities.py");
    verify(&catalog["adaptive"]["visual"]);
    assert!(!root.join("activities.sqlite3").exists());
}

#[test]
fn uniqueness_requires_explicit_storage_text_names_and_fresh_review() {
    let (_tmp, root, project) = session();
    let original = api(&project, sqlite()).unwrap();
    assert!(!original["source"].as_str().unwrap().contains("typing"));
    let mut omitted = sqlite();
    omitted["fields"][0]["unique"] = Value::Null;
    assert_eq!(
        api(&project, omitted).unwrap()["source"],
        original["source"]
    );
    for (pointer, value) in [
        ("/storage", "memory"),
        ("/fields/0/unique", "maybe"),
        ("/record", "Annotated"),
        ("/parameter", "Annotated"),
        ("/fields/0/name", "Annotated"),
        ("/writer", "Annotated"),
        ("/timestamp", "Annotated"),
        ("/fields/0/name", "hug"),
    ] {
        let mut invalid = unique_sketch();
        *invalid.pointer_mut(pointer).unwrap() = json!(value);
        assert!(api(&project, invalid).is_err(), "{pointer}");
    }
    for index in 1..=3 {
        let mut invalid = unique_sketch();
        invalid["fields"][index]["unique"] = json!("exact");
        assert!(api(&project, invalid).is_err());
    }
    let mut changed = unique_sketch();
    changed["digest"] = api(&project, changed.clone()).unwrap()["digest"].clone();
    changed["mode"] = json!("save");
    changed["acknowledged"] = json!(true);
    changed["fields"][0]["unique"] = json!("folded");
    assert!(api(&project, changed).is_err());
    assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
}

#[test]
fn unique_text_checks_typing_shadows_at_review_save_and_undo() {
    let (_tmp, root, project) = session();
    let mut no_clock = unique_sketch();
    for key in ["timestamp", "visual", "organization", "order", "layout"] {
        no_clock.as_object_mut().unwrap().remove(key);
    }
    let mut shadow = no_clock.clone();
    shadow["path"] = json!("typing.py");
    assert!(api(&project, shadow).unwrap_err().contains("shadow"));
    for name in ["typing.py", "Typing", "typing.abi3.so", "typing.pyc"] {
        let mut save = no_clock.clone();
        let review = api(&project, no_clock.clone()).unwrap();
        assert!(review["source"].as_str().unwrap().starts_with(
            "from dataclasses import dataclass\nfrom typing import Annotated\n\nimport hug"
        ));
        save["digest"] = review["digest"].clone();
        save["mode"] = json!("save");
        save["acknowledged"] = json!(true);
        let path = root.join(name);
        fs::write(&path, "raise RuntimeError").unwrap();
        assert!(api(&project, no_clock.clone()).is_err(), "{name}");
        assert!(api(&project, save).is_err());
        fs::remove_file(path).unwrap();
    }
    let mut save = no_clock.clone();
    save["digest"] = api(&project, no_clock).unwrap()["digest"].clone();
    save["mode"] = json!("save");
    save["acknowledged"] = json!(true);
    api(&project, save).unwrap();
    fs::write(root.join("typing.py"), "raise RuntimeError").unwrap();
    assert!(api(&project, json!({"op":"adaptive_undo"})).is_err());
    assert!(root.join("activities.py").is_file());
}
