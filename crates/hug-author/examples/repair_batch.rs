//! Read two snapshots and the caller's selections. A refused batch emits no files.
use hug_author::{repair_fields, FieldRepair, Workspace};
use std::io;

fn main() -> Result<(), String> {
    let (before, after, choices): (Workspace, Workspace, Vec<FieldRepair>) =
        serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let proposal = repair_fields(&before, &after, &choices).map_err(|errors| errors.join("\n"))?;
    serde_json::to_writer(
        io::stdout(),
        &serde_json::json!({"files": proposal.files, "review": proposal.review}),
    )
    .map_err(|e| e.to_string())
}
