//! Apply two reviewed edits to the board source supplied on stdin.
use hug_author::{set_form_success, set_table_options, Workspace};
use std::io;

fn main() -> Result<(), String> {
    let files: Workspace = serde_json::from_reader(io::stdin()).map_err(|e| e.to_string())?;
    let form = set_form_success(
        &files,
        "board.py",
        "home",
        &[1],
        &["email".into(), "text".into()],
        Some("email"),
        None,
    )
    .map_err(|errors| errors.join("\n"))?;
    let table = set_table_options(
        &form.files,
        "board.py",
        "home",
        &[2],
        &["text".into(), "created".into()],
        1,
        None,
        None,
    )
    .map_err(|errors| errors.join("\n"))?;
    serde_json::to_writer(io::stdout(), &table.files).map_err(|e| e.to_string())
}
