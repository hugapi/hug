//! Copy the saved library desk and its internal success link without imports.
use hug_author::{copy_component, Target, Workspace};
use std::io;

fn main() -> Result<(), String> {
    let files: Workspace = serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let actor = Target {
        path: "auth.py".into(),
        name: "identify".into(),
    };
    let proposal = copy_component(&files, "app.py", "home", &[0], &[], 1, Some(&actor))
        .map_err(|errors| errors.join("\n"))?;
    serde_json::to_writer(io::stdout(), &proposal.files).map_err(|e| e.to_string())
}
