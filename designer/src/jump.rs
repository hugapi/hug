//! Jump only to a freshly resolved public definition. Opening an editor is
//! separate from looking up a copyable location.
use crate::{pages, storage::Snapshot};
use serde_json::{json, Value};
use std::{
    env,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::mpsc,
    time::Duration,
};

const STALE: &str = "Reopen the saved source to get its current location.";
const CONFIG: &str = "Set HUG_DESIGNER_EDITOR to a trusted absolute executable outside the project and HUG_DESIGNER_EDITOR_KIND to vscode, sublime, jetbrains, emacs, vim or nvim. Restart hug studio or copy the location.";
const LAUNCH: &str =
    "Could not start the configured editor. Check its permissions or copy the location.";
const EXIT: &str =
    "The configured editor closed with an error. Check the launcher or copy the location.";
const STARTUP: Duration = Duration::from_millis(200);

#[derive(Clone, Copy)]
enum Adapter {
    Code,
    Sublime,
    JetBrains,
    Emacs,
    Vim,
    Neovim,
}

impl Adapter {
    fn name(self) -> &'static str {
        match self {
            Self::Code => "VS Code",
            Self::Sublime => "Sublime Text",
            Self::JetBrains => "JetBrains",
            Self::Emacs => "Emacs",
            Self::Vim => "Vim",
            Self::Neovim => "Neovim",
        }
    }

    fn arguments(self, file: &Path, line: usize) -> Vec<String> {
        let file = file.to_string_lossy();
        match self {
            Self::Code => vec!["--goto".into(), format!("{file}:{line}")],
            Self::Sublime => vec![format!("{file}:{line}")],
            Self::JetBrains => vec!["--line".into(), line.to_string(), file.into_owned()],
            Self::Emacs => vec![format!("+{line}"), file.into_owned()],
            Self::Vim | Self::Neovim => vec![format!("+{line}"), "--".into(), file.into_owned()],
        }
    }
}

struct Editor {
    program: PathBuf,
    adapter: Adapter,
}

impl Editor {
    // Ignore PATH, EDITOR, project files and relative executable names.
    fn configured(root: &Path) -> Option<Self> {
        // Never combine a legacy executable with a new adapter or vice versa.
        let (program, kind) = match (
            env::var_os("HUG_DESIGNER_EDITOR"),
            env::var_os("HUG_DESIGNER_EDITOR_KIND"),
        ) {
            (None, None) => (
                env::var_os("GUIBUILDER_EDITOR")?,
                env::var_os("GUIBUILDER_EDITOR_KIND")?,
            ),
            (Some(program), Some(kind)) => (program, kind),
            _ => return None,
        };
        let adapter = match kind.to_str()? {
            "vscode" => Adapter::Code,
            "sublime" => Adapter::Sublime,
            "jetbrains" => Adapter::JetBrains,
            "emacs" => Adapter::Emacs,
            "vim" => Adapter::Vim,
            "nvim" => Adapter::Neovim,
            _ => return None,
        };
        let configured = PathBuf::from(program);
        if !configured.is_absolute() {
            return None;
        }
        let program = configured.canonicalize().ok()?;
        // A single-file picker can be nested below the launch directory.
        let cwd = env::current_dir().ok()?.canonicalize().ok()?;
        for project in [root, &cwd] {
            if configured.starts_with(project) || program.starts_with(project) {
                return None;
            }
        }
        if !program.is_file() {
            return None;
        }
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            if program.metadata().ok()?.permissions().mode() & 0o111 == 0 {
                return None;
            }
        }
        // CreateProcess can implicitly invoke a command interpreter for batch files.
        #[cfg(windows)]
        if !program.extension()?.to_str()?.eq_ignore_ascii_case("exe") {
            return None;
        }
        Some(Self { program, adapter })
    }

    fn launch(&self, source: &Path, line: usize) -> Result<(), String> {
        let mut cmd = Command::new(&self.program);
        cmd.args(self.adapter.arguments(source, line))
            .current_dir(self.program.parent().ok_or(CONFIG)?)
            .env_clear()
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        for key in [
            "HOME",
            "USER",
            "LANG",
            "DISPLAY",
            "WAYLAND_DISPLAY",
            "XAUTHORITY",
            "XDG_RUNTIME_DIR",
            "DBUS_SESSION_BUS_ADDRESS",
            "SYSTEMROOT",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
        ] {
            if let Some(value) = env::var_os(key) {
                cmd.env(key, value);
            }
        }
        let mut editor = cmd.spawn().map_err(|_| LAUNCH)?;
        // Catch immediate errors from launchers as well as spawn failures.
        // A working editor can outlive hug studio. Never wait for the user
        // to close a window or relay the launcher's private output.
        let (sender, receiver) = mpsc::sync_channel(1);
        std::thread::Builder::new()
            .spawn(move || {
                let _ = sender.send(editor.wait());
            })
            .map_err(|_| LAUNCH)?;
        match receiver.recv_timeout(STARTUP) {
            Ok(Ok(status)) if status.success() => Ok(()),
            Err(mpsc::RecvTimeoutError::Timeout) => Ok(()),
            _ => Err(EXIT.into()),
        }
    }
}

fn line_number(
    root: &Path,
    source: &Path,
    name: &str,
    revision: &str,
    section: Option<&str>,
) -> Result<usize, String> {
    let before = Snapshot::read(source)?;
    let mut symbols = hug_source::discover_file(root, source)
        .map_err(|_| STALE)?
        .into_iter()
        .filter(|s| s.public && s.path == source && s.name == name);
    let symbol = symbols.next().ok_or(STALE)?;
    if symbols.next().is_some() {
        return Err(STALE.into());
    }
    let current = Snapshot::read(source)?;
    if before.revision() != current.revision() {
        return Err(STALE.into());
    }
    if let Some(helper) = section {
        if !symbol.authored_surfaces.contains(&"page") {
            return Err(STALE.into());
        }
        return pages::section_line(source, &current, name, revision, helper)
            .ok_or_else(|| STALE.into());
    }
    let matches = if symbol.authored_surfaces.contains(&"page") {
        pages::revision(source, &current).map_err(|_| STALE)? == revision
    } else {
        current.revision() == revision
    };
    if !matches {
        return Err(STALE.into());
    }
    Ok(symbol.line)
}

fn resolve(
    root: &Path,
    source: &Path,
    name: &str,
    revision: &str,
    section: Option<&str>,
    body_line: Option<usize>,
) -> Result<(Value, usize, Option<Editor>), String> {
    let relative = source.strip_prefix(root).map_err(|_| STALE)?;
    let file = relative.to_str().ok_or(STALE)?;
    if !source.is_absolute() || relative.is_absolute() || file.chars().any(char::is_control) {
        return Err(STALE.into());
    }
    let definition = line_number(root, source, name, revision, section)?;
    let line = body_line.unwrap_or(definition);
    let editor = Editor::configured(root);
    let label = editor.as_ref().map(|editor| editor.adapter.name());
    Ok((
        json!({"file":file, "line":line, "editor":label}),
        line,
        editor,
    ))
}

pub fn location(
    root: &Path,
    source: &Path,
    name: &str,
    revision: &str,
    section: Option<&str>,
    body_line: Option<usize>,
) -> Result<Value, String> {
    Ok(resolve(root, source, name, revision, section, body_line)?.0)
}

pub fn open(
    root: &Path,
    source: &Path,
    name: &str,
    revision: &str,
    section: Option<&str>,
    body_line: Option<usize>,
) -> Result<Value, String> {
    let (mut result, line, editor) = resolve(root, source, name, revision, section, body_line)?;
    editor.ok_or(CONFIG)?.launch(source, line)?;
    result["opened"] = json!(true);
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn filenames_are_literal_arguments() {
        let path = Path::new("dir with spaces/a $name; b.py");
        let raw = "dir with spaces/a $name; b.py";
        let label = format!("{raw}:23");
        assert_eq!(Adapter::Code.arguments(path, 23), ["--goto", &label]);
        assert_eq!(Adapter::Sublime.arguments(path, 23), [label]);
        assert_eq!(
            Adapter::JetBrains.arguments(path, 23),
            ["--line", "23", raw]
        );
        assert_eq!(Adapter::Emacs.arguments(path, 23), ["+23", raw]);
        for adapter in [Adapter::Vim, Adapter::Neovim] {
            assert_eq!(adapter.arguments(path, 23), ["+23", "--", raw]);
        }
    }

    #[test]
    fn native_launcher_receives_literal_arguments_and_reports_early_failure() {
        use std::{fs, time::Instant};

        // Compile this test-only executable with the existing Cargo toolchain.
        // This also exercises CreateProcess on Windows without a shell or
        // requiring a compiler in any installed-wheel check.
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path();
        let program = root.join(format!("record editor{}", env::consts::EXE_SUFFIX));
        let fixture = root.join("recorder.rs");
        fs::write(
            &fixture,
            r#"
fn main() {
    use std::{env, fs};
    let program = env::current_exe().unwrap();
    let dir = program.parent().unwrap();
    assert_eq!(env::current_dir().unwrap().canonicalize().unwrap(), dir.canonicalize().unwrap());
    if dir.join("reject").exists() {
        eprintln!("private-launcher-message");
        std::process::exit(23);
    }
    let args = env::args().skip(1).collect::<Vec<_>>().join("\n");
    fs::write(dir.join("writing"), args).unwrap();
    fs::rename(dir.join("writing"), dir.join("recorded")).unwrap();
}
"#,
        )
        .unwrap();
        let compiler = env::var_os("RUSTC").unwrap_or_else(|| "rustc".into());
        assert!(Command::new(compiler)
            .arg(&fixture)
            .arg("-o")
            .arg(&program)
            .status()
            .unwrap()
            .success());

        let program = program.canonicalize().unwrap();
        let file = root.join("rates $price & tax; é.py");
        fs::write(&file, b"").unwrap();
        let source = file.canonicalize().unwrap();
        let output = root.join("recorded");
        for adapter in [
            Adapter::Code,
            Adapter::Sublime,
            Adapter::JetBrains,
            Adapter::Emacs,
            Adapter::Vim,
            Adapter::Neovim,
        ] {
            let editor = Editor {
                program: program.clone(),
                adapter,
            };
            editor.launch(&source, 42).unwrap();
            let deadline = Instant::now() + Duration::from_secs(5);
            while !output.exists() && Instant::now() < deadline {
                std::thread::sleep(Duration::from_millis(10));
            }
            assert_eq!(
                fs::read_to_string(&output).unwrap(),
                adapter.arguments(&source, 42).join("\n")
            );
            fs::remove_file(&output).unwrap();
        }

        fs::write(root.join("reject"), b"").unwrap();
        let editor = Editor {
            program,
            adapter: Adapter::Vim,
        };
        assert_eq!(editor.launch(&source, 42).unwrap_err(), EXIT);
        assert!(!output.exists());
    }
}
