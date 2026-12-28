//! Explicit Flutter application launches. Never fall back to another renderer.
use super::{address, STALE};
use hug_source::adaptive;
use std::{
    path::{Path, PathBuf},
    process::{Command, Stdio},
};

pub(super) const FAILED: &str = "Flutter could not run this app. Check the matching hug-flutter installation, display, imports and supported controls. Review any effects before trying again.";

// Keep the same project base through review and launch. The opaque
// module revision covers direct local imports and package initializers,
// in addition to the editor's separate page and control checks.
pub(super) struct Page {
    pub(super) root: PathBuf,
    module: adaptive::ReviewedModule,
    file: String,
}

impl Page {
    pub(super) fn review(root: &Path, source: &Path) -> Result<Self, String> {
        let file = source
            .strip_prefix(root)
            .ok()
            .and_then(Path::to_str)
            .ok_or(STALE)?
            .replace(std::path::MAIN_SEPARATOR, "/");
        let stem = file
            .strip_suffix(".py")
            .filter(|s| !s.contains('.'))
            .ok_or(STALE)?;
        let module = adaptive::review(root, &stem.replace('/', ".")).map_err(|_| {
            "Review the page from its project folder. Check package names, direct imports and layout settings. For a Python package, open its parent."
        })?;
        if module.path != source {
            return Err(STALE.into());
        }
        Ok(Self {
            root: root.into(),
            module,
            file,
        })
    }

    pub(super) fn verify(&self) -> Result<(), String> {
        let current = adaptive::review(&self.root, &self.module.module).map_err(|_| STALE)?;
        if current.path != self.module.path || current.revision != self.module.revision {
            return Err(STALE.into());
        }
        Ok(())
    }

    pub(super) fn append(
        &self,
        cmd: &mut Command,
        route: &str,
        sign_in: bool,
        focus: Option<&super::focus::Placement>,
        numeric: Option<&super::native::Numeric>,
    ) {
        cmd.args(["--project-review", &self.module.revision, "--page", route]);
        if sign_in {
            cmd.arg("--sign-in");
        }
        if let Some(node) = focus {
            node.append(cmd);
        }
        if let Some(id) = numeric {
            cmd.arg("--page-param")
                .arg(format!("{}={}", id.parameter, id.value));
        }
        cmd.arg(&self.file);
    }
}

pub(super) fn command(
    cmd: &mut Command,
    desktop: bool,
    file: &str,
    function: Option<&str>,
) -> Result<(), String> {
    // Flutter selects a file in the reviewed working directory. Its CLI
    // rejects paths (including ./foo.py), so never allow a flag here.
    if !valid_file(file) {
        return Err(STALE.into());
    }
    prefix(cmd, desktop)?;
    if let Some(name) = function {
        cmd.arg(format!("{file}:{name}"));
    } else {
        cmd.arg(file);
    }
    Ok(())
}

// The project picker needs CLI scope checks before renderer startup.
pub(super) fn picker(cmd: &mut Command, desktop: bool) -> Result<(), String> {
    if desktop {
        display(cmd)?;
        cmd.arg("ui").stdout(Stdio::null());
    } else {
        cmd.args(["web", "--no-open"]);
    }
    cmd.args(["--project-browser", "."]);
    Ok(())
}

pub(super) fn prefix(cmd: &mut Command, desktop: bool) -> Result<(), String> {
    if desktop {
        display(cmd)?;
        cmd.args(["ui", "--flutter"]).stdout(Stdio::null());
    } else {
        cmd.args(["web", "--flutter", "--no-open"]);
    }
    Ok(())
}

pub(super) fn valid_file(file: &str) -> bool {
    let Some(stem) = file.strip_suffix(".py") else {
        return false;
    };
    stem.starts_with(char::is_alphabetic) && stem.chars().all(|c| c == '_' || c.is_alphanumeric())
}

// GTK only needs the local display. Do not forward plugin paths, session
// overrides, or a Qt platform choice (including its offscreen backend).
#[cfg(target_os = "linux")]
fn display(cmd: &mut Command) -> Result<(), String> {
    use super::native;
    use std::{env, path::Path};
    let wayland = env::var("WAYLAND_DISPLAY").unwrap_or_default();
    let runtime = env::var_os("XDG_RUNTIME_DIR").unwrap_or_default();
    let x11 = env::var("DISPLAY").unwrap_or_default();
    if Path::new(&runtime).is_absolute()
        && Path::new(&wayland).file_name() == Some(wayland.as_ref())
    {
        cmd.env("WAYLAND_DISPLAY", wayland)
            .env("XDG_RUNTIME_DIR", runtime);
    } else if native::local_x11(&x11) {
        cmd.env("DISPLAY", x11);
        if let Some(auth) = env::var_os("XAUTHORITY").filter(|p| Path::new(p).is_absolute()) {
            cmd.env("XAUTHORITY", auth);
        }
    } else {
        return Err("No local Flutter display is available. Reopen hug studio in a desktop session or choose a browser run.".into());
    }
    Ok(())
}

#[cfg(not(target_os = "linux"))]
fn display(_: &mut Command) -> Result<(), String> {
    Err("This Flutter desktop build requires Linux. Choose a browser run.".into())
}

// Only pass along the private session fragment on the exact loopback root.
// Application stdout must never become an arbitrary URL or diagnostic.
pub(super) fn link(line: &str) -> Option<String> {
    let line = line.strip_suffix('\n')?;
    let line = line.strip_suffix('\r').unwrap_or(line);
    let (origin, secret) = line.split_once("/#")?;
    if secret.len() != 64
        || !secret
            .bytes()
            .all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))
    {
        return None;
    }
    let url = address(&format!("{origin}/\n"), "/")?;
    Some(format!("{url}#{secret}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn require_a_private_root_on_an_explicit_loopback_port() {
        let key = "a9".repeat(32);
        let valid = format!("http://127.0.0.1:52525/#{key}");
        for ending in ["\n", "\r\n"] {
            let line = format!("{valid}{ending}");
            assert_eq!(link(&line).as_deref(), Some(valid.as_str()));
            assert!(address(&line, "/").is_none());
        }
        for bad in [
            valid.clone(),
            format!("{valid}0\n"),
            format!("{valid}?x\n"),
            format!("http://127.0.0.1:1024/#{}\n", key.to_uppercase()),
            format!("http://127.0.0.1:1024/#{key}#other\n"),
            format!("http://127.0.0.1:1024/extra/#{key}\n"),
            format!("http://127.0.0.1:1024//@elsewhere/#{key}\n"),
            format!("http://127.0.0.1:80/#{key}\n"),
            format!("http://localhost:1024/#{key}\n"),
            "http://127.0.0.1:1024/\n".into(),
        ] {
            assert!(link(&bad).is_none());
        }
    }

    #[test]
    fn reviewed_page_retains_its_package_route_and_authority() {
        use std::fs;
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let package = root.join("desk");
        fs::create_dir(&package).unwrap();
        fs::write(package.join("__init__.py"), "").unwrap();
        let source = package.join("events.py");
        fs::write(&source, "import hug\nfrom .policy import identify\n@hug.page('/review', provide={'_actor': identify})\ndef queue(*, _actor): return hug.heading('Queue')\n").unwrap();
        assert!(Page::review(&package, &source).is_err());
        assert!(Page::review(&package, &root.join("other.py")).is_err());
        let page = Page::review(&root, &source).unwrap();
        let mut cmd = Command::new("hug");
        prefix(&mut cmd, false).unwrap();
        let tree = serde_json::json!({"kind":"column","children":[{},{"kind":"heading"}]});
        let location =
            super::super::focus::placement(&serde_json::json!({"page":{"root":tree}}), "0.1")
                .unwrap();
        page.append(&mut cmd, "/review", true, Some(&location), None);
        assert!(cmd.get_args().eq([
            "web",
            "--flutter",
            "--no-open",
            "--project-review",
            page.module.revision.as_str(),
            "--page",
            "/review",
            "--sign-in",
            "--focus-node",
            "0.1",
            "desk/events.py"
        ]));
        fs::write(package.join("other.py"), "raise Exception").unwrap();
        page.verify().unwrap();
        for file in [
            "desk/policy.py",
            "desk/__init__.py",
            "desk/events.hug.toml",
            "hug.layout.toml",
        ] {
            let before = Page::review(&root, &source).unwrap();
            fs::write(root.join(file), "# changed").unwrap();
            assert!(before.verify().is_err(), "{file}");
        }
    }

    #[test]
    fn web_never_falls_back_or_auto_opens() {
        let mut cmd = Command::new("hug");
        command(&mut cmd, false, "shipping.py", Some("fee")).unwrap();
        assert!(cmd
            .get_args()
            .eq(["web", "--flutter", "--no-open", "shipping.py:fee"]));
        let mut page = Command::new("hug");
        command(&mut page, false, "app.py", None).unwrap();
        assert!(page
            .get_args()
            .eq(["web", "--flutter", "--no-open", "app.py"]));
        for file in [
            "--page.py",
            "../bad.py",
            "_private.py",
            "a:b.py",
            "a.py:fn",
            "/path.py",
        ] {
            assert!(command(&mut cmd, false, file, None).is_err());
        }
    }
}
