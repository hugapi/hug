//! Exercise the session boundary with disposable source files, no Python worker.
use crate::{
    editor::{Action, Project},
    run::Runner,
};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::Mutex,
};

const SOURCE: &str = r#"from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
Path(__file__).with_suffix(".imported").touch()

@dataclass
class Activity:
    title: str
    author: str
    timestamp: datetime = field(default_factory=datetime.now, init=False)
    _internal: str = "private-canary"

_activities: list[Activity] = []
def create_activity(activity: Activity):
    _activities.append(activity)

def activities() -> list[Activity]:
    return _activities

def export_activity(title: str = "default-canary") -> str:
    return title.upper()
"#;

const COMPANION: &str = r#"[create_activity]
title = "Record an activity"
button = "Add"
[create_activity.fields."activity.title"]
label = "What happened?"
hint = "Use a short title"
"#;

fn project() -> (tempfile::TempDir, PathBuf) {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path().canonicalize().unwrap();
    fs::write(root.join("file.py"), SOURCE).unwrap();
    fs::write(root.join("file.hug.toml"), COMPANION).unwrap();
    (temp, root)
}

fn api(project: &Project, action: Value) -> Result<Value, String> {
    let action: Action =
        serde_json::from_value(action).map_err(|e| format!("Malformed action: {e}"))?;
    project.handle(action, &Mutex::new(Runner::new(Path::new("unused"))))
}

fn open(root: &Path, file: bool) -> Project {
    if file {
        Project::file(&root.join("file.py")).unwrap()
    } else {
        Project::discover(root).unwrap()
    }
}

fn canvas(project: &Project) -> Value {
    let result = api(project, json!({"op":"project"})).unwrap();
    let canvas = &result["adaptive"]["visual"];
    assert_eq!(canvas["scope"], "file.py", "{result}");
    assert_eq!(canvas["version"], 1);
    assert_eq!(canvas["editable"], true);
    assert!(canvas["revision"].is_string());
    canvas.clone()
}

fn change(canvas: &Value) -> Value {
    json!({
        "op":"adaptive_layout","scope":"file.py","layout":"inherit","order":[],
        "organization":{"hidden":["file.py:export_activity"],"groups":{}},
        "visual_revision":canvas["revision"],
        "visual":{
            "blocks":[{"id":"heading","kind":"heading","text":"Activity journal"},
                       {"id":"intro","kind":"text","text":"Add a short note."}],
            "results":{"file.py:activities":{
                "narrow":{"kind":"cards","title":"title","subtitle":"author"},
                "wide":{"kind":"table","fields":["title","author","timestamp"]}
            }}
        }
    })
}

fn save(project: &Project, request: &Value) -> Value {
    let reviewed = api(project, request.clone()).unwrap();
    let mut save = request.clone();
    save["digest"] = reviewed["digest"].clone();
    save
}

#[test]
fn shared_field_sources_keep_explicit_equal_values_and_omit_defaults() {
    let (_temp, root) = project();
    fs::write(
        root.join("file.hug.toml"),
        format!("{COMPANION}rows = 4\n[export_activity.fields.title]\nlabel = 'Title'\n"),
    )
    .unwrap();
    let displayed = canvas(&open(&root, false));
    let fields = &displayed["tools"]["file.py:create_activity"]["fields"];
    assert_eq!(fields[0]["automatic"], json!({"label":"Activity · Title"}));
    assert_eq!(
        fields[0]["saved"],
        json!({"label":"What happened?", "hint":"Use a short title", "rows":4})
    );
    assert_eq!(fields[0]["rows"], 4);
    assert_eq!(fields[1]["automatic"], json!({"label":"Activity · Author"}));
    assert_eq!(fields[1]["saved"], json!({}));
    assert_eq!(fields[1]["label"], "Activity · Author");
    assert!(fields[1]["hint"].is_null());
    let title = &displayed["tools"]["file.py:export_activity"]["fields"][0];
    assert_eq!(title["automatic"], json!({"label":"Title"}));
    assert_eq!(title["saved"], title["automatic"]);
    assert!(!displayed.to_string().contains("default-canary"));
    assert!(!root.join("file.imported").exists());
}

#[test]
fn shared_field_sources_follow_python_textarea_rows() {
    let (_temp, root) = project();
    fs::write(
        root.join("file.py"),
        "import hug\nfrom typing import Annotated\ndef record(notes: Annotated[str, hug.TextArea(rows=6)]): pass\n",
    )
    .unwrap();
    fs::write(root.join("file.hug.toml"), "").unwrap();
    let displayed = canvas(&open(&root, false));
    let notes = &displayed["tools"]["file.py:record"]["fields"][0];
    assert_eq!(notes["automatic"], json!({"label":"Notes", "rows":6}));
    assert_eq!(notes["saved"], json!({}));
    assert_eq!(notes["rows"], 6);
}

#[test]
fn public_tools_are_inert_and_keep_order_separate_from_parent_settings() {
    let (_temp, root) = project();
    fs::write(root.join("hug.layout.toml"),"[project]\nlayout = 'stack'\n[modules.'file.py']\nlayout = 'grid'\norder=['file.py:export_activity']\n").unwrap();
    let directory = open(&root, false);
    let displayed = canvas(&directory);
    assert_eq!(displayed, canvas(&open(&root, true)));
    assert_eq!(displayed["preference"], "grid");
    assert_eq!(displayed["order"], json!([2]));
    assert_eq!(
        displayed["targets"],
        json!([
            "file.py:export_activity",
            "file.py:create_activity",
            "file.py:activities"
        ])
    );
    let tool = &displayed["tools"]["file.py:create_activity"];
    assert_eq!(
        tool["record"],
        json!({"name":"Activity","parameter":"activity"})
    );
    let list = &displayed["results"]["file.py:activities"];
    assert_eq!(list["record"], "Activity");
    assert_eq!(list["output_only"], json!(["timestamp"]));
    assert!(displayed["tools"]["file.py:export_activity"]
        .get("record")
        .is_none());
    assert_eq!(tool["title"], "Record an activity");
    assert_eq!(tool["button"], "Add");
    assert_eq!(tool["button_saved"], true);
    assert!(displayed["tools"]["file.py:export_activity"]["button_saved"].is_null());
    let inputs = tool["fields"].as_array().unwrap();
    assert_eq!(inputs.len(), 2);
    assert_eq!(inputs[0]["name"], "activity.title");
    assert_eq!(inputs[0]["label"], "What happened?");
    assert_eq!(inputs[0]["hint"], "Use a short title");
    assert_eq!(inputs[1]["name"], "activity.author");
    assert_eq!(inputs[1]["type"], "str");
    assert_eq!(
        displayed["results"]["file.py:activities"]["columns"],
        json!(["title", "author", "timestamp"])
    );
    for private in [
        "default-canary",
        "private-canary",
        "_internal",
        "Path(__file__)",
        root.to_str().unwrap(),
    ] {
        assert!(!displayed.to_string().contains(private));
    }
    assert!(!root.join("file.imported").exists());
}

#[test]
fn combined_edit_review_save_undo_redo_and_reopen() {
    for file in [false, true] {
        let (_temp, root) = project();
        let original = "# Keep these bytes.\n[project]\nlayout = 'stack' # Parent setting\n";
        let layout = root.join("hug.layout.toml");
        fs::write(&layout, original).unwrap();
        let session = open(&root, file);
        let displayed = canvas(&session);
        let request = change(&displayed);
        let reviewed = api(&session, request.clone()).unwrap();
        let diff = reviewed["diff"].as_str().unwrap();
        assert!(
            diff.contains("Activity journal")
                && diff.contains("hidden")
                && diff.contains("timestamp")
        );
        assert!(!diff.contains("canary"));
        assert_eq!(fs::read_to_string(&layout).unwrap(), original);
        let preview = &reviewed["adaptive"]["visual"];
        assert_eq!(
            preview["organization"]["hidden"],
            request["organization"]["hidden"]
        );
        assert_eq!(
            preview["sections"][0]["names"],
            json!(["create_activity", "activities"])
        );
        assert!(preview["tools"]["file.py:export_activity"].is_object());
        let approval = save(&session, &request);
        assert_eq!(api(&session, approval.clone()).unwrap()["saved"], true);
        assert!(api(&session, approval).is_err());
        let after = fs::read_to_string(&layout).unwrap();
        assert!(after.starts_with(original));
        let reopened = canvas(&open(&root, !file));
        assert_eq!(preview["design"], reopened["design"]);
        assert_ne!(displayed["revision"], reopened["revision"]);
        for expected in [original, after.as_str()] {
            let undo = api(&session, json!({"op":"adaptive_undo"})).unwrap();
            let reverse = json!({"op":"adaptive_undo","digest":undo["digest"]});
            api(&session, reverse.clone()).unwrap();
            assert!(api(&session, reverse).is_err());
            assert_eq!(fs::read_to_string(&layout).unwrap(), expected);
        }
        assert_eq!(fs::read_to_string(root.join("file.py")).unwrap(), SOURCE);
        assert_eq!(
            fs::read_to_string(root.join("file.hug.toml")).unwrap(),
            COMPANION
        );
        assert!(!root.join("file.imported").exists());
    }
}

#[test]
fn reject_stale_drafts_different_selections_and_replayed_approvals() {
    for file in [false, true] {
        for path in ["file.py", "file.hug.toml", "hug.layout.toml"] {
            let (_temp, root) = project();
            let session = open(&root, file);
            let request = change(&canvas(&session));
            let mut replaced = save(&session, &request);
            replaced["visual"]["blocks"][0]["text"] = json!("Unreviewed");
            assert!(api(&session, replaced).is_err());
            let approval = save(&session, &request);
            let dependency = root.join(path);
            let original = fs::read_to_string(&dependency).unwrap_or_default();
            let changed = format!("{original}\n# Other tool\n");
            fs::write(&dependency, &changed).unwrap();
            assert!(api(&session, approval.clone()).is_err());
            assert!(api(&session, request.clone()).is_err());
            assert_eq!(fs::read_to_string(&dependency).unwrap(), changed);
            fs::write(&dependency, original).unwrap();
            assert!(api(&session, approval).is_err());
        }
    }
}

#[test]
fn file_only_never_lists_siblings_or_grants_project_editing() {
    let (_temp, root) = project();
    fs::write(root.join("other.py"), "unparseable(").unwrap();
    let layout = root.join("hug.layout.toml");
    let original = "[project]\norder=['other.py:other']\n";
    fs::write(&layout, original).unwrap();
    let session = open(&root, true);
    let view = canvas(&session);
    assert!(!view.to_string().contains("other.py"));
    let request = change(&view);
    for scope in ["project", "other.py", "../file.py", "file.py:activities"] {
        let mut wrong = request.clone();
        wrong["scope"] = json!(scope);
        assert!(api(&session, wrong).is_err());
    }
    let mut legacy = request.clone();
    for key in ["visual", "visual_revision"] {
        legacy.as_object_mut().unwrap().remove(key);
        assert!(api(&session, legacy.clone()).is_err());
    }
    let single = Project::one(&root.join("file.py"), "activities").unwrap();
    assert!(api(&single, request.clone()).is_err());
    let approval = save(&session, &request);
    fs::write(root.join("other.py"), "still unparseable(").unwrap();
    api(&session, approval).unwrap();
    assert!(fs::read_to_string(&layout).unwrap().starts_with(original));
    fs::write(root.join("file.hug.toml"), "# edited\n").unwrap();
    assert!(api(&session, json!({"op":"adaptive_undo"})).is_err());
}

#[test]
fn record_binding_excludes_extra_parameters_and_private_context() {
    let (_temp, root) = project();
    let extra = "
def extra(activity: Activity, tag: str): pass
def guarded(activity: Activity, _actor: str = 'private-canary'): pass
def guarded_list(_actor: str = 'private-canary') -> list[Activity]: return []
def single(item: Activity): pass
";
    fs::write(root.join("file.py"), format!("{SOURCE}{extra}")).unwrap();
    let displayed = canvas(&open(&root, true));
    let tools = &displayed["tools"];
    assert_eq!(
        tools["file.py:single"]["record"],
        json!({"name":"Activity","parameter":"item"})
    );
    for tool in ["file.py:extra", "file.py:guarded"] {
        assert!(tools[tool].get("record").is_none());
    }
    let reader = &displayed["results"]["file.py:guarded_list"];
    assert!(reader.get("record").is_none() && reader.get("output_only").is_none());
    assert!(!displayed.to_string().contains("private-canary"));
    assert!(!root.join("file.imported").exists());
}

#[test]
fn linked_results_expose_only_verified_public_choice_filters_without_imports() {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path().canonicalize().unwrap();
    let source = r#"from dataclasses import dataclass
from pathlib import Path
from typing import Literal
import hug

Path(__file__).with_suffix(".imported").touch()

@dataclass
class Task:
    title: str

def record(task: Task):
    Path(__file__).with_suffix(".written").touch()

def recent(*, station: Literal['Bench', 'All'] = 'All', work_shift: Literal['Day', 'Night'] = 'Day') -> list[Task]:
    Path(__file__).with_suffix(".called").touch()
    return []

def manual(*, station: Literal['Bench', 'All'] = 'All') -> list[Task]:
    return []

def private_reader(*, _actor: str = 'private-canary') -> list[Task]:
    return []

hug.refresh(recent, after=record)
"#;
    fs::write(root.join("file.py"), source).unwrap();
    for file in [true, false] {
        let displayed = canvas(&open(&root, file));
        let results = &displayed["results"];
        assert_eq!(
            results["file.py:recent"]["after"],
            json!(["file.py:record"])
        );
        assert_eq!(
            results["file.py:recent"]["filters"],
            json!([
                {"name":"station","label":"Station","choices":["Bench","All"],"selected":1},
                {"name":"work_shift","label":"Work Shift","choices":["Day","Night"],"selected":0}
            ])
        );
        let manual = &results["file.py:manual"];
        assert!(
            manual.is_object() && manual.get("filters").is_none() && manual.get("after").is_none()
        );
        assert!(results.get("file.py:private_reader").is_none());
        for hidden in ["private-canary", "_actor", "Path(__file__)", ".called"] {
            assert!(!displayed.to_string().contains(hidden));
        }
        assert_eq!(fs::read_dir(&root).unwrap().count(), 1);
        assert_eq!(fs::read_to_string(root.join("file.py")).unwrap(), source);
    }
    let paged = source
        .replace("def recent(*,", "def recent(cursor=None, limit=2, *,")
        .replacen("-> list[Task]", "-> hug.Page[Task]", 1);
    fs::write(root.join("file.py"), paged).unwrap();
    for file in [true, false] {
        let displayed = canvas(&open(&root, file));
        let shape = &displayed["results"]["file.py:recent"];
        assert_eq!(shape["page_size"], 2);
        assert_eq!(shape["filters"][0]["name"], "station");
        let inputs = displayed["tools"]["file.py:recent"]["fields"]
            .as_array()
            .unwrap();
        assert_eq!(inputs.len(), 2);
        assert_eq!(inputs[0]["name"], "station");
        assert!(!displayed.to_string().contains("cursor"));
        assert_eq!(fs::read_dir(&root).unwrap().count(), 1);
    }
}

#[test]
fn choice_and_list_controls_never_project_default_values() {
    let (_temp, root) = project();
    fs::write(root.join("file.py"),"from typing import Literal\ndef choose(tag: Literal['One','Two']='Two'):\n    pass\ndef collect(items: list[str]):\n    pass\n").unwrap();
    let displayed = canvas(&open(&root, true));
    let input = &displayed["tools"]["file.py:choose"]["fields"][0];
    assert_eq!(input["choices"], json!(["One", "Two"]));
    assert_eq!(input["required"], false);
    assert!(input.get("default").is_none() && input.get("selected").is_none());
    assert_eq!(
        displayed["tools"]["file.py:collect"]["fields"][0]["max_items"],
        hug_core::MAX_ITEMS
    );
}

#[test]
fn one_function_opens_a_canvas_but_explicit_named_launch_stays_narrow() {
    let temp = tempfile::tempdir().unwrap();
    let root = temp.path().canonicalize().unwrap();
    let file = root.join("file.py");
    fs::write(&file, "def quote(weight: int): return weight\n").unwrap();
    for single in [true, false] {
        let session = open(&root, single);
        assert_eq!(canvas(&session)["targets"], json!(["file.py:quote"]));
        let named = Project::one(&file, "quote").unwrap();
        assert!(named.catalog(false).unwrap().get("adaptive").is_none());
        assert!(named.catalog(true).unwrap().get("adaptive").is_none());
    }
}

#[test]
fn saved_membership_effects_follow_the_exact_inverse_and_refuse_stale_sources() {
    for file in [true, false] {
        let (_tmp, root) = project();
        let session = open(&root, file);
        let mut edit = change(&canvas(&session));
        edit["visual"]["members"] = json!(["file.py:activities"]);
        let review = api(&session, edit.clone()).unwrap();
        let impact = &review["membership"];
        assert_eq!(impact["scope"], "file.py");
        assert_eq!(impact["before"]["curated"], false);
        assert_eq!(
            impact["after"],
            json!({"curated":true,"included":["file.py:activities"]})
        );
        assert_eq!(
            impact["results"],
            json!({"file.py:activities":{"passive_after":["file.py:create_activity"]}})
        );
        assert!(!impact.to_string().contains("canary"));
        edit["digest"] = review["digest"].clone();
        api(&session, edit).unwrap();
        let layout = root.join("hug.layout.toml");
        let saved = fs::read(&layout).unwrap();
        for forward in [false, true] {
            let undo = api(&session, json!({"op":"adaptive_undo"})).unwrap();
            let delta = &undo["membership"];
            assert_eq!(delta["scope"], "file.py");
            assert_eq!(delta["results"], impact["results"]);
            assert_eq!(
                delta["before"],
                impact[if forward { "before" } else { "after" }]
            );
            assert_eq!(
                delta["after"],
                impact[if forward { "after" } else { "before" }]
            );
            api(
                &session,
                json!({"op":"adaptive_undo","digest":undo["digest"]}),
            )
            .unwrap();
            assert_eq!(layout.exists(), forward);
        }
        assert_eq!(fs::read(&layout).unwrap(), saved);
        let undo = api(&session, json!({"op":"adaptive_undo"})).unwrap();
        fs::write(root.join("file.py"), format!("{SOURCE}# external edit\n")).unwrap();
        assert!(api(
            &session,
            json!({"op":"adaptive_undo","digest":undo["digest"]})
        )
        .is_err());
        assert_eq!(fs::read(&layout).unwrap(), saved);
        assert!(!root.join("file.imported").exists());
    }
}

#[test]
fn hidden_then_curated_including_intentionally_empty_without_granting_run() {
    let (_tmp, root) = project();
    let session = open(&root, false);
    let mut edit = change(&canvas(&session));
    edit["visual"]["members"] = json!(["file.py:activities", "file.py:export_activity"]);
    let approved = save(&session, &edit);
    api(&session, approved).unwrap();
    let current = session.catalog(true).unwrap();
    let visual = &current["adaptive"]["visual"];
    assert_eq!(visual["tools"].as_object().unwrap().len(), 3);
    assert_eq!(visual["sections"][0]["names"], json!(["activities"]));
    assert_eq!(session.module_functions("file.py").unwrap(), ["activities"]);
    edit["visual_revision"] = visual["revision"].clone();
    edit["visual"]["members"] = json!([]);
    api(&session, save(&session, &edit)).unwrap();
    let reopened = open(&root, false);
    let content = reopened.catalog(false).unwrap();
    assert_eq!(
        content["adaptive"]["visual"]["design"]["members"],
        json!([])
    );
    assert_eq!(content["adaptive"]["visual"]["sections"], json!([]));
    assert_eq!(content["adaptive"]["run_scope"], "file.py");
    assert!(reopened.module_functions("file.py").unwrap().is_empty());
    let named = Project::one(&root.join("file.py"), "create_activity").unwrap();
    assert_eq!(
        named.catalog(false).unwrap()["targets"][0]["name"],
        "create_activity"
    );
    assert!(!root.join("file.imported").exists());
}

#[test]
fn invalid_and_unrelated_mappings_report_without_exposing_fields_or_broadening_scope() {
    let (_tmp, root) = project();
    let session = open(&root, false);
    let mut edit = change(&canvas(&session));
    edit["visual"]["results"]["file.py:activities"]["wide"]["fields"] =
        json!(["title", "_internal"]);
    assert!(api(&session, edit).is_err());
    let action = change(&canvas(&session));
    api(&session, save(&session, &action)).unwrap();
    fs::write(
        root.join("file.py"),
        SOURCE.replace("def activities(", "def history("),
    )
    .unwrap();
    let stale = session.catalog(true).unwrap();
    assert!(stale["adaptive"]["run_scope"].is_null());
    assert!(stale["adaptive"]["visual_warning"].is_string());
    assert!(stale["adaptive"]["visual"].is_null());
    assert!(!stale.to_string().contains("private-canary"));
    fs::write(root.join("file.py"), SOURCE).unwrap();
    let layout = root.join("hug.layout.toml");
    let initial = fs::read_to_string(&layout).unwrap();
    fs::write(
        layout,
        format!("{initial}\n[visual.'removed.py']\nversion=1\n"),
    )
    .unwrap();
    let warning = session.catalog(true).unwrap();
    assert!(warning["adaptive"]["visual_warning"].is_string());
    assert_eq!(warning["adaptive"]["visual"]["scope"], "file.py");
    assert!(open(&root, true).catalog(false).unwrap()["adaptive"]
        .get("visual_warning")
        .is_none());
}

#[test]
fn styles_review_only_real_ancestors_and_form_choices_survive_reopen() {
    let (_temp, root) = project();
    let project = open(&root, false);
    let mut request = change(&canvas(&project));
    request["appearance"] = json!({"other.py":{"shared":{"scale":120}}});
    assert!(api(&project, request.clone()).is_err());
    request["appearance"] =
        json!({"project":{"shared":{"scale":120}},"file.py":{"web+narrow":{"spacing":8}}});
    request["visual"]["forms"] = json!({"file.py:create_activity":{"confirmation":"Save this entry?","clear_on_success":["activity.title"],"focus_on_success":"activity.author"}});
    request["visual"]["blocks"][0]["style"] = json!({"shared":{"font":"serif"}});
    let approved = save(&project, &request);
    api(&project, approved).unwrap();
    let reopened = canvas(&open(&root, true));
    assert_eq!(reopened["appearance"][0]["rules"]["shared"]["scale"], 120);
    assert_eq!(
        reopened["appearance"][1]["rules"]["web+narrow"]["spacing"],
        8
    );
    assert_eq!(reopened["design"], request["visual"]);
    assert_eq!(fs::read_to_string(root.join("file.py")).unwrap(), SOURCE);
    assert!(!root.join("file.imported").exists());
}

#[test]
fn a_single_stale_width_can_be_reviewed_without_changing_the_saved_file() {
    let (_tmp, root) = project();
    let session = open(&root, false);
    let mut request = change(&canvas(&session));
    request["visual"]["results"]["file.py:activities"]["wide"]["fields"] =
        json!(["title", "timestamp"]);
    api(&session, save(&session, &request)).unwrap();
    let path = root.join("hug.layout.toml");
    let before = fs::read(&path).unwrap();
    fs::write(
        root.join("file.py"),
        SOURCE.replace("author: str", "creator: str"),
    )
    .unwrap();
    for file in [false, true] {
        let current = open(&root, file);
        let preview = canvas(&current);
        assert_eq!(
            preview["result_reset"],
            json!({"width":"narrow","target":"file.py:activities"})
        );
        assert_eq!(
            preview["design"]["results"]["file.py:activities"]["wide"]["fields"],
            json!(["title", "timestamp"])
        );
        assert_eq!(
            preview["organization"]["hidden"],
            json!(["file.py:export_activity"])
        );
        request["visual"] = preview["design"].clone();
        request["visual_revision"] = preview["revision"].clone();
        let approved = save(&current, &request);
        assert_eq!(fs::read(&path).unwrap(), before);
        if file {
            api(&current, approved).unwrap();
            assert!(canvas(&open(&root, true))["result_reset"].is_null());
        }
    }
    assert!(!root.join("file.imported").exists());
}

#[test]
fn stale_views_together_still_require_current_source_and_explicit_save() {
    let (_tmp, root) = project();
    let session = open(&root, false);
    let mut request = change(&canvas(&session));
    api(&session, save(&session, &request)).unwrap();
    let path = root.join("hug.layout.toml");
    let before = fs::read(&path).unwrap();
    let python = root.join("file.py");
    let revised = SOURCE.replace("author: str", "creator: str");
    fs::write(&python, &revised).unwrap();
    let project = open(&root, true);
    let view = canvas(&project);
    assert_eq!(
        view["result_reset"]["changes"],
        json!([
            {"width":"narrow","target":"file.py:activities"},
            {"width":"wide","target":"file.py:activities"}
        ])
    );
    assert_eq!(view["organization"], request["organization"]);
    request["visual"] = view["design"].clone();
    request["visual_revision"] = view["revision"].clone();
    let approved = save(&project, &request);
    fs::write(&python, format!("{revised}# changed again\n")).unwrap();
    assert!(api(&project, approved).is_err());
    assert_eq!(fs::read(path).unwrap(), before);
    assert!(!root.join("file.imported").exists());
}

#[test]
fn storage_is_static_and_never_exposes_provider_arguments() {
    let (_temp, root) = project();
    let source = SOURCE
        .replace("_activities: list[Activity] = []", "import hug\n_activities = hug.store.sqlite('location-canary.db').collection('collection-canary', Activity)")
        .replace("_activities.append", "_activities.add")
        .replace("return _activities", "return list(_activities.recent().items)");
    fs::write(root.join("file.py"), source).unwrap();
    let view = canvas(&open(&root, true));
    let info = &view["storage"][0];
    assert_eq!(info["provider"], "sqlite");
    assert_eq!(info["model"], "Activity");
    assert_eq!(
        info["operations"],
        json!([
            {"function":"create_activity","method":"add","effect":"write"},
            {"function":"activities","method":"recent","effect":"read"}
        ])
    );
    assert!(!view.to_string().contains("canary"));
    assert!(!root.join("file.imported").exists());
    assert!(!root.join("location-canary.db").exists());
}

#[test]
fn shared_result_repair_requires_review_and_keeps_unrelated_views() {
    let (_tmp, root) = project();
    let source = format!("{SOURCE}\n_history: list[Activity] = []\ndef history() -> list[Activity]: return _history\ndef recent() -> list[Activity]: return _activities\n");
    let python = root.join("file.py");
    let layout = root.join("hug.layout.toml");
    fs::write(&python, &source).unwrap();
    let first = open(&root, false);
    let mut request = change(&canvas(&first));
    request["visual"]["result_sources"] =
        json!({"file.py:history":"file.py:activities","file.py:recent":"file.py:activities"});
    api(&first, save(&first, &request)).unwrap();
    let before = fs::read_to_string(&layout).unwrap();
    assert_eq!(canvas(&open(&root, true))["design"], request["visual"]);
    let changed = source
        .replace(
            "_history: list[Activity]",
            "@dataclass\nclass Archived:\n    title: str\n\n_history: list[Archived]",
        )
        .replace("history() -> list[Activity]", "history() -> list[Archived]");
    fs::write(&python, &changed).unwrap();
    for file in [false, true] {
        let session = open(&root, file);
        let view = canvas(&session);
        assert_eq!(
            view["result_reset"],
            json!({"unlinks":[{"target":"file.py:history","source":"file.py:activities"}]})
        );
        assert_eq!(
            view["design"]["result_sources"],
            json!({"file.py:recent":"file.py:activities"})
        );
        assert_eq!(view["design"]["results"], request["visual"]["results"]);
        assert!(api(&session, json!({"op":"project"})).unwrap()["adaptive"]["run_scope"].is_null());
        request["visual_revision"] = view["revision"].clone();
        request["visual"] = view["design"].clone();
        let approved = save(&session, &request);
        assert_eq!(fs::read_to_string(&layout).unwrap(), before);
        if !file {
            fs::write(&python, format!("{changed}# external edit\n")).unwrap();
            assert!(api(&session, approved).is_err());
            assert_eq!(fs::read_to_string(&layout).unwrap(), before);
            continue;
        }
        api(&session, approved).unwrap();
        let after = fs::read_to_string(&layout).unwrap();
        assert_eq!(
            after,
            before.replace("\"file.py:history\" = \"file.py:activities\", ", "")
        );
        assert!(canvas(&open(&root, false))["result_reset"].is_null());
        for expected in [&before, &after] {
            let review = api(&session, json!({"op":"adaptive_undo"})).unwrap();
            api(
                &session,
                json!({"op":"adaptive_undo","digest":review["digest"]}),
            )
            .unwrap();
            assert_eq!(&fs::read_to_string(&layout).unwrap(), expected);
        }
        let review = api(&session, json!({"op":"adaptive_undo"})).unwrap();
        fs::write(&python, &source).unwrap();
        assert!(api(
            &session,
            json!({"op":"adaptive_undo","digest":review["digest"]})
        )
        .is_err());
        assert_eq!(fs::read_to_string(&layout).unwrap(), after);
    }
    assert!(!root.join("file.imported").exists());
}
#[test]
fn refresh_is_reviewed_python_with_fresh_inputs_and_byte_exact_history() {
    for file in [true, false] {
        let (_dir, root) = project();
        let path = root.join("file.py");
        let source = format!("{}\n# unrelated-private-canary\n", SOURCE).replace('\n', "\r\n");
        fs::write(&path, &source).unwrap();
        let project = open(&root, file);
        let view = canvas(&project);
        assert!(
            view["refresh"]["readers"]
                .as_array()
                .is_some_and(|items| items.contains(&json!("activities"))),
            "{view}"
        );
        let edit = json!({"op":"adaptive_refresh","scope":"file.py","visual_revision":view["revision"],"reader":"activities","writers":["create_activity"]});
        let review = api(&project, edit.clone()).unwrap();
        assert_eq!(fs::read(&path).unwrap(), source.as_bytes());
        assert!(!review.to_string().contains("canary"));
        assert!(review["diff"].as_str().unwrap().contains("hug.refresh("));
        let mut save = edit.clone();
        save["digest"] = review["digest"].clone();
        assert!(api(&project, save.clone()).is_err());
        save["acknowledged"] = json!(true);
        let mut wrong = save.clone();
        wrong["writers"] = json!(["export_activity"]);
        assert!(api(&project, wrong).is_err());
        assert!(api(&project, save.clone()).is_err());
        let review = api(&project, edit.clone()).unwrap();
        save["digest"] = review["digest"].clone();
        let settings = root.join("hug.layout.toml");
        fs::write(&settings, "# external").unwrap();
        assert!(api(&project, save.clone()).is_err());
        fs::remove_file(&settings).unwrap();
        assert!(api(&project, save.clone()).is_err());
        save["digest"] = api(&project, edit.clone()).unwrap()["digest"].clone();
        assert_eq!(api(&project, save.clone()).unwrap()["saved"], true);
        assert!(api(&project, save).is_err());
        let changed = fs::read(&path).unwrap();
        assert!(std::str::from_utf8(&changed)
            .unwrap()
            .contains("hug.refresh(activities, after=create_activity)"));
        for expected in [source.as_bytes(), &changed] {
            let mut undo = json!({"op":"adaptive_undo"});
            let proposed = api(&project, undo.clone()).unwrap();
            assert_eq!(proposed["refresh_history"], true);
            assert_eq!(proposed["scope"], "file.py");
            let effects = proposed["review"].to_string();
            assert!(effects.contains("activities") && effects.contains("timestamp"));
            if expected == source.as_bytes() {
                assert!(effects.contains("snapshots") && effects.contains("Remove the import"));
            } else {
                assert!(
                    effects.contains("Call activities when shown")
                        && effects.contains("100 records")
                );
            }
            assert!(!proposed.to_string().contains("canary"));
            undo["digest"] = proposed["digest"].clone();
            assert!(api(&project, undo.clone()).is_err());
            undo["acknowledged"] = json!(true);
            let before = fs::read(&path).unwrap();
            fs::write(&settings, "# external").unwrap();
            assert!(api(&project, undo.clone()).is_err());
            assert_eq!(fs::read(&path).unwrap(), before);
            fs::remove_file(&settings).unwrap();
            assert!(api(&project, undo.clone()).is_err());
            undo["digest"] =
                api(&project, json!({"op":"adaptive_undo"})).unwrap()["digest"].clone();
            api(&project, undo).unwrap();
            assert_eq!(fs::read(&path).unwrap(), expected);
        }
        assert!(!root.join("file.imported").exists());
    }
}

fn shared_fields_edit(session: &Project, canvas: &Value) -> Value {
    assert_eq!(canvas["shared_fields"], true);
    let target = &canvas["tools"]["file.py:create_activity"]["target"];
    let opened = api(session, json!({"op":"open","target":target})).unwrap();
    let mut edit = change(canvas);
    edit["shared_fields"] = json!([
        {"target":target,"revision":opened["revision"],"name":"activity.title","control":"text","values":{"label":"Task","rows":4}},
        {"target":target,"revision":opened["revision"],"name":"activity.author","control":"text","values":{"hint":"Team name"}}
    ]);
    edit
}

#[test]
fn shared_fields_group_review_inverse_and_redo_restore_exact_bytes() {
    for file in [false, true] {
        for existing in [false, true] {
            let (_temp, root) = project();
            let companion = root.join("file.hug.toml");
            let layout = root.join("hug.layout.toml");
            let original =
                format!("# keep\n{COMPANION}\n[export_activity]\ntitle = 'sibling-canary'\n")
                    .replace('\n', "\r\n");
            if existing {
                fs::write(&companion, &original).unwrap();
            } else {
                fs::remove_file(&companion).unwrap();
            }
            let session = open(&root, file);
            let mut edit = shared_fields_edit(&session, &canvas(&session));
            let review = api(&session, edit.clone()).unwrap();
            let diff = review["diff"].as_str().unwrap();
            assert!(
                diff.contains("file.hug.toml")
                    && diff.contains("hug.layout.toml")
                    && !diff.contains("sibling-canary"),
                "{diff}"
            );
            assert_eq!(review["shared_fields"], true);
            let fields =
                &review["adaptive"]["visual"]["tools"]["file.py:create_activity"]["fields"];
            assert_eq!(fields[0]["label"], "Task");
            assert_eq!(fields[0]["rows"], 4);
            assert_eq!(fields[1]["hint"], "Team name");
            assert!(!layout.exists());
            edit["digest"] = review["digest"].clone();
            assert_eq!(api(&session, edit).unwrap()["saved"], true);
            let saved = fs::read_to_string(&companion).unwrap();
            let saved_layout = fs::read(&layout).unwrap();
            if existing {
                assert!(saved.starts_with("# keep\r\n[create_activity]\r\ntitle = \"Record an activity\"\r\nbutton = \"Add\"\r\n"));
                assert!(saved.ends_with("[export_activity]\r\ntitle = 'sibling-canary'\r\n"));
                assert!(!saved.contains("Use a short title"));
            }
            for expected in ["redo", "undo"] {
                let check = api(&session, json!({"op":"adaptive_undo"})).unwrap();
                assert_eq!(check["shared_fields"], true);
                assert!(!check["diff"].as_str().unwrap().contains("sibling-canary"));
                let response = api(
                    &session,
                    json!({"op":"adaptive_undo","digest":check["digest"]}),
                )
                .unwrap();
                assert_eq!(response["history"], expected);
                if expected == "redo" {
                    assert!(!layout.exists());
                    assert_eq!(
                        fs::read_to_string(&companion).ok(),
                        existing.then(|| original.clone())
                    );
                } else {
                    assert_eq!(fs::read_to_string(&companion).unwrap(), saved);
                    assert_eq!(fs::read(&layout).unwrap(), saved_layout);
                }
            }
            assert_eq!(fs::read_to_string(root.join("file.py")).unwrap(), SOURCE);
            assert!(!root.join("file.imported").exists());
        }
    }
}

#[test]
fn shared_fields_reject_invalid_and_stale_patches() {
    let (_temp, root) = project();
    let session = open(&root, false);
    let view = canvas(&session);
    let request = shared_fields_edit(&session, &view);
    for (key, value) in [
        ("name", json!("activity._internal")),
        ("name", json!("activity.author")),
        ("revision", json!("old")),
        ("control", json!("number")),
        ("values", json!({"rows":1})),
        ("values", json!({"button":"Write"})),
        ("target", json!(999)),
    ] {
        let mut bad = request.clone();
        bad["shared_fields"][0][key] = value;
        assert!(api(&session, bad).is_err(), "{key}");
    }
    let mut hidden = request.clone();
    hidden["organization"]["hidden"] = json!(["file.py:create_activity"]);
    assert!(api(&session, hidden).is_err());
    let mut approved = save(&session, &request);
    approved["shared_fields"][0]["values"]["label"] = json!("Not reviewed");
    assert!(api(&session, approved).is_err());
    let approved = save(&session, &request);
    fs::write(root.join("file.hug.toml"), "# external").unwrap();
    assert!(api(&session, approved).is_err());
    assert!(!root.join("hug.layout.toml").exists());
    assert_eq!(
        fs::read_to_string(root.join("file.hug.toml")).unwrap(),
        "# external"
    );
}

#[test]
fn shared_fields_only_does_not_create_layout_and_pins_absence_for_inverse() {
    let (_temp, root) = project();
    let session = open(&root, false);
    let view = canvas(&session);
    let mut request = shared_fields_edit(&session, &view);
    request["organization"] = view["organization"].clone();
    request["visual"] = view["design"].clone();
    request["shared_fields"][0]["values"] = json!({});
    let save = save(&session, &request);
    assert_eq!(api(&session, save).unwrap()["saved"], true);
    let layout = root.join("hug.layout.toml");
    assert!(!layout.exists());
    let companion = root.join("file.hug.toml");
    let revised = fs::read_to_string(&companion).unwrap();
    assert!(!revised.contains("activity.title"));
    assert!(revised.contains("activity.author"));
    let check = api(&session, json!({"op":"adaptive_undo"})).unwrap();
    assert_eq!(check["scope"], "file.py");
    assert_eq!(check["layout_changed"], false);
    fs::write(layout, "# unrelated").unwrap();
    assert!(api(
        &session,
        json!({"op":"adaptive_undo","digest":check["digest"]})
    )
    .is_err());
    assert_eq!(fs::read_to_string(companion).unwrap(), revised);
}

#[test]
fn shared_fields_omit_comment_text_even_on_changed_lines_in_both_directions() {
    let (_temp, root) = project();
    let companion = root.join("file.hug.toml");
    let original = COMPANION
        .replace(
            "\"What happened?\"",
            "\"Issue #42 {work}\" # private-canary",
        )
        .replace('\n', "\r\n");
    fs::write(&companion, &original).unwrap();
    let session = open(&root, false);
    let mut request = shared_fields_edit(&session, &canvas(&session));
    for step in 0..3 {
        let reply = api(&session, request.clone()).unwrap();
        assert_eq!(reply["scope"], "file.py");
        assert_eq!(reply["layout_changed"], true);
        assert_eq!(reply["shared_fields"], true);
        let diff = reply["diff"].as_str().unwrap();
        assert!(diff.contains("Issue #42 {work}") && diff.contains("Task"));
        assert_eq!(diff.matches("# [comment 1]").count(), 2);
        assert!(!reply.to_string().contains("private-canary"));
        request["digest"] = reply["digest"].clone();
        api(&session, request).unwrap();
        let disk = fs::read_to_string(&companion).unwrap();
        if step == 1 {
            assert_eq!(disk, original);
        } else {
            assert!(disk.contains("\"Task\" # private-canary\r\n"));
        }
        request = json!({"op":"adaptive_undo"});
    }
}

#[test]
fn shared_fields_decline_inline_tables_with_neighbor_values() {
    let (_temp, root) = project();
    let companion = root.join("file.hug.toml");
    let original = "[create_activity]\nfields = { \"activity.title\" = { label = 'Title', hint = 'Note' }, \"activity.author\" = { label = 'Neighbor' } }\n";
    fs::write(&companion, original).unwrap();
    let session = open(&root, true);
    let mut request = shared_fields_edit(&session, &canvas(&session));
    request["shared_fields"].as_array_mut().unwrap().truncate(1);
    let error = api(&session, request).unwrap_err();
    assert!(
        error.contains("separate TOML sections") && !error.contains("Neighbor"),
        "{error}"
    );
    assert_eq!(fs::read_to_string(companion).unwrap(), original);
    assert!(!root.join("hug.layout.toml").exists());
}

#[test]
fn label_review_consent_stale_refusal_and_exact_inverse() {
    let (_dir, root) = project();
    let path = root.join("file.py");
    let source = r#"import hug
from typing import Annotated
from dataclasses import dataclass

@dataclass
class Activity:
    title:str
    nickname:str

db=hug.store.sqlite('not-opened.db')
items=db.collection('things',Activity)
ActivityID=Annotated[int,hug.Reference(items,label='title')] # unrelated-canary

@dataclass
class Event:
    activity:ActivityID

def record(activity:ActivityID):
    return activity
"#
    .replace('\n', "\r\n");
    fs::remove_file(root.join("file.hug.toml")).unwrap();
    fs::write(&path, &source).unwrap();
    let project = open(&root, true);
    let view = canvas(&project);
    let request = json!({"op":"reference_label","scope":"file.py","visual_revision":view["revision"],"record":"Event","field":"activity","label":"nickname"});
    let review = api(&project, request.clone()).unwrap();
    assert_eq!(review["label_change"], true);
    assert!(!review.to_string().contains("canary"));
    assert!(review["review"].to_string().contains("record(activity)"));
    let mut save = request.clone();
    save["digest"] = review["digest"].clone();
    assert!(api(&project, save.clone()).is_err());
    save["acknowledged"] = json!(true);
    fs::write(&path, format!("{source}# outside")).unwrap();
    assert!(api(&project, save.clone()).is_err());
    fs::write(&path, &source).unwrap();
    assert!(api(&project, save.clone()).is_err());
    save["digest"] = api(&project, request).unwrap()["digest"].clone();
    api(&project, save).unwrap();
    let changed = source.replace("'title'", "'nickname'");
    assert_eq!(fs::read_to_string(&path).unwrap(), changed);
    for expected in [source, changed] {
        let review = api(&project, json!({"op":"adaptive_undo"})).unwrap();
        assert_eq!(review["label_change"], true);
        assert!(!review.to_string().contains("canary"));
        api(
            &project,
            json!({"op":"adaptive_undo","digest":review["digest"],"acknowledged":true}),
        )
        .unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), expected);
    }
    assert!(!root.join("not-opened.db").exists());
}

#[test]
fn drawing_a_reference_rechecks_project_membership_and_shows_only_the_annotation() {
    let (_tmp, root) = project();
    let path = root.join("file.py");
    fs::remove_file(root.join("file.hug.toml")).unwrap();
    let source = r#"from dataclasses import dataclass
from typing import Annotated
import hug

@dataclass
class Activity:
    title: str
    archived: bool = False

db = hug.store.sqlite("draft.sqlite3")
activities = db.collection("activities", Activity)
ActivityID = Annotated[int, hug.Reference(activities, label='title', archived="archived")]

@dataclass
class Draft:
    activity: int  # Keep this comment.

def choose(draft: Draft) -> int:
    return draft.activity
"#
    .replace('\n', "\r\n");
    fs::write(&path, &source).unwrap();
    let layout = root.join("hug.layout.toml");
    fs::write(&layout, "").unwrap();
    assert!(canvas(&open(&root, true)).get("reference_links").is_none());
    fs::remove_file(layout).unwrap();
    let project = open(&root, true);
    let view = canvas(&project);
    assert_eq!(view["reference_links"][0]["alias"], "ActivityID", "{view}");
    let request = json!({"op":"reference_link","scope":"file.py","visual_revision":view["revision"],"record":"Draft","field":"activity","alias":"ActivityID"});
    let review = api(&project, request.clone()).unwrap();
    assert_eq!(review["link_change"], true);
    assert!(review["diff"]
        .as_str()
        .unwrap()
        .contains("- int\n+ ActivityID"));
    assert!(!review.to_string().contains("Keep this comment"));
    let mut save = request.clone();
    save["digest"] = review["digest"].clone();
    save["acknowledged"] = json!(true);
    let other = root.join("other.py");
    fs::write(&other, "from file import Draft").unwrap();
    assert!(api(&project, save.clone()).is_err());
    fs::remove_file(&other).unwrap();
    assert!(api(&project, save.clone()).is_err());
    save["digest"] = api(&project, request).unwrap()["digest"].clone();
    api(&project, save).unwrap();
    let changed = source.replace("activity: int", "activity: ActivityID");
    assert_eq!(fs::read_to_string(&path).unwrap(), changed);
    for expected in [source, changed] {
        let review = api(&project, json!({"op":"adaptive_undo"})).unwrap();
        assert_eq!(review["link_change"], true);
        api(
            &project,
            json!({"op":"adaptive_undo","digest":review["digest"],"acknowledged":true}),
        )
        .unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), expected);
    }
    assert!(!root.join("draft.sqlite3").exists());
}
