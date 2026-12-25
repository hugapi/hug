//! Return proposed files only. The caller supplies the workspace and saves reviewed edits.
use hug_author::{plan, repair_field, Component, Intent, Target, Workspace};
use std::io;

fn board() -> Intent {
    let target = |name: &str| Target {
        path: "board.py".into(),
        name: name.into(),
    };
    Intent::CreatePage {
        path: "app.py".into(),
        name: "home".into(),
        route: "/".into(),
        root: Component::Column {
            children: vec![
                Component::Form {
                    target: target("create_post"),
                    binding: "composer".into(),
                    button: Some("Publish".into()),
                    clear_on_success: vec!["text".into()],
                    focus_on_success: Some("text".into()),
                },
                Component::Table {
                    target: target("recent_posts"),
                    columns: vec!["created".into(), "text".into()],
                    page_size: 20,
                    refresh_on: Some("composer".into()),
                    refresh_every: None,
                },
            ],
        },
    }
}

fn main() -> Result<(), String> {
    let proposal = match std::env::args().nth(1).as_deref() {
        Some("draft") => {
            let files: Workspace =
                serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
            plan(&files, &board())
        }
        Some("repair") => {
            let [before, after]: [Workspace; 2] =
                serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
            repair_field(
                &before,
                &after,
                "app.py",
                "home",
                "composer",
                "text",
                "message_body",
            )
        }
        _ => return Err("Pass draft with a workspace or repair with a pair of workspaces.".into()),
    }
    .map_err(|errors| errors.join("\n"))?;
    serde_json::to_writer(io::stdout(), &proposal.files).map_err(|e| e.to_string())
}
