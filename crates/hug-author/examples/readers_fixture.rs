//! Ask Hug for a guarded page with one writer and two shared readers.
use hug_author::{plan_with_actor, Component, Intent, Target, Workspace};
use std::io;

fn task(name: &str) -> Target {
    Target {
        path: "tasks.py".into(),
        name: name.into(),
    }
}

fn table(name: &str) -> Component {
    Component::Table {
        target: task(name),
        columns: vec!["text".into()],
        page_size: 1,
        refresh_on: Some("editor".into()),
        refresh_every: None,
    }
}

fn main() -> Result<(), String> {
    let files: Workspace = serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let provider = Target {
        path: "auth.py".into(),
        name: "identify".into(),
    };
    let editor = Component::Form {
        target: task("save"),
        binding: "editor".into(),
        button: Some("Save task".into()),
        clear_on_success: vec!["text".into()],
        focus_on_success: None,
    };
    let page = Intent::CreatePage {
        path: "app.py".into(),
        name: "home".into(),
        route: "/".into(),
        root: Component::Column {
            children: vec![editor, table("open_tasks"), table("recent_tasks")],
        },
    };
    let draft = plan_with_actor(&files, &page, &provider).map_err(|errors| errors.join("\n"))?;
    serde_json::to_writer(io::stdout(), &draft.files).map_err(|e| e.to_string())
}
