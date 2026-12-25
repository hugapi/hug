//! Exercise the editor API over stdin in the installed-worker tests.
use hug_author::{
    attach_page, duplicate_page, page_references, remove_page, rename_page, Component, Intent,
    Target, Workspace,
};
use std::io;

fn repeated() -> Intent {
    let target = |name: &str| Target {
        path: "board.py".into(),
        name: name.into(),
    };
    let form = |name: &str| Component::Form {
        target: target("create_post"),
        binding: name.into(),
        button: Some(format!("Share {name}")),
        clear_on_success: vec!["text".into()],
        focus_on_success: Some("text".into()),
    };
    let table = Component::Table {
        target: target("recent_posts"),
        columns: vec!["text".into()],
        page_size: 20,
        refresh_on: Some("upper".into()),
        refresh_every: None,
    };
    Intent::CreatePage {
        path: "app.py".into(),
        name: "repeated".into(),
        route: "/repeated".into(),
        root: Component::Column {
            children: vec![form("upper"), table, form("lower")],
        },
    }
}

fn main() -> Result<(), String> {
    let files: Workspace = serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let proposal = match std::env::args().nth(1).as_deref() {
        Some("repeated") => attach_page(&files, &repeated()),
        Some("copy") => duplicate_page(&files, "app.py", "compose", "second", "/copy"),
        Some("rename") => rename_page(&files, "app.py", "second", "alternate"),
        Some("remove") => remove_page(&files, "app.py", "compose"),
        Some("references") => {
            let locations =
                page_references(&files, "app.py", "second").map_err(|e| e.join("\n"))?;
            return serde_json::to_writer(io::stdout(), &locations).map_err(|e| e.to_string());
        }
        _ => return Err("Select copy, rename, remove, repeated or references.".into()),
    }
    .map_err(|e| e.join("\n"))?;
    serde_json::to_writer(io::stdout(), &proposal.files).map_err(|e| e.to_string())
}
