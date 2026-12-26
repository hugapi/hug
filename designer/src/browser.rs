//! Hand the private link to the system desktop outside the project.
use std::{
    env,
    path::{Path, PathBuf},
    process::{Command, Stdio},
};

const MANUAL: &str = "Open the private link above in a local browser.";

fn launcher() -> Option<PathBuf> {
    #[cfg(windows)]
    let path = PathBuf::from(env::var_os("SystemRoot")?).join("explorer.exe");
    #[cfg(target_os = "macos")]
    let path = PathBuf::from("/usr/bin/open");
    #[cfg(not(any(windows, target_os = "macos")))]
    let path = PathBuf::from("/usr/bin/xdg-open");
    path.is_absolute().then_some(path)
}

fn command(project: &Path, launcher: &Path, url: &str) -> Option<Command> {
    if !launcher.is_absolute() {
        return None;
    }
    let project = project.canonicalize().ok()?;
    let program = launcher.canonicalize().ok()?;
    if !program.is_file() || program.starts_with(&project) || launcher.starts_with(&project) {
        return None;
    }

    // A desktop helper can invoke additional programs. Give it a fixed
    // search path, no BROWSER command, and only desktop session settings.
    let directory = program.parent()?;
    let mut cmd = Command::new(&program);
    cmd.arg(url)
        .current_dir(directory)
        .env_clear()
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    cmd.env(
        "PATH",
        env::join_paths([directory.join("System32"), directory.to_owned()]).ok()?,
    );
    #[cfg(not(windows))]
    cmd.env("PATH", "/usr/bin:/bin");
    for name in [
        "HOME",
        "USER",
        "LANG",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XAUTHORITY",
        "XDG_CURRENT_DESKTOP",
        "XDG_SESSION_TYPE",
        "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS",
        "SYSTEMROOT",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
    ] {
        if let Some(value) = env::var_os(name) {
            cmd.env(name, value);
        }
    }
    Some(cmd)
}

pub(super) fn open(url: String) {
    // Never wait for a desktop session on the server thread. The link
    // was already printed. Errors must not repeat it or helper output.
    let started = std::thread::Builder::new().spawn(move || {
        let try_open = || {
            command(&env::current_dir().ok()?, &launcher()?, &url)?
                .status()
                .ok()
        };
        if !try_open().is_some_and(|status| status.success()) {
            eprintln!("{MANUAL}");
        }
    });
    if started.is_err() {
        eprintln!("{MANUAL}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    const LINK: &str = "http://127.0.0.1:8123/#test-only";

    #[test]
    fn fixed_launcher_and_single_private_argument() {
        let selected = launcher().unwrap();
        #[cfg(windows)]
        assert_eq!(
            selected,
            PathBuf::from(env::var_os("SystemRoot").unwrap()).join("explorer.exe")
        );
        #[cfg(target_os = "macos")]
        assert_eq!(selected, Path::new("/usr/bin/open"));
        #[cfg(not(any(windows, target_os = "macos")))]
        assert_eq!(selected, Path::new("/usr/bin/xdg-open"));

        let project = tempfile::tempdir().unwrap();
        let fixture = env::current_exe().unwrap().canonicalize().unwrap();
        let cmd = command(project.path(), &fixture, LINK).unwrap();
        assert_eq!(cmd.get_program(), fixture.as_os_str());
        assert_eq!(cmd.get_current_dir(), fixture.parent());
        assert_eq!(cmd.get_args().collect::<Vec<_>>(), [LINK]);
        let env = cmd.get_envs().collect::<std::collections::BTreeMap<_, _>>();
        assert!(env.contains_key(std::ffi::OsStr::new("PATH")));
        assert!(!env.contains_key(std::ffi::OsStr::new("BROWSER")));
    }

    #[test]
    fn relative_missing_or_project_local_launcher_is_not_eligible() {
        let project = tempfile::tempdir().unwrap();
        let outside = tempfile::tempdir().unwrap();
        let relative = Path::new("launcher");
        let local = project.path().join(relative);
        fs::write(&local, "fixture").unwrap();
        assert!(command(project.path(), relative, LINK).is_none());
        assert!(command(project.path(), &outside.path().join(relative), LINK).is_none());
        assert!(command(project.path(), &local, LINK).is_none());
        assert!(command(project.path(), outside.path(), LINK).is_none());
        #[cfg(unix)]
        {
            let alias = outside.path().join("redirect");
            std::os::unix::fs::symlink(&local, &alias).unwrap();
            assert!(command(project.path(), &alias, LINK).is_none());
        }
    }

    #[cfg(unix)]
    #[test]
    fn disposable_launcher_reports_success_and_failure_without_a_real_browser() {
        use std::os::unix::fs::PermissionsExt;
        let project = tempfile::tempdir().unwrap();
        let tools = tempfile::tempdir().unwrap();
        let fixture = tools.path().join("desktop helper");
        fs::write(
            &fixture,
            r#"#!/bin/sh
[ "$#" = 1 ] && [ "$PATH" = /usr/bin:/bin ] && [ -z "$BROWSER" ] || exit 2
printf '%s' "$1" > seen
[ ! -f fail ]
"#,
        )
        .unwrap();
        fs::set_permissions(&fixture, fs::Permissions::from_mode(0o700)).unwrap();
        let mut cmd = command(project.path(), &fixture, LINK).unwrap();
        assert!(cmd.status().unwrap().success());
        assert_eq!(fs::read_to_string(tools.path().join("seen")).unwrap(), LINK);
        assert_eq!(fs::read_dir(project.path()).unwrap().count(), 0);
        fs::write(tools.path().join("fail"), "").unwrap();
        assert!(!cmd.status().unwrap().success());
        fs::remove_file(&fixture).unwrap();
        assert!(cmd.status().is_err());
    }
}
