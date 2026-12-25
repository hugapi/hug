//! Propose one change to a saved workspace. Only the caller saves files.
use hug_author::{
    connect_with_actor, insert_component, remove_component, Component, Proposal, Target, Workspace,
};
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

fn propose(files: &Workspace) -> Result<Proposal, Vec<String>> {
    let actor = target("auth", "identify");
    let (page, index, component, provider) = match std::env::args().nth(1).as_deref() {
        Some("disconnect") => {
            return connect_with_actor(files, "app.py", "home", &[2], None, &actor)
        }
        Some("remove") => return remove_component(files, "app.py", "home", &[1], Some(&actor)),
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
            return Err(vec![
                "Select shipping, save, repeat, mine, disconnect or remove.".into(),
            ])
        }
    };
    insert_component(files, "app.py", page, &[], index, &component, provider)
}

fn main() -> Result<(), String> {
    let files: Workspace = serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let plan = propose(&files).map_err(|errors| errors.join("\n"))?;
    serde_json::to_writer(io::stdout(), &plan.files).map_err(|e| e.to_string())
}
