//! Hand public source identities to a separately installed GuiBuilder.
use crate::{help, interpreter, source};
use std::{env, process::Command};

pub fn run(args: impl Iterator<Item = String>) -> Result<u8, String> {
    let mut target = None;
    let mut no_open = false;
    for arg in args {
        match arg.as_str() {
            "--help" | "-h" => {
                println!("{}", help::command("design"));
                return Ok(0);
            }
            "--no-open" if !no_open => no_open = true,
            s if !s.starts_with('-') && target.is_none() => target = Some(arg),
            _ => return Err(help::command("design").into()),
        }
    }
    let root = env::current_dir().map_err(|e| e.to_string())?;
    let function = match target.as_deref() {
        None | Some(".") => None,
        Some(name) => Some(source::resolve(&root, name)?),
    };
    let hug = env::current_exe().map_err(|e| e.to_string())?;
    let python = interpreter()?;
    let cannot_run = |e| format!("Cannot run {}: {e}. Check HUG_PYTHON.", python.display());

    // Probe a top-level module without importing it. Never mistake a failure
    // inside GuiBuilder (or one of its dependencies) for a missing editor.
    let probe = Command::new(&python)
        .args([
            "-I",
            "-c",
            "from importlib.util import find_spec; raise SystemExit(0 if find_spec('hug_designer') else 2)",
        ])
        .status()
        .map_err(cannot_run)?;
    if probe.code() == Some(2) {
        return Err(format!(
            "GuiBuilder is optional. Install it separately in the environment for {} \
             or set HUG_PYTHON to an interpreter with the hug_designer module. \
             For a read-only preview, try hug ui --preview TARGET.",
            python.display()
        ));
    }
    if !probe.success() {
        return Err(format!(
            "Could not check for GuiBuilder with {}. Check HUG_PYTHON.",
            python.display()
        ));
    }

    let mut command = Command::new(&python);
    command.args(["-I", "-m", "hug_designer"]);
    if let Some(symbol) = function {
        command
            .arg("--source")
            .arg(symbol.path)
            .arg("--function")
            .arg(symbol.name);
    } else {
        command.arg("--project").arg(root);
    }
    command.arg("--hug").arg(hug);
    if no_open {
        command.arg("--no-open");
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        Err(cannot_run(command.exec()))
    }
    #[cfg(not(unix))]
    Ok(command.status().map_err(cannot_run)?.code().unwrap_or(1) as u8)
}
