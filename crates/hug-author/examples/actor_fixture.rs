//! Generate one protected page using only the workspace supplied on stdin.
use hug_author::{attach_with_actor, plan_with_actor, Component, Intent, Target, Workspace};
use std::io;

fn main() -> Result<(), String> {
    let files: Workspace = serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let actor = Target {
        path: "auth.py".into(),
        name: "identify".into(),
    };
    let page = Intent::CreatePage {
        path: "app.py".into(),
        name: "home".into(),
        route: "/".into(),
        root: Component::Form {
            target: Target {
                path: "tasks.py".into(),
                name: "save".into(),
            },
            binding: "editor".into(),
            button: Some("Save task".into()),
            clear_on_success: vec![],
            focus_on_success: None,
        },
    };
    let draft = match std::env::args().nth(1).as_deref() {
        Some("new") => plan_with_actor(&files, &page, &actor),
        Some("attach") => attach_with_actor(&files, &page, &actor),
        _ => return Err("Select new or attach, with workspace JSON on stdin.".into()),
    }
    .map_err(|errors| errors.join("\n"))?;
    serde_json::to_writer(io::stdout(), &draft.files).map_err(|e| e.to_string())
}
