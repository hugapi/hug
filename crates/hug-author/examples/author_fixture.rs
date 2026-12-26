//! Propose the files used by tests/test_generated_app.py. The caller owns saving.
use hug_author::stubs::{generate_typed, Field, Kind};
use hug_author::{
    attach_page, change_route, plan, plan_inspected_library, plan_library, Component, Intent,
    LibraryForm, Target, Workspace,
};
use hug_source::library::{browse, browse_for};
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

fn library_page(action: &str, binding: &str, button: &str) -> Intent {
    Intent::CreatePage {
        path: "app.py".into(),
        name: "home".into(),
        route: "/".into(),
        root: Component::Form {
            target: Target {
                path: "app.py".into(),
                name: action.into(),
            },
            binding: binding.into(),
            button: Some(button.into()),
            clear_on_success: vec![],
            focus_on_success: None,
        },
    }
}

fn library() -> Result<Workspace, String> {
    let root = std::env::current_dir().map_err(|e| e.to_string())?;
    let files: Workspace = serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let catalog = browse(&root, "parcel_rates")?;
    let selection = LibraryForm {
        catalog: &catalog,
        kind: "project",
        function: "estimate",
        action: "quote",
        types: &[("weight".into(), "int".into())].into(),
    };
    let page = library_page("quote", "parcel", "Estimate postage");
    let proposal = plan_library(&files, &page, &selection, None).map_err(|e| e.join("\n"))?;
    if !proposal
        .review
        .iter()
        .any(|line| line.contains("parcel_rates.cost.postage"))
    {
        return Err("Missing the defining function in the review.".into());
    }
    Ok(proposal.files)
}

fn inspected() -> Result<Workspace, String> {
    let root = std::env::args_os()
        .nth(2)
        .ok_or("Supply the math extension directory.")?;
    let catalog = browse_for(std::path::Path::new(&root), "math.sqrt")?;
    let receipt = io::read_to_string(io::stdin()).map_err(|e| e.to_string())?;
    let form = LibraryForm {
        catalog: &catalog,
        kind: "stdlib",
        function: "sqrt",
        action: "square_root",
        types: &[("x".into(), "float".into())].into(),
    };
    let page = library_page("square_root", "calculator", "Square root");
    let proposal =
        plan_inspected_library(&Workspace::new(), &page, &form, receipt.as_bytes(), None)
            .map_err(|e| e.join("\n"))?;
    if proposal.pages[0].root.library_target.as_deref() != Some("math.sqrt")
        || !proposal
            .review
            .join(" ")
            .contains("x (positional only, required)")
    {
        return Err("Missing the inspected target or input binding in the review.".into());
    }
    Ok(proposal.files)
}

fn propose() -> Result<Workspace, String> {
    let (mut workspace, root) = match std::env::args().nth(1).as_deref() {
        Some(mode @ ("attach" | "move")) => {
            let files: Workspace =
                serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
            let proposal = if mode == "move" {
                change_route(&files, "app.py", "archive", "/history")
            } else {
                let archive = Intent::CreatePage {
                    path: "app.py".into(),
                    name: "archive".into(),
                    route: "/archive".into(),
                    root: Component::Table {
                        target: Target {
                            path: "board.py".into(),
                            name: "recent_posts".into(),
                        },
                        columns: vec!["created".into(), "text".into()],
                        page_size: 10,
                        refresh_on: None,
                        refresh_every: None,
                    },
                };
                attach_page(&files, &archive)
            };
            return proposal
                .map(|p| p.files)
                .map_err(|errors| errors.join("\n"));
        }
        Some("existing") => {
            let source = io::read_to_string(io::stdin()).map_err(|e|e.to_string())?;
            let files=Workspace::from([("file.py".into(),source)]);
            let batch=hug_author::propose(&files,"app.py","home","/",&[Target {path:"file.py".into(), name:"calculate_shipping".into()}]).map_err(|e|e.join("\n"))?;
            let intent=batch.intent.ok_or("Expected a usable calculator.")?;
            return plan(&files,&intent).map(|p|p.files).map_err(|e|e.join("\n"));
        }
        Some("library") => return library(),
        Some("inspected") => return inspected(),
        Some("board") => board()?,
        Some("shipping") => shipping()?,
        _ => return Err(
            "Select existing (file.py on stdin), board (board.py on stdin), shipping, library, inspected (math directory and receipt on stdin), attach or move (workspace JSON on stdin)."
                .into(),
        ),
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
    Ok(files)
}

fn main() -> Result<(), String> {
    serde_json::to_writer(io::stdout(), &propose()?).map_err(|e| e.to_string())
}
