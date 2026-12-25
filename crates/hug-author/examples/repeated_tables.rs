//! Generate two copies of a guarded form/table group for installed-worker tests.
//! See tests/test_generated_repeated_tables.py for the invocation.
use hug_author::{plan_with_actor, set_table_filters, Component, Intent, Target, Workspace};
use std::io;

fn task(name: &str) -> Target {
    Target {
        path: "tasks.py".into(),
        name: name.into(),
    }
}

fn group(binding: &str, page_size: u8) -> Component {
    Component::Column {
        children: vec![
            Component::Form {
                target: task("save"),
                binding: binding.into(),
                button: Some(format!("Save {binding}")),
                clear_on_success: vec!["text".into()],
                focus_on_success: None,
            },
            Component::Table {
                target: task("recent"),
                columns: vec!["text".into()],
                page_size,
                refresh_on: Some(binding.into()),
                refresh_every: None,
            },
        ],
    }
}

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
        // Distinct limits make each invocation of the shared reader observable.
        root: Component::Row {
            children: vec![group("first", 1), group("second", 2)],
        },
    };
    let mut draft = plan_with_actor(&files, &page, &actor).map_err(|errors| errors.join("\n"))?;
    if std::env::args().nth(1).as_deref() == Some("--filtered") {
        // Overlay the proposed file in memory so both edits see the actor,
        // the original reader and any prior selections. Never write the draft.
        let mut workspace = files;
        for group in 0..2 {
            workspace.extend(draft.files.clone());
            let edit = set_table_filters(
                &workspace,
                "app.py",
                "home",
                &[group, 1],
                &["category".into()],
                Some(&actor),
            )
            .map_err(|e| e.join("\n"))?;
            draft.files.extend(edit.files);
            draft.pages = edit.pages;
            draft.review.extend(edit.review);
        }
    }
    serde_json::to_writer(io::stdout(), &draft.files).map_err(|e| e.to_string())
}
