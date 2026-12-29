//! Hand public source identities to the separately installed hug studio.
use crate::{help, interpreter, source};
use std::{
    env,
    path::{Component, Path, PathBuf},
    process::Command,
};

enum Target {
    Project,
    Surface,
    Library(Box<crate::library::Selection>),
    File(PathBuf),
    Function(PathBuf, String),
}

fn project_file(root: &Path, target: &str) -> Result<PathBuf, String> {
    let invalid = || {
        format!("Choose a regular .py file inside the project without symlinks or '..': {target:?}")
    };
    let file = Path::new(target);
    let relative = file.strip_prefix(root).unwrap_or(file);
    // The current directory can contain Windows short names (RUNNER~1),
    // while Python's Path.resolve() sends the long spelling. Resolve only
    // the trusted root. Keep every target component for the checks below.
    #[cfg(windows)]
    let canonical = root.canonicalize().map_err(|_| invalid())?;
    #[cfg(windows)]
    let relative = if relative.is_absolute() {
        let normal = canonical
            .to_str()
            .and_then(|s| s.strip_prefix(r"\\?\"))
            .map(Path::new)
            .filter(|p| p.is_absolute());
        file.strip_prefix(&canonical)
            .ok()
            .or_else(|| file.strip_prefix(normal?).ok())
            .ok_or_else(invalid)?
    } else {
        relative
    };
    if relative.extension().is_none_or(|ext| ext != "py")
        || relative.as_os_str().as_encoded_bytes().contains(&b':')
    {
        return Err(invalid());
    }
    #[cfg(windows)]
    let mut path = canonical;
    #[cfg(not(windows))]
    let mut path = root.to_owned();
    for component in relative.components() {
        match component {
            Component::CurDir => continue,
            Component::Normal(name) => path.push(name),
            _ => return Err(invalid()),
        }
        let info = path
            .symlink_metadata()
            .map_err(|e| format!("{}: {e}", invalid()))?;
        if info.is_symlink() {
            return Err(invalid());
        }
        #[cfg(windows)]
        {
            use std::os::windows::fs::MetadataExt;
            // A directory junction can also redirect a picker outside the project.
            if info.file_attributes() & 0x400 != 0 {
                return Err(invalid());
            }
        }
    }
    if !path.is_file() {
        return Err(invalid());
    }
    Ok(path)
}

pub fn run(mut args: impl Iterator<Item = String>) -> Result<u8, String> {
    let mut target = None;
    let mut no_open = false;
    let mut native = None;
    let mut library = false;
    let mut library_root = None;
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--help" | "-h" => {
                println!("{}", help::command("design"));
                return Ok(0);
            }
            "--library" if !library => library = true,
            "--library-root" if library_root.is_none() => {
                library_root = Some(PathBuf::from(
                    args.next().ok_or("Choose a library search directory.")?,
                ));
            }
            "--web" | "--native" if native.is_none() => native = Some(arg == "--native"),
            "--no-open" if !no_open => no_open = true,
            s if !s.starts_with('-') && target.is_none() => target = Some(arg),
            _ => return Err(help::command("design").into()),
        }
    }
    if no_open && native == Some(true) {
        return Err("--no-open requires the web interface.".into());
    }
    let root = env::current_dir().map_err(|e| e.to_string())?;
    let selection = match target.as_deref() {
        Some(name) if library || library_root.is_some() => Target::Library(Box::new(
            crate::library::select(&root, name, library_root.as_deref())?,
        )),
        None if library || library_root.is_some() => {
            return Err("Choose a library module or function.".into())
        }
        None | Some(".") => Target::Project,
        Some("surface.json") if native == Some(false) => Target::Surface,
        Some(file) if file.ends_with(".py") => Target::File(project_file(&root, file)?),
        Some(name) => {
            if let Some((file, _)) = name.rsplit_once(':') {
                project_file(&root, file)?;
            }
            match source::resolve(&root, name) {
                Ok(symbol) => Target::Function(symbol.path, symbol.name),
                Err(error) if !name.contains(':') && source::candidates(&root, name).is_err() => {
                    let selection = crate::library::select(&root, name, None).map_err(|_| error)?;
                    Target::Library(Box::new(selection))
                }
                Err(error) => return Err(error),
            }
        }
    };
    let hug = env::current_exe().map_err(|e| e.to_string())?;
    let python = interpreter()?;
    let cannot_run = |e| format!("Cannot run {}: {e}. Check HUG_PYTHON.", python.display());

    // Run the handshake and editor in the same isolated interpreter.
    // Never import the project or pass a source expression to Python.
    let mut command = Command::new(&python);
    command.args(["-I", "-B", "-c", LAUNCH, crate::PROTOCOL_TAG]);
    match selection {
        Target::Library(selection) => command
            .arg("--project")
            .arg(root)
            .arg("--library")
            .arg(&selection.target)
            .arg("--library-root")
            .arg(&selection.root.path)
            .arg("--library-kind")
            .arg(selection.kind()),
        Target::Project => command.arg("--project").arg(root),
        Target::Surface => command.arg("--surface"),
        Target::File(file) => command.arg("--source").arg(file),
        Target::Function(path, name) => command
            .arg("--source")
            .arg(path)
            .arg("--function")
            .arg(name),
    };
    command
        .arg("--hug")
        .arg(hug)
        .args(["--hug-protocol", crate::PROTOCOL_TAG]);
    command.arg(if native.unwrap_or(!no_open) {
        "--native"
    } else {
        "--web"
    });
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

const LAUNCH: &str = r#"
import runpy
import sys
from importlib.util import find_spec

def fail(message):
    print(f"hug: {message} Interpreter: {sys.executable}. Check HUG_PYTHON.", file=sys.stderr)
    sys.exit(2)

if find_spec("hug_studio") is None:
    fail("hug studio is optional. Install hug[native,studio] for desktop or hug[studio] for --web with the matching hug-studio wheel for the hug_studio module. For a read-only preview, try hug web --preview TARGET.")
try:
    from hug import _worker
except ImportError:
    fail("Reinstall the matching hug and hug-studio wheels together.")
expected = sys.argv.pop(1)
if not hasattr(_worker, "_handshake"):
    fail("This Python adapter cannot check compatibility. Reinstall matching hug and hug-studio wheels.")
try:
    _worker._handshake(expected)
except SystemExit as error:
    fail(str(error))
import hug_studio
if getattr(hug_studio, "PROTOCOL_HANDOFF", None) != 1:
    fail("This hug studio lacks the protocol check. Reinstall matching hug and hug-studio wheels.")
if getattr(hug_studio, "PROTOCOL_TAG", None) != expected:
    fail(f"Expected hug studio for {expected}. Reinstall matching hug and hug-studio wheels.")
runpy.run_module("hug_studio", run_name="__main__", alter_sys=True)
"#;
