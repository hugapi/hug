//! Optional desktop handoff for an already listening loopback server.
#![forbid(unsafe_code)]

use std::{
    env,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    thread,
};

#[cfg(windows)]
fn launcher() -> Option<PathBuf> {
    use std::path::{Component, Prefix};
    let root = PathBuf::from(env::var_os("SystemRoot")?);
    match root.components().next()? {
        Component::Prefix(prefix)
            if matches!(prefix.kind(), Prefix::Disk(_)) && root.is_absolute() =>
        {
            Some(root.join("explorer.exe"))
        }
        _ => None,
    }
}

#[cfg(not(windows))]
fn launcher() -> Option<PathBuf> {
    #[cfg(target_os = "macos")]
    let paths = ["/usr/bin/open"];
    #[cfg(not(target_os = "macos"))]
    let paths = ["/usr/bin/xdg-open", "/run/current-system/sw/bin/xdg-open"];
    paths.into_iter().map(PathBuf::from).find(|p| p.is_file())
}

// Retain the desktop session, not the project's PATH, BROWSER, interpreter
// settings, shell startup hooks or arbitrary application credentials.
fn command(program: &Path, port: u16) -> Option<Command> {
    if !program.is_absolute() {
        return None;
    }
    let directory = program.parent()?;
    let mut child = Command::new(program);
    child
        .arg(format!("http://127.0.0.1:{port}/"))
        .current_dir(directory)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .env_clear();
    #[cfg(windows)]
    let session = [
        "SystemRoot",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "TEMP",
        "TMP",
    ];
    #[cfg(not(windows))]
    let session = [
        "HOME",
        "USER",
        "LANG",
        "LC_ALL",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XAUTHORITY",
        "XDG_RUNTIME_DIR",
        "XDG_CURRENT_DESKTOP",
        "XDG_SESSION_TYPE",
        "DBUS_SESSION_BUS_ADDRESS",
    ];
    for key in session {
        if let Some(value) = env::var_os(key) {
            child.env(key, value);
        }
    }
    #[cfg(windows)]
    child.env(
        "PATH",
        env::join_paths([directory.join("System32"), directory.to_owned()]).ok()?,
    );
    #[cfg(not(windows))]
    child.env("PATH", "/usr/bin:/bin:/run/current-system/sw/bin");
    Some(child)
}

fn launch(program: Option<&Path>, port: u16) -> bool {
    program
        .and_then(|path| command(path, port))
        .is_some_and(|mut child| child.status().is_ok_and(|status| status.success()))
}

/// Call only after printing the URL. A missing or slow desktop helper must
/// never delay serving, shut down the listener or hold up its shutdown.
pub fn open_local(port: u16) {
    let manual = move || eprintln!("Open http://127.0.0.1:{port}/ in a browser.");
    if thread::Builder::new()
        .spawn(move || {
            if !launch(launcher().as_deref(), port) {
                manual();
            }
        })
        .is_err()
    {
        manual();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn missing_and_relative_launchers_leave_the_url_for_manual_use() {
        assert!(!launch(None, 8080));
        assert!(command(Path::new("xdg-open"), 8080).is_none());
        assert!(command(Path::new("explorer.exe"), 8080).is_none());
        let missing = env::current_exe().unwrap().join("missing");
        assert!(!launch(Some(&missing), 8080));
    }

    #[test]
    fn one_loopback_argument_in_a_system_directory_with_a_limited_environment() {
        // Only inspect the command. Never start a real browser during tests.
        let program = launcher().unwrap_or_else(|| env::current_exe().unwrap());
        let child = command(&program, 54321).unwrap();
        assert_eq!(child.get_program(), program);
        assert_eq!(child.get_current_dir(), program.parent());
        assert!(child.get_args().eq(["http://127.0.0.1:54321/"]));
        for (key, value) in child.get_envs() {
            assert!(!matches!(
                key.to_str().unwrap(),
                "BROWSER" | "PYTHONPATH" | "HUG_PYTHON" | "ENV" | "BASH_ENV"
            ));
            if key == "PATH" {
                assert!(env::split_paths(value.unwrap()).all(|p| p.is_absolute()));
            }
        }
    }
}
