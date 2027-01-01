//! launcher PLAN.json PYTHON SCRIPT WORD...
//! Help, version and mistakes end here. Valid words start PYTHON SCRIPT, which
//! parses again, so a wrong launcher cannot change what runs.
#[allow(dead_code)]
#[path = "../../native/src/command.rs"]
mod command;
#[path = "../../native/src/help.rs"]
mod help;

use command::{Command, Outcome};
use std::os::unix::process::CommandExt;

fn main() {
    let words: Vec<_> = std::env::args_os().skip(1).collect();
    let plan = std::fs::read(&words[0]).expect("a saved plan");
    let command = Command::load(&plan).expect("a readable plan");
    let text: Option<Vec<String>> = words[3..]
        .iter()
        .map(|word| word.to_str().map(Into::into))
        .collect();
    let columns = std::env::var("COLUMNS")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(80);
    match text.map(|text| command.parse(text)) {
        Some(Ok(Outcome::Help)) => println!("{}", help::render(&command, "isort", columns)),
        Some(Ok(Outcome::Version)) => println!("{}", command.version.unwrap_or_default()),
        // Exact wording of a mistake needs Python's repr, so this one is rough.
        Some(Err(problem)) => {
            let width = help::page_width(columns);
            eprintln!("{}", help::usage(&command, "isort", width));
            eprintln!("isort: error: {problem:?}");
            std::process::exit(2);
        }
        _ => {
            let error = std::process::Command::new(&words[1])
                .args(&words[2..])
                .exec();
            panic!("{error}");
        }
    }
}
