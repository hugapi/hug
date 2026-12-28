//! A dedicated terminal is the managed child. Neither shell fragments nor
//! terminal profiles, executables or environment entries come from the project.
use std::{
    path::Path,
    process::{Command, Stdio},
};
pub(super) const PAGE: &str = "Choose a saved public page with a fixed route for Terminal.";
pub(super) const FAILED: &str =
    "Could not run this page in a terminal. Check Konsole and the matching hug tui installation.";
const KONSOLE: &str = "/usr/bin/konsole";
pub(super) fn available() -> Result<(), String> {
    if !cfg!(target_os = "linux") || !Path::new(KONSOLE).is_file() {
        return Err("Terminal Run requires a local Linux desktop with Konsole.".into());
    }
    Ok(())
}

pub(super) fn command(hug: &Path, root: &Path) -> Result<Command, String> {
    available()?;
    let (hug, python) = super::installation(hug)?;
    let mut cmd = Command::new(KONSOLE);
    cmd.current_dir("/")
        .env_clear()
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    super::native::display(&mut cmd)?;
    // Keep the terminal separate from existing windows and use a direct
    // executable. Clear the terminal's environment before entering Python.
    cmd.args(["--separate", "--builtin-profile", "--workdir"])
        .arg(root)
        .args([
            "-e",
            "/usr/bin/env",
            "-i",
            "LANG=C.UTF-8",
            "TERM=xterm-256color",
        ])
        .arg(format!(
            "HUG_PYTHON={}",
            python.to_str().ok_or(super::INSTALL)?
        ))
        .arg(hug)
        .arg("tui");
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0);
    }
    Ok(cmd)
}
