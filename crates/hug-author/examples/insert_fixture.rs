//! Propose one insertion into a saved workspace. Only the caller saves files.
use hug_author::{insert_component, Component, Target, Workspace};
use std::io;

fn target(module: &str, name: &str) -> Target {
    Target {
        path: format!("{module}.py"),
        name: name.into(),
    }
}

fn form(target: Target, binding: &str) -> Component {
    Component::Form {
        target,
        binding: binding.into(),
        button: None,
        clear_on_success: vec![],
        focus_on_success: None,
    }
}

fn main() -> Result<(), String> {
    let files: Workspace = serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let actor = target("auth", "identify");
    let (page, index, component, provider) = match std::env::args().nth(1).as_deref() {
        Some("shipping") => (
            "quotes",
            1,
            form(target("shipping", "calculate_shipping"), "calculator"),
            None,
        ),
        Some("save") => (
            "home",
            1,
            form(target("tasks", "save"), "editor"),
            Some(&actor),
        ),
        Some("repeat") => (
            "home",
            2,
            form(target("tasks", "save"), "another"),
            Some(&actor),
        ),
        Some("mine") => (
            "home",
            2,
            Component::Table {
                target: target("tasks", "mine"),
                columns: vec!["text".into()],
                page_size: 10,
                refresh_on: Some("editor".into()),
                refresh_every: None,
            },
            Some(&actor),
        ),
        _ => {
            return Err(
                "Select shipping, save, repeat or mine. Supply the workspace JSON on stdin.".into(),
            )
        }
    };
    let plan = insert_component(&files, "app.py", page, &[], index, &component, provider)
        .map_err(|errors| errors.join("\n"))?;
    serde_json::to_writer(io::stdout(), &plan.files).map_err(|e| e.to_string())
}
