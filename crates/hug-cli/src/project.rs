//! Route directory launches before file and library selection.
use super::{catalog, interpreter, launch, reload, PROTOCOL_TAG};
use std::{path::Path, process::Command};

pub(super) fn dispatch(action: &str, words: &[String]) -> Option<Result<u8, String>> {
    if !matches!(
        action,
        "list" | "inspect" | "serve" | "dev" | "run" | "ui" | "web" | "tui" | "mcp" | "docs"
    ) {
        return None;
    }
    let mut args = words.iter();
    let target = loop {
        let word = args.next()?;
        match word.as_str() {
            "--depth" | "--exclude" | "--tool" => {
                args.next()?;
            }
            "--preview" | "--explicit" | "--json" | "--discovery" | "--no-open" | "--watch"
            | "--no-recursive" => {}
            s if s.starts_with('-') => return None,
            s => break Path::new(s),
        }
    };
    if !target.is_dir() || action == "docs" && !words.iter().any(|w| w == "--preview") {
        return None;
    }
    let options: Vec<_> = args.take_while(|s| s.starts_with('-')).collect();
    let watch = action == "dev" || action == "serve" && words.iter().any(|w| w == "--watch");
    let preview = words.iter().any(|w| w == "--preview")
        && (action != "run"
            || options.iter().any(|w| *w == "--preview")
            || words[0] == "--preview");
    Some((|| {
        let python = interpreter()?;
        let make = || {
            let mut cmd = if matches!(action, "inspect" | "list" | "docs") || preview {
                catalog(&python, "hug._project")
            } else {
                let mut cmd = Command::new(&python);
                cmd.args(["-I", "-B", "-m", "hug._project"]);
                cmd
            };
            cmd.env_remove("HUG_INTERNAL_PORT")
                .args([PROTOCOL_TAG, action])
                .args(words);
            Ok(cmd)
        };
        if watch && !preview {
            reload::supervise(&target.canonicalize().map_err(|e| e.to_string())?, make)
        } else {
            launch(make()?, std::iter::empty())
        }
    })())
}
