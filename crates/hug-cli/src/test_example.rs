//! Select one reviewed example before starting the trusted worker.
use crate::{command, interpreter};
use hug_source::{read_examples, resolve, Example, ExampleExpectation, Symbol};
use std::io::{Read, Write};
use std::process::Stdio;

fn select(
    target: &str,
    mut args: impl Iterator<Item = String>,
) -> Result<(Symbol, Example), String> {
    let selector = args
        .next()
        .filter(|s| !s.trim().is_empty() && args.next().is_none())
        .ok_or("Supply one exact name or id after --example.")?;
    let root = std::env::current_dir()
        .and_then(|p| p.canonicalize())
        .map_err(|e| e.to_string())?;
    let target = resolve(&root, target)?;
    if !target.example_eligible || !target.authored_surfaces.is_empty() {
        return Err(
            "Choose an unregistered public function with nonsensitive scalar inputs.".into(),
        );
    }
    let catalog = read_examples(&target)?;
    if !catalog.issues.is_empty() {
        return Err(
            "Repair example declarations first. Check hug inspect TARGET --examples.".into(),
        );
    }
    let mut matches = catalog
        .cases
        .into_iter()
        .filter(|c| c.id == selector || c.example.name.as_ref() == Some(&selector));
    let selected = matches
        .next()
        .filter(|_| matches.next().is_none())
        .ok_or("Choose one exact example name or id. Check hug inspect TARGET --examples.")?;
    Ok((target, selected.example))
}

pub fn serve(target: &str, args: impl Iterator<Item = String>) -> Result<u8, String> {
    let (target, selected) = select(target, args)?;
    if matches!(selected.expectation, ExampleExpectation::Raises(_)) {
        return Err("Choose request inputs without an expected exception.".into());
    }
    let inputs =
        serde_json::to_string(&selected.inputs).map_err(|_| "Cannot encode this example.")?;
    if inputs.len() > 8192 {
        return Err("Choose a request example of at most 8 KiB.".into());
    }
    let mut cmd = command(
        &interpreter()?,
        "serve",
        &target.path,
        &target.name,
        target.script.as_ref(),
    )?;
    cmd.env("HUG_INTERNAL_EXAMPLES", inputs);
    crate::launch(cmd, std::iter::empty())
}

pub fn run(target: &str, args: impl Iterator<Item = String>) -> Result<u8, String> {
    let (target, selected) = select(target, args)?;
    if matches!(selected.expectation, ExampleExpectation::Unspecified) {
        return Err("Input-only example. Declare an independent return value or expected exception before testing.".into());
    }
    let fields: Vec<_> = target
        .fields
        .iter()
        .map(|f| (&f.name, f.binding, f.required))
        .collect();
    let body = serde_json::to_vec(&(fields, &selected.inputs, &selected.expectation))
        .map_err(|_| "Cannot encode this example.")?;
    // No values on the command line. Suppress output from imports, handlers and cleanup.
    let mut child = command(
        &interpreter()?,
        "example",
        &target.path,
        &target.name,
        target.script.as_ref(),
    )?
    .stdin(Stdio::piped())
    .stdout(Stdio::piped())
    .stderr(Stdio::null())
    .spawn()
    .map_err(|e| format!("Cannot start example worker: {e}. Check HUG_PYTHON."))?;
    let sent = child
        .stdin
        .take()
        .is_some_and(|mut pipe| pipe.write_all(&body).is_ok());
    // Accept only a complete, bounded receipt and a clean worker exit.
    let mut reply = Vec::new();
    let received = child
        .stdout
        .take()
        .is_some_and(|pipe| pipe.take(5).read_to_end(&mut reply).is_ok());
    let status = child
        .wait()
        .map_err(|_| "Cannot wait for example worker.")?;
    match (sent && received && status.success(), reply.as_slice()) {
        (true, b"PASS") => {
            println!("Example: PASS");
            Ok(0)
        }
        (true, b"FAIL") => {
            eprintln!("Example: FAIL. Check the selected assertion against the function.");
            Ok(1)
        }
        _ => Err(concat!(
            "Cannot verify the selected example. Check the interpreter, imports, ",
            "signature and registrations with hug check --runtime FILE.py."
        )
        .into()),
    }
}
