//! Optional desktop handoff for an already listening loopback server.
#![forbid(unsafe_code)]
pub mod completion;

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
fn command(program: &Path, url: &str) -> Option<Command> {
    if !program.is_absolute() {
        return None;
    }
    let directory = program.parent()?;
    let mut child = Command::new(program);
    child
        .arg(url)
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

fn launch(program: Option<&Path>, url: &str) -> bool {
    program
        .and_then(|path| command(path, url))
        .is_some_and(|mut child| child.status().is_ok_and(|status| status.success()))
}

/// Call only after printing the URL. A missing or slow desktop helper must
/// never delay serving, shut down the listener or hold up its shutdown.
pub fn open_local(port: u16) {
    open_local_page(port, "/");
}

// Match the literal subset of hug_core::route::parameters. The standalone
// launcher has no framework dependencies and accepts no path parameters.
fn local_url(port: u16, path: &str) -> Option<String> {
    (path.starts_with('/')
        && !path.contains("//")
        && path.split('/').all(|part| {
            !matches!(part, "." | "..")
                && part
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b))
        }))
    .then(|| format!("http://127.0.0.1:{port}{path}"))
}

/// Open a fixed route after printing its URL. Ignore invalid paths entirely.
pub fn open_local_page(port: u16, path: &str) {
    let Some(url) = local_url(port, path) else {
        return;
    };
    let manual = |url: &str| eprintln!("Open {url} in a browser.");
    let target = url.clone();
    if thread::Builder::new()
        .spawn(move || {
            if !launch(launcher().as_deref(), &target) {
                manual(&target);
            }
        })
        .is_err()
    {
        manual(&url);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn missing_and_relative_launchers_leave_the_url_for_manual_use() {
        let url = local_url(8080, "/").unwrap();
        assert!(!launch(None, &url));
        assert!(command(Path::new("xdg-open"), &url).is_none());
        assert!(command(Path::new("explorer.exe"), &url).is_none());
        let missing = env::current_exe().unwrap().join("missing");
        assert!(!launch(Some(&missing), &url));
    }

    #[test]
    fn only_fixed_local_routes_reach_the_launcher() {
        let program = env::current_exe().unwrap();
        for path in [
            "/",
            "/review",
            "/books/Vol_2/3-4.txt",
            "/.well-known/trial/",
        ] {
            let url = local_url(8080, path).unwrap();
            let child = command(&program, &url).unwrap();
            assert!(child
                .get_args()
                .eq([format!("http://127.0.0.1:8080{path}").as_str()]));
        }
        for path in [
            "",
            "review",
            "https://example.invalid",
            "//example.invalid",
            "/a//b",
            r"/\example.invalid",
            "/a/../b",
            "/./",
            "/books/{id}",
            "/%2f",
            "/a b",
            "/a?b",
            "/a#b",
            "/a:80",
            "/a\nb",
            "/café",
        ] {
            assert!(local_url(8080, path).is_none(), "{path:?}");
        }
    }

    #[test]
    fn one_loopback_argument_in_a_system_directory_with_a_limited_environment() {
        // Only inspect the command. Never start a real browser during tests.
        let program = launcher().unwrap_or_else(|| env::current_exe().unwrap());
        let child = command(&program, &local_url(54321, "/").unwrap()).unwrap();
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
