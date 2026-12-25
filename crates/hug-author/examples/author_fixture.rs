//! Propose the files used by tests/test_generated_app.py. The caller owns saving.
use hug_author::stubs::{generate_typed, Field, Kind};
use hug_author::{plan, Component, Intent, Target, Workspace};
use std::io;

fn board() -> Result<(Workspace, Component), String> {
    let source = io::read_to_string(io::stdin()).map_err(|e| e.to_string())?;
    let editor = Component::Form {
        target: Target {
            path: "board.py".into(),
            name: "create_post".into(),
        },
        binding: "editor".into(),
        button: Some("Publish message".into()),
        clear_on_success: vec!["text".into()],
        focus_on_success: Some("text".into()),
    };
    let posts = Component::Table {
        target: Target {
            path: "board.py".into(),
            name: "recent_posts".into(),
        },
        columns: vec!["created".into(), "text".into()],
        page_size: 10,
        refresh_on: Some("editor".into()),
        refresh_every: None,
    };
    Ok((
        Workspace::from([("board.py".into(), source)]),
        Component::Column {
            children: vec![
                Component::Heading {
                    text: "Generated board".into(),
                    level: 1,
                },
                editor,
                posts,
            ],
        },
    ))
}

fn shipping() -> Result<(Workspace, Component), String> {
    let fields = [
        Field {
            name: "weight".into(),
            kind: Kind::Float,
            nullable: false,
            default: None,
        },
        Field {
            name: "international".into(),
            kind: Kind::Boolean,
            nullable: false,
            default: Some(false.into()),
        },
    ];
    let draft = generate_typed("calculate_shipping", &fields, Kind::Float)?;
    let form = Component::Form {
        target: Target {
            path: "shipping.py".into(),
            name: "calculate_shipping".into(),
        },
        binding: "quote".into(),
        button: Some("Calculate shipping".into()),
        clear_on_success: vec![],
        focus_on_success: None,
    };
    Ok((
        Workspace::from([("shipping.py".into(), draft.source)]),
        form,
    ))
}

fn main() -> Result<(), String> {
    let (mut workspace, root) = match std::env::args().nth(1).as_deref() {
        Some("board") => board()?,
        Some("shipping") => shipping()?,
        _ => return Err("Select board (board.py on stdin) or shipping.".into()),
    };
    let page = Intent::CreatePage {
        path: "app.py".into(),
        name: "home".into(),
        route: "/".into(),
        root,
    };
    let mut files = plan(&workspace, &page)
        .map_err(|errors| errors.join("\n"))?
        .files;
    if let Some(draft) = workspace.remove("shipping.py") {
        files.insert("shipping.py".into(), draft);
    }
    serde_json::to_writer(io::stdout(), &files).map_err(|e| e.to_string())
}
