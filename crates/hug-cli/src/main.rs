#![forbid(unsafe_code)]
mod adaptive;
mod command_docs;
mod completion;
mod data;
mod design;
mod designer;
mod diff;
mod docs;
mod flutter;
mod help;
mod library;
mod library_web;
mod lsp;
mod preview;
mod project;
mod reload;
mod static_tools;
mod test_example;
use hug_core::PROTOCOL_TAG;
use hug_source::{self as source, Symbol};
use std::{
    env,
    io::{self, IsTerminal, Write},
    path::{Path, PathBuf},
    process::{Command, ExitCode},
};

const VERSION: &str = env!("CARGO_PKG_VERSION");
static HELP: std::sync::LazyLock<String> = std::sync::LazyLock::new(|| {
    let commands = help::commands(COMMANDS, io::stdout().is_terminal());
    format!("{INTRO}\n\n{commands}\n\n{EXAMPLE}")
});

const INTRO: &str = "Hug · turn a Python function into a tool

Usage: hug <command> [options] <name | file.py:name | module.name | directory>

Review a directory with hug inspect . --discovery [--json].
Use --preview, --explicit, --exclude GLOB (repeatable), --depth N or --no-recursive.";

const COMMANDS: &str = "  --build-id Identify the installed core and launcher by content
  extensions List, inspect, check or scaffold extension wheels
  build      Package a local Python application for sharing
  install    Inspect or unpack a local .hug application without executing it
  --install-completion [SHELL] Save completion for this user on POSIX
  completion Print shell suggestions for commands, targets and options
  design     Open hug studio on desktop (--web for browser)
  example    Review and save a public return example for a standalone function
  review     Explain source, stub evidence and interface changes without import
  diff       Compare two saved function descriptions offline
  dev        Watch a directory or registered app file
  inspect --runtime FILE.py [FUNCTION] [--json | --openapi]   Import and list live bindings
  start      Trial a registered Unix app behind an HTTPS proxy
  profile    Measure a trusted registered app locally (FILE.py)
  serve      Serve file routes, a local JSON POST endpoint or a private --socket PATH
  deploy     Prepare or deploy one private Lambda operation (--aws --help)
  status     Inspect a private Lambda deployment
  rollback   Restore the previous Lambda version
  undeploy   Review removal of a managed Lambda function
  execution  Show how to select --on PATH or --aws for run, ui, web, inspect and test
  list       Find public functions and classes without importing the project
  adapt      Turn a library callable into an editable Python function
  library    Browse a Python module or package without importing it
  init       Create a project with --agents or add local guidance
  agents     Show instructions or init, check and update managed guidance
  check . --readability    Ask offline maintenance questions without imports
  check      Check a Python file for interface mistakes (--strict, --examples, --json)
  inspect    Read a signature or explain a file layout (--layout) without imports
  docs       Read --manual, print function or command Markdown or preview a project
  test       Run doctests or explicit disposable cases (TARGET --interfaces)
  run        Run a command with positional arguments and named options
  mcp        Offer selected trusted functions to a local MCP client over stdio
  tui        Open an interactive terminal form or page app
  ui         Open a native desktop form or page app
  web        Open a local browser form or page app (--preview for sample data, --no-open for URL only)";

const EXAMPLE: &str = "For a script containing only print(\"Hello, world!\"), try hug run hello.py.
Use --preview to inspect a file or --script FILE.py for plain helpers.

Try this in file.py:

  def double(number: int):
      return number * 2

  hug inspect double
  hug run double 21
  hug tui double
  hug ui double
  hug web double
  hug serve double
  hug serve app.py --port 8000
  hug mcp double

Explore Python without a project using hug ui stdlib, hug tui stdlib or hug web stdlib.

Only run or open trusted files. Importing them can execute Python code.
Use HUG_PYTHON to select an interpreter with Hug installed.
Use hug --protocol to check compatibility with hug studio.";

fn location(root: &Path, s: &Symbol) -> String {
    format!(
        "{}:{}",
        s.path.strip_prefix(root).unwrap_or(&s.path).display(),
        s.name
    )
}

fn requirements(s: &Symbol) {
    if let Some(c) = &s.composition {
        for line in c.describe(&s.name, &s.signature).lines() {
            println!("  {line}");
        }
    }
    if !s.authored_surfaces.is_empty() {
        println!(
            "  Declared with Hug: {} (source only, mounting unverified)",
            s.authored_surfaces.join(", ")
        );
    }
    for check in &s.authored_security {
        let scopes = if check.scopes.is_empty() {
            String::new()
        } else {
            format!(" ({})", check.scopes.join(", "))
        };
        println!(
            "  Declared requirement {}{scopes} (source only)",
            check.scheme
        );
    }
    if let Some(script) = &s.script {
        println!("  Script requirements (line {})", script.line);
        if let Some(python) = &script.requires_python {
            println!("    Python {python}");
        }
        for dependency in &script.dependencies {
            println!("    {dependency}");
        }
    }
}

fn pick(root: &Path, target: &str, preview_only: bool) -> Result<Symbol, String> {
    let mut options = match target {
        "." => source::discover(root)?,
        f if f.ends_with(".py") => source::discover_file(root, Path::new(f))?,
        _ => source::candidates(root, target)?,
    };
    // A module can register pages even if __all__ exports no functions.
    let page_hint = !preview_only
        && target.ends_with(".py")
        && (options.is_empty()
            || options
                .iter()
                .any(|s| s.authored_surfaces.contains(&"page")));
    let mut message = match options.len() {
        0 if target == "." => String::from(EMPTY_PROJECT),
        0 => String::from("No public functions found."),
        1 if page_hint => String::from("The only public function declares a page."),
        1 => return Ok(options.remove(0)),
        _ => {
            let mut choices = String::from("Choose a function:");
            for (i, s) in options.iter().enumerate() {
                choices.push_str(&format!(
                    "\n  {}  {} (line {})",
                    i + 1,
                    location(root, s),
                    s.line
                ));
            }
            choices
        }
    };
    if page_hint {
        let file = if !target.starts_with('-')
            && target
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"._/-".contains(&b))
        {
            target
        } else {
            "FILE.py"
        };
        message.push_str(&format!(
            "\nIf you trust this file and it registers @hug.page(\"/\"), open the application with:\n  hug web {file}"
        ));
    }
    if options.len() < 2 || !io::stdin().is_terminal() {
        return Err(message);
    }
    eprint!("{message}\nNumber (Enter to cancel): ");
    io::stderr().flush().map_err(|e| e.to_string())?;
    let mut answer = String::new();
    io::stdin()
        .read_line(&mut answer)
        .map_err(|e| e.to_string())?;
    let index = answer
        .trim()
        .parse::<usize>()
        .ok()
        .filter(|i| (1..=options.len()).contains(i))
        .ok_or("No function selected.")?;
    Ok(options.remove(index - 1))
}

// -S keeps executable .pth files and sitecustomize out of static catalog
// requests. On CPython before 3.14 site normally sets the venv prefix.
fn catalog(python: &Path, module: &str) -> Command {
    let mut command = Command::new(python);
    command.args([
        "-I",
        "-S",
        "-B",
        "-c",
        r#"
import runpy, site, sys
from pathlib import Path
for directory in Path(sys.executable).parents[:2]:
    if (directory / "pyvenv.cfg").is_file():
        sys.prefix = sys.exec_prefix = str(directory)
        break
packages = site.getsitepackages([sys.prefix])
if not any((Path(root) / "hug" / "__init__.py").is_file() for root in packages):
    print(f"hug: Hug is missing from {sys.executable}. Install Hug alongside the library "
          "or set HUG_PYTHON to an interpreter with both installed.", file=sys.stderr)
    sys.exit(2)
sys.path.extend(packages)
runpy.run_module(sys.argv.pop(1), run_name="__main__", alter_sys=True)
"#,
        module,
    ]);
    command
}

fn interpreter() -> Result<PathBuf, String> {
    if let Some(value) = env::var_os("HUG_PYTHON") {
        return Ok(value.into());
    }
    let python = if cfg!(windows) {
        "python.exe"
    } else {
        "python"
    };
    if let Some(dir) = env::var_os("VIRTUAL_ENV") {
        return Ok(PathBuf::from(dir)
            .join(if cfg!(windows) { "Scripts" } else { "bin" })
            .join(python));
    }
    let exe = env::current_exe().map_err(|e| e.to_string())?;
    let adjacent = exe.with_file_name(python);
    if adjacent.is_file() {
        return Ok(adjacent);
    }
    let other = if cfg!(windows) {
        exe.with_file_name("..").join("python.exe")
    } else {
        exe.with_file_name("python3")
    };
    if other.is_file() {
        return Ok(other);
    }
    Err("Cannot locate Python. Activate the environment containing Hug or set HUG_PYTHON.".into())
}

const EMPTY_PROJECT: &str = "No public functions found. To create a function or page with hug studio, try\n  hug design .\n  hug design --web .";

fn library_service_target(mut args: impl Iterator<Item = String>) -> Option<String> {
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--preview" | "--expose-library" | "--trust-library" => continue,
            "--overload" => {
                args.next()?;
            }
            _ if arg.starts_with("--overload=") => continue,
            _ => return Some(arg),
        }
    }
    None
}

// Treat even a broken local link or unreadable path as a possible shadow.
fn library_candidate(root: &Path, target: &str) -> bool {
    let first = target.split('.').next().unwrap_or_default();
    target.split('.').all(source::library::public_identifier)
        && [root.join(first), root.join(format!("{first}.py"))]
            .iter()
            .all(|path| {
                path.symlink_metadata()
                    .is_err_and(|e| e.kind() == std::io::ErrorKind::NotFound)
            })
}

fn catalog_python() -> Result<PathBuf, String> {
    let adjacent = env::current_exe()
        .map_err(|e| e.to_string())?
        .with_file_name(if cfg!(windows) {
            "python.exe"
        } else {
            "python"
        });
    if adjacent.is_file() {
        Ok(adjacent)
    } else {
        interpreter()
    }
}

fn describe_file(surface: &str, file: &str, explicit: bool) -> Result<u8, String> {
    let python = catalog_python()?;
    let mut cmd = catalog(&python, "hug._surfaces");
    cmd.args([surface, file]);
    if explicit {
        cmd.arg("--explicit");
    }
    launch(cmd, std::iter::empty())
}

fn serve_file(file: &str, mode: &str, args: impl Iterator<Item = String>) -> Result<u8, String> {
    let mut args = args;
    let port = match args.next() {
        None => None,
        Some(flag) => {
            let value = match flag.as_str() {
                "-p" | "--port" => args.next(),
                other => other.strip_prefix("--port=").map(str::to_owned),
            };
            let port = value
                .and_then(|s| s.parse::<u16>().ok())
                .filter(|p| *p != 0)
                .ok_or("Choose one port from 1 to 65535.")?;
            if args.next().is_some() {
                return Err("Use hug serve FILE.py [--explicit] [--port PORT].".into());
            }
            Some(port.to_string())
        }
    };
    let path = Path::new(file)
        .canonicalize()
        .map_err(|e| format!("{file}: {e}"))?;
    let metadata = source::script_metadata(&path)?;
    worker(
        mode,
        Path::new(file),
        "",
        metadata.as_ref(),
        port.into_iter(),
    )
}

fn dispatch() -> Result<u8, String> {
    let mut args = env::args().skip(1).peekable();
    let action = args.next().unwrap_or_default();
    if matches!(action.as_str(), "dev" | "serve") {
        let mut words: Vec<_> = env::args().skip(2).collect();
        let position = usize::from(words.first().is_some_and(|word| !word.starts_with('-')));
        if let Some(flag) = words.get(position) {
            let name = if flag == "--interface" {
                words.remove(position);
                Some(
                    words
                        .get(position)
                        .ok_or("Expected --interface NAME")?
                        .clone(),
                )
            } else {
                flag.strip_prefix("--interface=").map(str::to_owned)
            };
            if let Some(name) = name {
                words.remove(position);
                let mut command = catalog(&interpreter()?, "hug._extension_cli");
                command.args(["--interface", &name, &action]);
                return launch(command, words.into_iter());
            }
        }
    }
    if matches!(action.as_str(), "agents" | "init")
        || (action == "check" && env::args().skip(2).any(|s| s == "--readability"))
        || (action == "mcp" && env::args().skip(2).any(|s| s == "--development"))
    {
        let mut command = catalog(&catalog_python()?, "hug._authoring");
        command.arg(action);
        return launch(command, args);
    }
    let words: Vec<_> = env::args().skip(2).collect();
    let website = words
        .iter()
        .any(|s| matches!(s.as_str(), "--static" | "--hybrid"));
    let site_dir = words.first().map(Path::new).is_some_and(|dir| {
        dir.join("site.toml").is_file()
            || dir.join("routes.json").is_file() && dir.join("backend").is_dir()
    });
    if action == "build" && website
        || matches!(action.as_str(), "dev" | "serve")
            && (website || site_dir)
            && !words.iter().any(|s| s == "--preview" || s == "--plan")
        || action == "design" && words.iter().any(|s| s == "--site")
    {
        let module = if action == "design" {
            "hug_studio.publication"
        } else {
            "hug._website"
        };
        let mut cmd = catalog(&catalog_python()?, module);
        cmd.arg(action);
        return launch(cmd, args);
    }
    if let Some(result) = project::dispatch(&action, &env::args().skip(2).collect::<Vec<_>>()) {
        return result;
    }
    if matches!(
        action.as_str(),
        "adapt"
            | "build"
            | "install"
            | "mcp"
            | "review"
            | "example"
            | "extensions"
            | "--build-id"
            | "--install-completion"
    ) && args
        .peek()
        .is_some_and(|arg| matches!(arg.as_str(), "-h" | "--help"))
    {
        println!("{}", help::command(&action));
        return Ok(0);
    }
    if action == "review"
        || (action == "inspect" && env::args().skip(2).take(2).any(|s| s == "--types"))
    {
        let command = catalog(&interpreter()?, "hug._review");
        return launch(command, args);
    }
    if matches!(action.as_str(), "build" | "install") {
        let mut command = Command::new(interpreter()?);
        command.args(["-I", "-B", "-m", "hug._bundle", &action]);
        return launch(command, args);
    }
    if action == "adapt" {
        let command = catalog(&interpreter()?, "hug._adapt");
        return launch(command, args);
    }
    if action == "example" {
        let mut command = Command::new(interpreter()?);
        command.args(["-I", "-B", "-m", "hug._save_example"]);
        return launch(command, args);
    }
    let service = matches!(action.as_str(), "serve" | "mcp");
    if let Some(target) = service
        .then(|| library_service_target(env::args().skip(2)))
        .flatten()
        .filter(|target| {
            target.contains('.')
                && !target.ends_with(".py")
                && target.split('.').all(source::library::public_identifier)
                && !Path::new(target).exists()
                && !env::args().skip(3).any(|s| {
                    matches!(s.as_str(), "--example" | "--socket") || s.starts_with("--socket=")
                })
        })
    {
        // A dotted local target is a project selection. Library grants must
        // never fall through to a project with the same name.
        if library_candidate(Path::new("."), &target) {
            let mut command = catalog(&interpreter()?, "hug._library_service");
            command.arg(&action);
            return launch(command, args);
        }
        if env::args().skip(2).any(|word| {
            matches!(
                word.as_str(),
                "--expose-library" | "--trust-library" | "--overload"
            ) || word.starts_with("--overload=")
        }) {
            return Err("A local module shadows this library. Use an empty directory.".into());
        }
    }
    // File switches end at the command selector. Never consume user arguments
    // or redirect a library, remote deployment or single-function preview.
    if matches!(
        action.as_str(),
        "run" | "serve" | "ui" | "web" | "tui" | "docs" | "inspect"
    ) {
        let mut words = env::args().skip(2).peekable();
        let mut file = None;
        let mut preview = false;
        let mut explicit = false;
        let mut no_open = false;
        let mut port_args = Vec::new();
        let mut script = false;
        let mut read_only = false;
        while let Some(word) = words.peek() {
            match word.as_str() {
                "-p" | "--port" if action == "serve" && !preview => {
                    port_args.push(words.next().unwrap());
                    port_args.push(words.next().ok_or("Choose one port from 1 to 65535.")?);
                    continue;
                }
                arg if action == "serve" && !preview && arg.starts_with("--port=") => {
                    port_args.push(arg.to_owned())
                }
                "--script" if !script => script = true,
                "--read-only" if action == "serve" && !read_only => read_only = true,
                "--preview" if !preview && port_args.is_empty() => preview = true,
                "--explicit" if !explicit => explicit = true,
                "--no-open" if action == "web" && !no_open => no_open = true,
                name if file.is_none() && name.ends_with(".py") && !name.starts_with('-') => {
                    file = Some(word.clone())
                }
                _ => break,
            }
            words.next();
        }
        if (script || read_only) && (file.is_none() || explicit) {
            return Err("Script mode requires FILE.py without --explicit.".into());
        }
        if let Some(file) = file {
            if words.peek().is_none()
                && (preview || action == "docs" || (script && action == "inspect"))
            {
                let mut cmd = catalog(&catalog_python()?, "hug._surfaces");
                cmd.args([&action, &file]);
                if script {
                    cmd.arg("--script");
                }
                if explicit {
                    cmd.arg("--explicit");
                }
                if read_only {
                    cmd.arg("--read-only");
                }
                return launch(cmd, std::iter::empty());
            }
            if action == "run" && script && !preview {
                let path = Path::new(&file);
                let metadata = source::script_metadata(path)?;
                let selector = words.next().unwrap_or_default();
                return worker("script-command", path, &selector, metadata.as_ref(), words);
            }
            if script && !preview && matches!(action.as_str(), "web" | "ui") {
                return flutter::launch(action == "web", args);
            }
            if !preview
                && explicit
                && matches!(action.as_str(), "ui" | "web")
                && words.peek().is_none()
            {
                return flutter::launch(action == "web", args);
            }
            if !preview
                && action == "serve"
                && words.peek().is_none_or(|w| {
                    matches!(w.as_str(), "-p" | "--port") || w.starts_with("--port=")
                })
            {
                let mode = match (script, read_only, explicit) {
                    (true, true, _) => "script-read-serve",
                    (true, _, _) => "script-serve",
                    (_, true, _) => "read-serve",
                    (_, _, true) => "explicit-serve",
                    _ => "file-serve",
                };
                return serve_file(&file, mode, port_args.into_iter().chain(words));
            }
        }
    }
    if action == "mcp" {
        let mut command = Command::new(interpreter()?);
        if env::args().skip(2).any(|arg| arg == "--preview") {
            command = catalog(&interpreter()?, "hug._mcp");
        } else {
            command.args(["-I", "-B", "-m", "hug._mcp"]);
        }
        return launch(command, args);
    }
    // A bare launch keeps project discovery when there is a project.
    // Explicit targets, including ".", retain their usual diagnostics.
    let explore = matches!(action.as_str(), "ui" | "web" | "tui")
        && args.peek().is_none()
        && matches!(
            source::adaptive::roots(Path::new("."))?,
            source::adaptive::Roots::Empty
        );
    if explore && action != "tui" {
        return flutter::launch(action == "web", std::iter::once("stdlib".to_owned()));
    }
    if action == "tui" {
        if args
            .peek()
            .is_some_and(|s| matches!(s.as_str(), "-h" | "--help"))
        {
            println!("{}", help::command("tui"));
            return Ok(0);
        }
        let mut command = Command::new(interpreter()?);
        command.args(["-I", "-B", "-m", "hug.tui", PROTOCOL_TAG]);
        if explore {
            command.arg("stdlib");
        }
        return launch(command, args);
    }
    let builtin_renderer = action == "web" && args.next_if(|s| s == "--html").is_some();
    if !builtin_renderer
        && matches!(action.as_str(), "ui" | "web")
        && args.next_if(|s| s == "--flutter").is_some()
    {
        return flutter::launch(action == "web", args);
    }
    if action == "execution"
        || (matches!(
            action.as_str(),
            "deploy" | "status" | "rollback" | "undeploy"
        ) && matches!(args.peek().map(String::as_str), Some("--help" | "-h")))
    {
        println!("{}", help::command(&action));
        return Ok(0);
    }
    let application_flags = action == "run"
        && args
            .peek()
            .is_some_and(|s| s.starts_with('-') || s.ends_with(".py"));
    let managed = !application_flags
        && env::args().skip(2).take_while(|s| s != "--").any(|s| {
            matches!(
                (action.as_str(), s.as_str()),
                ("inspect", "--effects") | ("run", "--dry-run" | "--record") | ("test", "--replay")
            )
        });
    if managed {
        let target = args.next().ok_or("Choose a local managed function.")?;
        let rest: Vec<_> = args.collect();
        if rest.iter().take_while(|s| s.as_str() != "--").any(|s| {
            matches!(s.as_str(), "--on" | "--aws" | "--remote-only") || s.starts_with("--on=")
        }) {
            return Err("Effect inspection and fixtures require a local function.".into());
        }
        let root = env::current_dir().map_err(|e| e.to_string())?;
        let symbol = source::resolve_local(&root, &target)?;
        let script = if action == "inspect" {
            None
        } else {
            symbol.script.as_ref()
        };
        return worker(
            &format!("effects-{action}"),
            &symbol.path,
            &symbol.name,
            script,
            rest.into_iter(),
        );
    }
    // Select a destination before resolving any local project. A remote-only
    // client may have no application installed. Never fall back after failure.
    let local = action == "run" && args.next_if(|s| s == "--local").is_some();
    let mut baseline = false;
    let destination = !local
        && env::args().skip(2).take_while(|s| s != "--").any(|arg| {
            if baseline {
                baseline = false;
                return false;
            }
            baseline = action == "inspect" && arg == "--against";
            if action == "serve" {
                arg == "--socket" || arg.starts_with("--socket=")
            } else {
                matches!(arg.as_str(), "--on" | "--aws" | "--remote-only")
                    || arg.starts_with("--on=")
            }
        });
    if matches!(
        action.as_str(),
        "deploy" | "status" | "rollback" | "undeploy"
    ) || (destination
        && matches!(
            action.as_str(),
            "run" | "ui" | "web" | "serve" | "inspect" | "test"
        ))
    {
        if !builtin_renderer && matches!(action.as_str(), "ui" | "web") {
            return flutter::launch(action == "web", args);
        }
        let mut cmd = Command::new(interpreter()?);
        cmd.args(["-I", "-B", "-m", "hug._execution", PROTOCOL_TAG, &action]);
        return launch(cmd, args);
    }
    match action.as_str() {
        "" | "--help" | "-h" | "help" => {
            println!("{}", *HELP);
            return Ok(0);
        }
        "--protocol" => {
            println!("{PROTOCOL_TAG}");
            return Ok(0);
        }
        "--build-id" => {
            if args.next().is_some() {
                return Err("Usage: hug --build-id".into());
            }
            let mut cmd = Command::new(interpreter()?);
            cmd.args(["-I", "-B", "-m", "hug._build_id"]);
            cmd.arg(env::current_exe().map_err(|e| e.to_string())?);
            return launch(cmd, args);
        }
        "--version" | "-V" => {
            println!("hug {VERSION}");
            return Ok(0);
        }
        #[cfg(feature = "experimental-lsp")]
        "lsp" => return lsp::run(args),
        "--install-completion" => {
            return launch(catalog(&catalog_python()?, "hug._completion_install"), args);
        }
        "completion" => return completion::run(args),
        "design" => return designer::run(args),
        "library" => return library::run(args),
        "diff" => return diff::run(args),
        "check" | "list" => return static_tools::run(&action, args),
        "inspect" | "docs" | "run" | "ui" | "web" | "serve" | "test" | "dev" | "profile"
        | "start" => {}
        _ => {
            let python = interpreter()?;
            let mut command = if action == "extensions"
                || env::args()
                    .skip(2)
                    .any(|s| matches!(s.as_str(), "--preview" | "--dry-run"))
            {
                catalog(&python, "hug._extension_cli")
            } else {
                let mut runtime = Command::new(python);
                runtime.args(["-I", "-B", "-m", "hug._extension_cli"]);
                runtime
            };
            command.arg(&action);
            return launch(command, args);
        }
    }
    let runtime = action == "inspect" && args.next_if(|a| a == "--runtime").is_some();
    let mut no_open = false;
    let mut preview_only = false;
    let ui = matches!(action.as_str(), "ui" | "web");
    let mut native = (action == "web").then_some(false);
    let mut project_review = None;
    let mut project_browser = false;
    let mut package = None;
    let mut context_flags = std::collections::BTreeSet::new();
    let mut library_root = None;
    let mut project_alias = false;
    let mut trust_library = false;
    let mut builtin = false;
    let mut review = None;
    let mut types = std::collections::BTreeMap::new();
    let mut sign_in = false;
    let mut page = None;
    let mut page_param = None;
    let mut ui_option = |flag: &str,
                         rest: &mut dyn Iterator<Item = String>|
     -> Result<(), String> {
        match flag {
            "--focus-tool" | "--focus-block" | "--focus-node" | "--focus-field"
            | "--focus-action" | "--focus-result" => {
                if !context_flags.insert(flag.to_owned()) {
                    return Err("Choose just one launch location.".into());
                }
                if !matches!(flag, "--focus-action" | "--focus-result") {
                    rest.next()
                        .filter(|s| !s.is_empty() && !s.starts_with('-') && s.len() <= 2048)
                        .ok_or("Supply a reviewed launch location.")?;
                }
            }
            "--project-browser" if !project_browser => project_browser = true,
            "--package" if package.is_none() => {
                package = Some(
                    rest.next()
                        .filter(|p| !p.is_empty())
                        .ok_or("Choose a dotted project package.")?,
                );
            }
            "--project-review" if project_review.is_none() => {
                project_review = Some(rest.next().ok_or("Review a project module first.")?);
            }
            "--library-root" if library_root.is_none() => {
                library_root = Some(PathBuf::from(
                    rest.next()
                        .ok_or("Choose a directory for --library-root.")?,
                ))
            }
            "--library-review" | "--project-alias-review" if review.is_none() => {
                project_alias = flag == "--project-alias-review";
                review = Some(rest.next().ok_or("Supply a library review id.")?);
            }
            "--builtin" if !builtin => builtin = true,
            "--trust-library" if !trust_library => trust_library = true,
            "--type" => {
                let pair = rest.next().ok_or("Use --type name=int.")?;
                let (name, ty) = pair.split_once('=').ok_or("Use --type name=int.")?;
                if !matches!(ty, "float" | "int" | "str" | "bool")
                    || name.is_empty()
                    || types.insert(name.to_owned(), ty.to_owned()).is_some()
                {
                    return Err(
                            "Choose one type per parameter from int, float, str or bool. For a sequence, use a local Python function.".into(),
                        );
                }
            }
            "--page" if page.is_none() => {
                page = Some(
                    rest.next()
                        .filter(|s| hug_core::route::parameters(s).is_ok())
                        .ok_or("Use --page with a fixed local route such as /review.")?,
                );
            }
            "--page-param" if page_param.is_none() => {
                page_param = Some(
                    rest.next()
                        .ok_or("Supply one page ID, such as book_id=7.")?,
                );
            }
            "--sign-in" if !sign_in => sign_in = true,
            "--web" | "--native" if native.is_none() => native = Some(flag == "--native"),
            "--preview" if !preview_only => preview_only = true,
            "--no-open" if !no_open => no_open = true,
            _ if action == "web" => return Err(help::command("web").into()),
            _ => return Err("Unexpected argument. Choose one UI. Try hug ui --help.".into()),
        }
        Ok(())
    };
    if ui {
        while let Some(flag) = args.next_if(|a| {
            matches!(
                a.as_str(),
                "--web"
                    | "--project-review"
                    | "--project-browser"
                    | "--package"
                    | "--focus-tool"
                    | "--focus-block"
                    | "--focus-node"
                    | "--focus-field"
                    | "--focus-action"
                    | "--focus-result"
                    | "--native"
                    | "--preview"
                    | "--no-open"
                    | "--sign-in"
                    | "--page"
                    | "--page-param"
                    | "--library-root"
                    | "--library-review"
                    | "--project-alias-review"
                    | "--builtin"
                    | "--trust-library"
                    | "--type"
            )
        }) {
            ui_option(&flag, &mut args)?;
        }
    }
    // Prefix grants apply exclusively to a missing-local library selection.
    // Never forward a grant as a parameter or discard it on a local match.
    let explicit_run = action == "run" && args.next_if(|s| s == "--explicit").is_some();
    let mut library_options = Vec::new();
    if action == "run" {
        while let Some(flag) =
            args.next_if(|s| matches!(s.as_str(), "--trust-library" | "--json" | "--overload"))
        {
            let number = flag == "--overload";
            library_options.push(flag);
            if number {
                library_options.push(args.next().ok_or("Choose an overload by number.")?);
            }
        }
    }
    let target = args
        .next()
        .or_else(|| (ui && env::args().len() == 2).then(|| ".".to_owned()))
        .ok_or_else(|| help::command(&action).to_owned())?;
    if target == "--help" || target == "-h" {
        println!("{}", help::command(&action));
        return Ok(0);
    }
    if explicit_run && !target.ends_with(".py") {
        return Err("Use --explicit with a local application file ending in .py.".into());
    }
    if !library_options.is_empty()
        && (!target.contains('.')
            || target.ends_with(".py")
            || !target.split('.').all(source::library::public_identifier))
    {
        return Err("Library options require a qualified library target.".into());
    }
    if action == "docs" && target == "--manual" {
        return preview::run(None, args);
    }
    if action == "docs" && Path::new(&target).is_dir() {
        return preview::run(Some(Path::new(&target)), args);
    }
    if action == "docs" && args.next_if(|arg| arg == "--commands").is_some() {
        return docs::commands(Path::new(&target), args);
    }
    if ui {
        while let Some(flag) = args.next() {
            ui_option(&flag, &mut args)?;
        }
        if let Some(raw) = page_param {
            if !context_flags.is_empty()
                && (!context_flags.contains("--focus-node")
                    || context_flags.contains("--focus-tool")
                    || context_flags.contains("--focus-block"))
            {
                return Err("Choose a reviewed --focus-node on this numeric page.".into());
            }
            if project_review.is_none()
                || sign_in
                || builtin_renderer
                || preview_only
                || project_browser
                || trust_library
                || library_root.is_some()
                || !target.ends_with(".py")
            {
                return Err("Review a single public Flutter page before supplying an ID.".into());
            }
            let (parameter, value) = raw
                .split_once('=')
                .ok_or("Supply one page ID, such as book_id=7.")?;
            source::numeric_page_path(
                page.as_deref()
                    .ok_or("Choose a reviewed --page template.")?,
                parameter,
                value,
            )?;
        } else if page.as_deref().is_some_and(|s| s.contains('{')) {
            return Err("Use --page with a fixed local route such as /review. Review a numeric page and supply --page-param for a template.".into());
        }
        if project_browser || package.is_some() {
            if !project_browser
                || target != "."
                || !context_flags.is_empty()
                || preview_only
                || builtin_renderer
                || page.is_some()
                || sign_in
                || project_review.is_some()
                || library_root.is_some()
                || review.is_some()
                || trust_library
                || builtin
                || !types.is_empty()
                || (action == "ui" && (no_open || native == Some(false)))
            {
                return Err("Use hug ui --project-browser . or hug web --project-browser . [--no-open] with an optional --package NAME.".into());
            }
            if let Some(package) = package.as_deref() {
                let root = Path::new(".");
                let membership =
                    source::adaptive::settings::membership(&adaptive::layout_text(root)?)?;
                if !membership.may_contain(package) {
                    return Err("Choose a visible project package.".into());
                }
                let catalog = source::adaptive::browse(root, package)?;
                if !catalog
                    .selected
                    .is_some_and(|item| matches!(item.kind, "package" | "namespace"))
                {
                    return Err("Choose a public project package, not a file.".into());
                }
            }
        }
        if !context_flags.is_empty()
            && (preview_only
                || builtin_renderer
                || !target.ends_with(".py")
                || (page.is_none() && project_review.is_none())
                || library_root.is_some()
                || trust_library)
        {
            return Err("Focus needs a reviewed Flutter module or an explicit page.".into());
        }
        if native == Some(true) && (no_open || preview_only) {
            return Err("Use --web for --preview or --no-open.".into());
        }
        let desktop = native.unwrap_or(!no_open && !preview_only);
        if action == "web" && page.is_some() {
            if preview_only || !target.ends_with(".py") {
                return Err(
                    "Use hug web --page /review FILE.py for a live page application.".into(),
                );
            }
        } else if page.is_some() && !(desktop && target.ends_with(".py")) {
            return Err("Use --page with hug ui --native FILE.py only.".into());
        }
        // The project browser reviewed a scoped alias, not the ordinary
        // library catalog. Keep it on the scoped verification path below.
        if project_alias
            && (!desktop
                || action != "ui"
                || builtin
                || target.ends_with(".py")
                || sign_in
                || page.is_some())
        {
            return Err("Use a reviewed project alias with its desktop project.".into());
        }
        if !preview_only && !builtin_renderer && (desktop || action == "web") {
            if sign_in && !target.ends_with(".py") {
                return Err("Use --sign-in with a local page file.".into());
            }
            if target == "."
                && matches!(
                    source::adaptive::roots(Path::new("."))?,
                    source::adaptive::Roots::Empty
                )
            {
                return Err(EMPTY_PROJECT.into());
            }
            if let Some(module) = target.strip_suffix(".py") {
                if project_review.is_none()
                    && !source::library::public_identifier(module)
                    && (page.is_some()
                        || sign_in
                        || source::declares_functions(Path::new(&target)).unwrap_or(true))
                {
                    return Err("Choose a public module such as file.py. Open an app with hug web FILE.py or a website with hug web --html FILE.py.".into());
                }
            } else if target != "." {
                // Local functions win for plain names. A dotted library target
                // must never become implicit permission to import a Python file.
                let root = env::current_dir().map_err(|e| e.to_string())?;
                let explicit_library = library_root.is_some() || trust_library || builtin;
                let local = !explicit_library && (!target.contains('.') || target.contains(':'));
                let library = if local {
                    match source::resolve(&root, &target) {
                        Ok(_) => false,
                        Err(error)
                            if source::library::public_identifier(&target)
                                && error.starts_with("No matching function") =>
                        {
                            true
                        }
                        Err(error) => return Err(error),
                    }
                } else {
                    true
                };
                if library {
                    if project_alias {
                        if !trust_library
                            || !types.is_empty()
                            || builtin
                            || project_review.is_some()
                        {
                            return Err("Use the reviewed project alias without overrides.".into());
                        }
                        let base = library_root
                            .as_deref()
                            .ok_or("Choose a project root for review.")?;
                        let selected = library::project_alias(&root, base, &target)?;
                        let id = review.as_deref().ok_or("Review a project alias first.")?;
                        selected.verify(id)?;
                        // Preserve the scoped catalog for the renderer's second check.
                        let mut options = vec![
                            target,
                            "--trust-library".into(),
                            "--library-root".into(),
                            base.to_str().ok_or("Choose a UTF-8 project root.")?.into(),
                            "--library-review".into(),
                            format!("project:{id}"),
                        ];
                        if no_open {
                            options.push("--no-open".into());
                        }
                        return flutter::launch(action == "web", options.into_iter());
                    }
                    let selection = library::select(&root, &target, library_root.as_deref());
                    // Route only unqualified browsing requests. A reviewed origin,
                    // an explicit root or a local project always retains its host.
                    if !explicit_library
                        && review.is_none()
                        && project_review.is_none()
                        && types.is_empty()
                        && (target == "stdlib"
                            || selection
                                .as_ref()
                                .is_ok_and(|s| matches!(s.kind(), "stdlib" | "installed"))
                            || (selection.as_ref().is_err_and(|e| e == library::NOT_FOUND)
                                && flutter::explorer_module(&target)?))
                    {
                        let options = env::args().skip(2).filter(|s| s != "--native");
                        return flutter::launch(action == "web", options);
                    }
                    let selected = selection?;
                    if trust_library {
                        if let Some(expected) = &review {
                            selected.verify(expected)?;
                        }
                    } else {
                        if builtin
                            || review.is_some()
                            || project_review.is_some()
                            || !types.is_empty()
                        {
                            return Err("Browse without trust or binding flags. Review a callable before choosing its input types.".into());
                        }
                        let mut options = vec![
                            target,
                            "--browse-library".to_owned(),
                            selected
                                .root
                                .path
                                .into_os_string()
                                .into_string()
                                .map_err(|_| "Choose a UTF-8 library root.")?,
                        ];
                        if no_open {
                            options.push("--no-open".into());
                        }
                        return flutter::launch(action == "web", options.into_iter());
                    }
                }
            }
            let options = env::args().skip(2).filter(|s| s != "--native");
            return flutter::launch(action == "web", options);
        }
        if sign_in {
            return Err("Use --sign-in with hug ui --native FILE.py only.".into());
        }
        if let Some(revision) = project_review {
            if preview_only
                || sign_in
                || page.is_some()
                || review.is_some()
                || builtin
                || trust_library
                || library_root.is_some()
                || !types.is_empty()
            {
                return Err("Use --project-review with one local Python file.".into());
            }
            let root = env::current_dir().map_err(|e| e.to_string())?;
            let stem = target
                .strip_suffix(".py")
                .ok_or("Select a reviewed project file.")?;
            let module = stem.replace('/', ".");
            if module.replace('.', "/") != stem {
                return Err("Select a project-relative module.".into());
            }
            return launch(
                adaptive::reviewed(&root, &module, &revision)?,
                no_open.then(|| "--no-open".to_owned()).into_iter(),
            );
        }
        let qualified = !preview_only
            && target.contains('.')
            && !target.ends_with(".py")
            && !target.contains(':')
            && target != ".";
        if review.is_some() && (!trust_library || library_root.is_none()) {
            return Err(
                "A reviewed library launch requires --library-root and --trust-library.".into(),
            );
        }
        if builtin {
            if !trust_library || library_root.is_some() || preview_only || sign_in || page.is_some()
            {
                return Err(
                    "Use --builtin only with --trust-library and one built-in function.".into(),
                );
            }
            return library::builtin(&target, no_open, &types);
        }
        if qualified || library_root.is_some() || trust_library || !types.is_empty() {
            if preview_only || sign_in || page.is_some() || !types.is_empty() && !trust_library {
                return Err("Use --type only with --trust-library and one selected callable. Library browsing does not support page, sign-in or preview flags.".into());
            }
            let project = env::current_dir().map_err(|e| e.to_string())?;
            let selected = if project_alias {
                if !types.is_empty() {
                    return Err("Use the reviewed alias types without overrides.".into());
                }
                library::project_alias(
                    &project,
                    library_root.as_deref().ok_or("Choose a project root.")?,
                    &target,
                )?
            } else {
                library::select(&project, &target, library_root.as_deref())?
            };
            if let Some(expected) = review {
                selected.verify(&expected)?;
            }
            return library::launch(selected, no_open, trust_library, &types);
        }
        if !preview_only && !sign_in && page.is_none() && (target == "." || target.ends_with(".py"))
        {
            let root = env::current_dir().map_err(|e| e.to_string())?;
            if let Some(status) = adaptive::launch(&root, &target, no_open, native.is_some())? {
                return Ok(status);
            }
        }
        if let Some(page) = page {
            let path = Path::new(&target)
                .canonicalize()
                .map_err(|e| format!("{target}: {e}"))?;
            let metadata = source::script_metadata(&path)?;
            return worker(
                "web-pages",
                &path,
                // A leading slash cannot be a discovered Python function name.
                &page,
                metadata.as_ref(),
                no_open.then(|| "--no-open".to_owned()).into_iter(),
            );
        }
    }
    if runtime
        || action == "dev"
        || action == "start"
        || action == "profile"
        || (action == "run" && target.ends_with(".py"))
    {
        if !target.ends_with(".py") {
            return Err("Select an application file ending in .py".into());
        }
        let discovery = std::time::Instant::now();
        let path = Path::new(&target)
            .canonicalize()
            .map_err(|e| format!("{target}: {e}"))?;
        if action == "dev" {
            if args.peek().is_some() {
                return Err("Usage: hug dev FILE.py".into());
            }
            let python = interpreter()?;
            return reload::supervise(&path, &Default::default(), || {
                let metadata = source::script_metadata(&path)?;
                command(&python, "dev", &path, "", metadata.as_ref())
            });
        }
        let metadata = source::script_metadata(&path)?;
        if action == "start" {
            if !cfg!(unix) {
                return Err("The private socket trial requires Unix.".into());
            }
            let mut origin = None;
            let mut socket = None;
            while let Some(option) = args.next() {
                match option.as_str() {
                    "--origin" if origin.is_none() => origin = args.next(),
                    "--socket" if socket.is_none() => socket = args.next(),
                    _ => return Err(help::command("start").into()),
                }
            }
            let (Some(origin), Some(socket)) = (origin, socket) else {
                return Err(help::command("start").into());
            };
            return worker(
                "start",
                &path,
                "",
                metadata.as_ref(),
                [origin, socket].into_iter(),
            );
        }
        if action == "profile" {
            let options = args.collect::<Vec<_>>();
            let export = match options.as_slice() {
                [] => None,
                [flag, path]
                    if flag == "--export" && path.ends_with(".jsonl") && !path.starts_with('-') =>
                {
                    Some(path.clone())
                }
                _ => return Err(help::command("profile").into()),
            };
            eprintln!(
                "hug profile startup discovery={}us",
                discovery.elapsed().as_micros()
            );
            return worker("profile", &path, "", metadata.as_ref(), export.into_iter());
        }
        if runtime {
            let mut selector = None;
            let mut mode = "runtime";
            let mut data = false;
            for arg in args {
                match arg.as_str() {
                    "--data" if !data => data = true,
                    "--json" if mode == "runtime" => mode = "snapshot",
                    "--openapi" if mode == "runtime" => mode = "openapi",
                    name if !name.starts_with('-') && selector.is_none() => selector = Some(arg),
                    _ => {
                        return Err(
                            "Usage: hug inspect --runtime FILE.py [FUNCTION] [--json | --openapi]"
                                .into(),
                        )
                    }
                }
            }
            if data {
                if mode == "openapi" || selector.is_none() {
                    return Err(
                        "Use hug inspect --runtime FILE.py FUNCTION --data [--json].".into(),
                    );
                }
                return data::trusted(&path, selector.as_deref().unwrap(), mode == "snapshot");
            }
            return worker(
                mode,
                &path,
                selector.as_deref().unwrap_or(""),
                metadata.as_ref(),
                std::iter::empty(),
            );
        }
        let mode = if explicit_run || args.next_if(|s| s == "--explicit").is_some() {
            "explicit-command"
        } else {
            "command"
        };
        let selector = args.next().unwrap_or_default();
        return worker(mode, Path::new(&target), &selector, metadata.as_ref(), args);
    }
    let mut json = false;
    let mut against = None;
    let mut strict = false;
    let mut layout = false;
    let mut data = false;
    let mut presentation = false;
    let mut surface = false;
    let mut examples = false;
    let mut commands = false;
    let mut form_drafts = false;
    if action == "inspect" {
        while let Some(arg) = args.next() {
            match arg.as_str() {
                "--json" if !json => json = true,
                "--examples" if !examples => examples = true,
                "--commands" if !commands => commands = true,
                "--form-examples" if !form_drafts => form_drafts = true,
                "--data" if !data => data = true,
                "--layout" if !layout => layout = true,
                "--surface" if !surface => surface = true,
                "--presentation" if !presentation => presentation = true,
                "--strict" if !strict => strict = true,
                "--against" if against.is_none() => {
                    against = Some(args.next().ok_or("Missing baseline file")?)
                }
                _ => return Err(format!("Unexpected argument {arg}. Try hug --help.")),
            }
        }
        if commands {
            if !target.ends_with(".py")
                || data
                || layout
                || examples
                || form_drafts
                || strict
                || against.is_some()
                || presentation
                || surface
            {
                return Err("Use hug inspect FILE.py --commands [--json].".into());
            }
            let root = env::current_dir().map_err(|e| e.to_string())?;
            let report = source::commands(&root, Path::new(&target))?;
            println!(
                "{}",
                if json {
                    report.to_string()
                } else {
                    format!("{report:#}")
                }
            );
            return Ok(0);
        }
        if surface {
            if data
                || layout
                || examples
                || form_drafts
                || strict
                || against.is_some()
                || presentation
                || target == "."
                || target.ends_with(".py")
            {
                return Err("Use hug inspect FUNCTION --surface [--json].".into());
            }
            presentation = true;
            json = true;
        }
        if data
            && (target == "."
                || examples
                || presentation
                || against.is_some()
                || form_drafts
                || strict
                || layout)
        {
            return Err("Use hug inspect FILE.py or FUNCTION with --data [--json].".into());
        }
        if layout
            && (!target.ends_with(".py") || examples || presentation || against.is_some() || strict)
        {
            return Err("Use hug inspect FILE.py --layout [--json].".into());
        }
        if form_drafts
            && (!json || examples || layout || presentation || against.is_some() || target == ".")
        {
            return Err("Select a function or file with --json for form drafts.".into());
        }
        if examples && (against.is_some() || target == "." || target.ends_with(".py")) {
            return Err("Use hug inspect FUNCTION --examples [--json].".into());
        }
        if presentation && (against.is_some() || target == "." || target.ends_with(".py")) {
            return Err("Use hug inspect FUNCTION --presentation [--json].".into());
        }
        if strict && against.is_none() {
            return Err("Use --strict with --against BASELINE.json".into());
        }
    }
    let interfaces = action == "test" && args.next_if(|a| a == "--interfaces").is_some();
    if interfaces && args.peek().is_some() {
        return fixture_review(&target, args.collect());
    }
    if action == "test" && !interfaces && args.next_if(|a| a == "--example").is_some() {
        return test_example::run(&target, args);
    }
    if action == "serve" && args.next_if(|a| a == "--example").is_some() {
        return test_example::serve(&target, args);
    }
    if action != "run" && args.peek().is_some() {
        return Err("Unexpected argument. Try hug --help.".into());
    }
    let root = env::current_dir()
        .and_then(|p| p.canonicalize())
        .map_err(|e| e.to_string())?;
    if action == "inspect" && (target == "." || target.ends_with(".py")) {
        if against.is_some() {
            return Err("Compare one function at a time.".into());
        }
        if layout {
            return adaptive::inspect(&root, &target, json);
        }
        if data {
            let (symbols, storage) = source::inspect_data(&root, Path::new(&target))?;
            return data::inspect(&symbols, &storage, false, json);
        }
        let code = static_tools::list(&root, &target, json, form_drafts)?;
        if !json && target.ends_with(".py") && code == 0 {
            io::stdout().flush().map_err(|e| e.to_string())?;
            return describe_file("inspect", &target, false);
        }
        return Ok(code);
    }
    let s = match action.as_str() {
        "ui" | "web" => match pick(&root, &target, preview_only) {
            Ok(s) => s,
            Err(error)
                if !preview_only
                    && !target.contains(':')
                    && !target.ends_with(".py")
                    && target != "."
                    && source::candidates(&root, &target).is_err() =>
            {
                let Ok(selected) = library::select(&root, &target, None) else {
                    return Err(error);
                };
                return library::launch(selected, no_open, false, &types);
            }
            Err(error) => return Err(error),
        },
        "docs" | "serve" | "test" => source::resolve(&root, &target)?,
        _ => match source::resolve_local(&root, &target) {
            Ok(_) if !library_options.is_empty() => return Err(
                "Library options cannot select a local function. Use a file target without them."
                    .into(),
            ),
            Ok(symbol) => symbol,
            Err(error) => {
                // Only a missing module can fall through to a library. Keep
                // local parse errors, shadowed roots and project views local.
                if matches!(action.as_str(), "run" | "inspect")
                    && error.starts_with("No local module ")
                    && target.contains('.')
                    && library_candidate(&root, &target)
                    && !target.ends_with(".py")
                    && !data
                    && !layout
                    && !examples
                    && !presentation
                    && !form_drafts
                    && against.is_none()
                {
                    if let Some(python) = interpreter().ok().filter(|p| p.is_file()) {
                        let mut command = catalog(&python, "hug._library_cli");
                        command.args([&action, &target]).args(library_options);
                        if json {
                            command.arg("--json");
                        }
                        return launch(command, args);
                    }
                }
                if action == "run"
                    && error.starts_with("No local module ")
                    && target.split('.').all(source::library::public_identifier)
                {
                    return Err(format!("{error}\nTo check the library without importing it, try\n  hug library {target} --only"));
                }
                return Err(error);
            }
        },
    };
    if data {
        return data::inspect(&[s], &[], true, json);
    }
    // The form worker checks the bare names against the implementation
    // before resolving live stubs. Controls and examples still use the
    // enriched symbol, as they do for ordinary inspection.
    let form_selection = form_drafts.then(|| source::selected_text(&s));
    let s = if matches!(action.as_str(), "inspect" | "docs") {
        source::inspect_adjacent(s)
    } else {
        s
    };
    let label = location(&root, &s);
    let named = target != "." && !target.ends_with(".py");
    if preview_only {
        return design::preview(s, !no_open, named);
    }
    // Named form selection is an adapter choice. Keep the canonical
    // signature, type comparisons and example eligibility unchanged.
    let mut text = Vec::new();
    if named && (ui || action == "inspect" && against.is_none()) {
        let selected = form_selection.unwrap_or_else(|| source::selected_text(&s));
        for field in selected.fields.iter().filter(|f| f.is_selected_text()) {
            text.push(field.name.clone());
            if !json && action != "inspect" {
                eprintln!("{}: {}", field.name, field.reason);
            }
        }
    }
    if json || against.is_some() {
        let mut output = serde_json::to_value(&s).map_err(|e| e.to_string())?;
        if action == "inspect"
            && against.is_none()
            && s.fields
                .iter()
                .any(|field| field.has_file_hint() && field.file.is_none())
        {
            // A computed limit still signals file selection. Expose no expression or value.
            output["unresolved_file_hint"] = true.into();
        }
        if !text.is_empty() {
            output["selected_text"] = serde_json::json!(text);
        }
        if examples {
            output["examples"] =
                serde_json::to_value(source::read_examples(&s)?).map_err(|e| e.to_string())?;
        }
        if form_drafts {
            add_form_drafts(&s, &mut output);
        }
        if presentation {
            output["presentation"] = design::explain(&source::selected_text(&s))?;
            if s.requires_private_input {
                output["requires_private_input"] = true.into();
            }
            for field in &s.fields {
                if let Some(rows) = field.rows {
                    let settings = &mut output["presentation"]["fields"][&field.name];
                    if settings["rows"]["value"].is_null() {
                        settings["rows"] = serde_json::json!({"value":rows,"source":"annotation"});
                    }
                }
            }
        }
        output["target"] = label.into();
        output["version"] = 1.into();
        if surface {
            let doc = source::surface::project(&output)?;
            if !s.warnings.is_empty() {
                eprintln!("Source inspection has warnings. Check hug inspect FUNCTION --json before binding this form.");
            }
            writeln!(io::stdout().lock(), "{doc:#}")
                .map_err(|err| format!("Cannot write the surface document: {err}"))?;
            return Ok(0);
        }
        if let Some(before) = against {
            return diff::against(Path::new(&before), &output, strict, json);
        }
        println!("{output}");
        return Ok(0);
    }
    let run_help = action == "run"
        && args.len() == 1
        && args
            .peek()
            .is_some_and(|arg| arg == "--help" || arg == "-h");
    // Compare live bindings against the same public description as help.
    // Bare-name checks still use the original implementation below.
    let reviewed = (matches!(action.as_str(), "run" | "serve")
        || named && ui
        || !s.warnings.is_empty() && !matches!(action.as_str(), "inspect" | "docs"))
    .then(|| source::inspect_adjacent(s.clone()));
    let display_symbol = reviewed.as_ref().unwrap_or(&s);
    for warning in &display_symbol.warnings {
        if examples && warning.starts_with("Example at line ") {
            continue;
        }
        eprintln!("{warning}")
    }
    if action == "inspect" || action == "docs" {
        if action == "docs" {
            println!("# {}\n", s.name)
        } else {
            println!("{label} (line {})", s.line)
        }
        let display = if action == "inspect" {
            s.display_rows()
        } else {
            None
        };
        if let (Some(rows), Some(sig)) = (display, s.signature.strip_suffix(" -> ?")) {
            println!(
                "{}{} -> {} (display only)\n{}",
                s.name,
                sig,
                data::row_type(rows),
                s.doc
            );
        } else {
            println!("{}{}\n{}", s.name, s.signature, s.doc);
        }
        requirements(&s);
        if action == "docs" {
            print_examples(&s, true)?;
        }
        if examples {
            static_tools::examples(&s, &target)?;
        }
        if s.requires_private_input {
            println!("\n{}\n", source::PRIVATE_INPUT_GUIDANCE);
        } else if s.fields.iter().any(|field| field.control == Some("file"))
            && s.fields.iter().all(|field| field.control.is_some())
        {
            println!("\n{}\nUse hug web --preview without importing. Run the live form only with trusted code.\n", docs::FILE_GUIDANCE);
        }
        if presentation {
            design::print_settings(&source::selected_text(&s))?;
        }
        if display.is_some_and(|rows| s.output_fields.is_none() || !rows.after.is_empty()) {
            data::print_rows(&s);
        } else if let Some(fields) = &s.output_fields {
            println!("\nPublic record fields before interface selection");
            if fields.is_empty() {
                println!("  (none)");
            }
            print_output_fields(fields, "");
            println!("Check registered outputs and table columns separately.");
            if !s.fields.is_empty() {
                println!("\nInputs");
            }
        }
        let selected = (!text.is_empty()).then(|| source::selected_text(&s));
        for f in &selected.as_ref().unwrap_or(&s).fields {
            println!(
                "  {}   {}   {}",
                f.name,
                f.control.unwrap_or("unresolved"),
                f.reason
            );
            if let Some(text) = &f.description {
                println!("    {text}");
            }
            if action == "inspect" {
                data::print_rules(f, "    ");
            }
        }
        if let Some(text) = &s.return_description {
            println!("Returns: {text}");
        }
        return Ok(0);
    }
    if ui {
        eprintln!("{label} (line {})", s.line)
    }
    if action == "test" && !interfaces {
        static_tools::companion_hint(&s, &target);
    }
    let mode = if interfaces {
        "interfaces"
    } else if ui {
        "ui"
    } else {
        &action
    };
    let worker_mode = if ui && (target == "." || target.ends_with(".py")) {
        if s.placeholder_line.is_some() {
            return Err("Implement the function before adding a form.".into());
        }
        "implicit-web"
    } else {
        mode
    };
    let mut cmd = command(
        &interpreter()?,
        worker_mode,
        &s.path,
        &s.name,
        s.script.as_ref(),
    )?;
    if run_help {
        print_examples(display_symbol, false)?;
        io::stdout().flush().map_err(|e| e.to_string())?;
    }
    if ui {
        form_examples(&mut cmd, display_symbol)?;
        if !text.is_empty() {
            let fields: Vec<_> = s.fields.iter().map(|field| &field.name).collect();
            cmd.env(
                "HUG_INTERNAL_SELECTED_TEXT",
                serde_json::json!([s.line, fields, text]).to_string(),
            );
        }
    }
    if matches!(mode, "run" | "ui" | "serve")
        && (!s.warnings.is_empty()
            || display_symbol
                .fields
                .iter()
                .any(|f| f.type_source == Some("adjacent")))
    {
        // Carry only public input shape across the worker boundary.
        // In particular, Literal annotations may contain application values.
        let fields: Vec<_> = display_symbol
            .fields
            .iter()
            .map(|field| {
                let kind = field.control.and_then(|control| {
                    if field.choices.is_empty() {
                        field.annotation.as_deref()
                    } else if control.starts_with("nullable_") {
                        Some("choices | None")
                    } else {
                        Some("choices")
                    }
                });
                (&field.name, field.binding, kind, field.required)
            })
            .collect();
        // Keep room for the rest of the environment on Windows.
        let encoded = serde_json::to_string(&fields).map_err(|e| e.to_string())?;
        if encoded.len() <= 8192 {
            cmd.env("HUG_INTERNAL_SIGNATURE", encoded);
        } else {
            eprintln!("Source signature too large to compare. Check the runtime inputs.");
        }
    }
    if no_open {
        cmd.arg("--no-open");
    }
    launch(cmd, args)
}

fn form_examples(cmd: &mut Command, symbol: &Symbol) -> Result<(), String> {
    if let Some(drafts) = form_inputs(symbol) {
        cmd.env("HUG_INTERNAL_EXAMPLES", drafts.to_string());
    }
    Ok(())
}

fn add_form_drafts(symbol: &Symbol, output: &mut serde_json::Value) {
    if symbol.public && symbol.warnings.is_empty() {
        if let Some(inputs) = form_inputs(symbol) {
            output["form_examples"] = inputs;
        }
    }
}

fn form_inputs(symbol: &Symbol) -> Option<serde_json::Value> {
    if !symbol.example_eligible {
        return None;
    }
    let catalog = available_examples(symbol).filter(|catalog| !catalog.cases.is_empty())?;
    // The form receives inputs only. Never pass an expected answer to the app.
    let drafts = serde_json::Value::Array(
        catalog
            .cases
            .iter()
            .map(|c| serde_json::json!({"name":c.example.name,"inputs":c.example.inputs}))
            .collect(),
    );
    if drafts.to_string().len() <= 8192 {
        Some(drafts)
    } else {
        eprintln!(
            "Examples exceed the 8 KiB interactive limit. Use hug inspect TARGET --examples."
        );
        None
    }
}

// Examples are optional for discovery and forms. A broken companion should
// prevent publication and explicit tests, while leaving ordinary help usable.
fn available_examples(symbol: &Symbol) -> Option<source::ExampleCatalog> {
    match source::read_examples(symbol) {
        Ok(catalog) if catalog.issues.is_empty() => Some(catalog),
        _ => {
            eprintln!(
                "Examples unavailable. Review hug inspect {} --examples.",
                symbol.name
            );
            None
        }
    }
}

fn print_examples(symbol: &Symbol, markdown: bool) -> Result<(), String> {
    if !symbol.example_eligible {
        return Ok(());
    }
    let Some(catalog) = available_examples(symbol) else {
        return Ok(());
    };
    // A literal can itself contain Markdown or backticks. Indent every example
    // as code when generating a guide. CLI help stays plain text.
    let prefix = if markdown && !catalog.cases.is_empty() {
        println!("\n## Examples\n");
        "    "
    } else {
        ""
    };
    for case in catalog.cases {
        let e = case.example;
        let inputs = serde_json::to_string(&e.inputs).map_err(|e| e.to_string())?;
        let outcome = match e.expectation {
            source::ExampleExpectation::Unspecified => String::new(),
            source::ExampleExpectation::Returns(value) => format!(
                "  Expected {}",
                serde_json::to_string(&value).map_err(|e| e.to_string())?
            ),
            source::ExampleExpectation::Raises(error) => format!("  Expected exception {error}"),
        };
        println!(
            "{prefix}{}  {inputs}{outcome}",
            e.name.as_deref().unwrap_or("Example")
        );
    }
    Ok(())
}

fn print_output_fields(fields: &[source::OutputField], prefix: &str) {
    for field in fields {
        println!("  {prefix}{}   {}", field.name, field.kind);
        if let Some(children) = &field.fields {
            print_output_fields(children, &format!("{prefix}{}.", field.name));
        }
    }
}

fn runtime_check(file: &Path, strict: bool, json: bool) -> Result<u8, String> {
    let path = file
        .canonicalize()
        .map_err(|e| format!("{}: {e}", file.display()))?;
    let metadata = source::script_metadata(&path)?;
    let flags = [strict.then_some("--strict"), json.then_some("--json")];
    worker(
        "check",
        &path,
        "",
        metadata.as_ref(),
        flags.into_iter().flatten().map(String::from),
    )
}

fn fixture_review(target: &str, options: Vec<String>) -> Result<u8, String> {
    let words: Vec<_> = options.iter().map(String::as_str).collect();
    let mut words = words;
    let failures =
        words.starts_with(&["--examples"]) && words.get(2) == Some(&"--include-failures");
    if failures {
        words.remove(2);
    }
    let examples = match words.as_slice() {
        ["--examples", adapters] => Some((*adapters, "text")),
        ["--examples", adapters, "--json"] => Some((*adapters, "json")),
        ["--examples", adapters, "--plan"]
        | ["--examples", adapters, "--plan", "--json"]
        | ["--examples", adapters, "--json", "--plan"] => Some((*adapters, "plan")),
        _ => None,
    };
    let selection = match words.as_slice() {
        _ if examples.is_some() => None,
        ["--json"] | ["--plan"] | ["--plan", "--json"] | ["--json", "--plan"] => None,
        ["--case", index, "--adapter", adapter, "--review", revision, "--json"] => {
            Some([*index, *adapter, *revision])
        }
        _ => return Err("Use --interfaces --examples all, --interfaces --json, --interfaces --plan or --interfaces --case N --adapter NAME --review REVISION --json.".into()),
    };
    let root = env::current_dir()
        .and_then(|p| p.canonicalize())
        .map_err(|e| e.to_string())?;
    let s = source::resolve(&root, target)?;
    // Older workers can treat unknown actions as application launches.
    // Dedicated modules fail before importing the target on those builds.
    let mut cmd = Command::new(interpreter()?);
    cmd.args(["-I", "-B", "-m"])
        .arg(if examples.is_some() {
            "hug._fixture_examples"
        } else if words == ["--json"] {
            "hug._fixture_report"
        } else if selection.is_some() {
            "hug._fixture_case"
        } else {
            "hug._fixture_plan"
        })
        .arg(&s.path)
        .arg(&s.name)
        .arg(env::current_exe().map_err(|e| e.to_string())?)
        .arg(PROTOCOL_TAG);
    if let Some(args) = selection {
        cmd.args(args);
    }
    if examples.is_some() || selection.is_some() || words == ["--json"] {
        cmd.arg(serde_json::to_string(&s.script).map_err(|e| e.to_string())?);
    }
    if let Some((adapters, mode)) = examples {
        cmd.args([adapters, mode]);
        if failures {
            cmd.arg("--include-failures");
        }
    }
    launch(cmd, std::iter::empty())
}

fn command(
    python: &Path,
    action: &str,
    path: &Path,
    name: &str,
    metadata: Option<&source::ScriptMetadata>,
) -> Result<Command, String> {
    let mut cmd = Command::new(python);
    cmd.env_remove("HUG_INTERNAL_PORT");
    cmd.env_remove("HUG_INTERNAL_CLI");
    cmd.env_remove("HUG_INTERNAL_STARTED");
    cmd.env_remove("HUG_INTERNAL_SIGNATURE");
    cmd.env_remove("HUG_INTERNAL_SELECTED_TEXT");
    cmd.env_remove("HUG_INTERNAL_EXAMPLES");
    cmd.env_remove("HUG_INTERNAL_LIBRARY");
    if action == "profile" {
        if let Ok(timestamp) = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH) {
            cmd.env("HUG_INTERNAL_STARTED", timestamp.as_nanos().to_string());
        }
    }
    if action == "interfaces" {
        cmd.env(
            "HUG_INTERNAL_CLI",
            env::current_exe().map_err(|e| e.to_string())?,
        );
    }
    cmd.args(["-I", "-B", "-m", "hug._worker", PROTOCOL_TAG, action])
        .arg(path)
        .arg(name);
    if let Some(script) = metadata {
        cmd.env(
            "HUG_INTERNAL_SCRIPT",
            serde_json::to_string(script).map_err(|e| e.to_string())?,
        );
    } else {
        cmd.env_remove("HUG_INTERNAL_SCRIPT");
    }
    Ok(cmd)
}

fn worker(
    action: &str,
    path: &Path,
    name: &str,
    metadata: Option<&source::ScriptMetadata>,
    args: impl Iterator<Item = String>,
) -> Result<u8, String> {
    let python = interpreter()?;
    let cmd = command(&python, action, path, name, metadata)?;
    launch(cmd, args)
}

fn launch(mut cmd: Command, args: impl Iterator<Item = String>) -> Result<u8, String> {
    cmd.args(args);
    #[cfg(unix)]
    let error = {
        use std::os::unix::process::CommandExt;
        cmd.exec()
    };
    #[cfg(not(unix))]
    let error = match cmd.status() {
        Ok(status) => return Ok(status.code().unwrap_or(1) as u8),
        Err(error) => error,
    };
    Err(format!(
        "Cannot run {}: {error}. Check HUG_PYTHON.",
        Path::new(cmd.get_program()).display(),
    ))
}

fn main() -> ExitCode {
    match dispatch() {
        Ok(code) => code.into(),
        Err(e) => {
            eprintln!("hug: {e}");
            2.into()
        }
    }
}
