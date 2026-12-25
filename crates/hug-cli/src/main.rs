#![forbid(unsafe_code)]
mod static_tools;
use hug_source::{self as source, Symbol};
use std::{
    env,
    io::{self, IsTerminal, Write},
    path::{Path, PathBuf},
    process::{Command, ExitCode},
};

const VERSION: &str = env!("CARGO_PKG_VERSION");
const HELP: &str = "Hug · turn a Python function into a tool

Usage: hug <command> [options] <name | file.py:name | module.name>

  serve      Serve a local JSON POST endpoint and /openapi.json
  list       Find public functions without importing the project
  check      Check a Python file for interface mistakes (--strict, --json)
  inspect    Read a signature without importing the project (--json)
  docs       Print a function reference as Markdown
  test       Run only examples written in the selected function's docstring
  run        Run a command with positional arguments and named options
  ui         Open a local form (--no-open to print the URL only)

Try this in file.py:

  def double(number: int):
      return number * 2

  hug inspect double
  hug run double 21
  hug ui double
  hug serve double

Only run or open trusted files. Importing them can execute Python code.
Use HUG_PYTHON to select an interpreter with Hug installed.";

fn location(root: &Path, s: &Symbol) -> String {
    format!(
        "{}:{}",
        s.path.strip_prefix(root).unwrap_or(&s.path).display(),
        s.name
    )
}

fn requirements(s: &Symbol) {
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

fn pick(root: &Path, target: &str) -> Result<Symbol, String> {
    let mut options = match target {
        "." => source::discover(root)?,
        f if f.ends_with(".py") => source::discover_file(root, Path::new(f))?,
        _ => source::candidates(root, target)?,
    };
    if options.len() == 1 {
        return Ok(options.remove(0));
    }
    if options.is_empty() {
        return Err("No public functions found.".into());
    }
    let mut message = String::from("Choose a function:");
    for (i, s) in options.iter().enumerate() {
        message.push_str(&format!(
            "\n  {}  {} (line {})",
            i + 1,
            location(root, s),
            s.line
        ));
    }
    if !io::stdin().is_terminal() {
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

fn dispatch() -> Result<u8, String> {
    let mut args = env::args().skip(1).peekable();
    let action = args.next().unwrap_or_default();
    match action.as_str() {
        "" | "--help" | "-h" | "help" => {
            println!("{HELP}");
            return Ok(0);
        }
        "--version" | "-V" => {
            println!("hug {VERSION}");
            return Ok(0);
        }
        "check" | "list" => return static_tools::run(&action, args),
        "inspect" | "docs" | "run" | "ui" | "serve" | "test" => {}
        _ => return Err(format!("Unknown command {action:?}. Try hug --help.")),
    }
    let mut no_open = action == "ui" && args.next_if(|a| a == "--no-open").is_some();
    let target = args
        .next()
        .ok_or_else(|| format!("Missing function. Try hug {action} file.py:double"))?;
    if target == "--help" || target == "-h" {
        println!("{HELP}");
        if action == "ui" {
            println!("\nUsage: hug ui [--no-open] TARGET\nFor an untyped helper, write a typed wrapper such as:\n\n  def clean(text: str):\n      return helper(text)");
        }
        return Ok(0);
    }
    if action == "ui" && !no_open {
        no_open = args.next_if(|a| a == "--no-open").is_some();
    }
    let json = action == "inspect" && args.next_if(|a| a == "--json").is_some();
    if action != "run" && args.peek().is_some() {
        return Err("Unexpected argument. Try hug --help.".into());
    }
    let root = env::current_dir()
        .and_then(|p| p.canonicalize())
        .map_err(|e| e.to_string())?;
    if action == "inspect" && (target == "." || target.ends_with(".py")) {
        return static_tools::list(&root, &target, json);
    }
    let s = match action.as_str() {
        "ui" => pick(&root, &target)?,
        "docs" | "serve" | "test" => source::resolve(&root, &target)?,
        _ => source::resolve_local(&root, &target)?,
    };
    let label = location(&root, &s);
    if json {
        let mut output = serde_json::to_value(&s).map_err(|e| e.to_string())?;
        output["target"] = label.into();
        output["version"] = 1.into();
        println!("{output}");
        return Ok(0);
    }
    for warning in &s.warnings {
        eprintln!("{warning}")
    }
    if action == "inspect" || action == "docs" {
        if action == "docs" {
            println!("# {}\n", s.name)
        } else {
            println!("{label} (line {})", s.line)
        }
        println!("{}{}\n{}", s.name, s.signature, s.doc);
        requirements(&s);
        for f in &s.fields {
            println!(
                "  {}   {}   {}",
                f.name,
                f.control.unwrap_or("unresolved"),
                f.reason
            )
        }
        return Ok(0);
    }
    if action == "ui" {
        eprintln!("{label} (line {})", s.line)
    }
    let python = interpreter()?;
    let mut cmd = Command::new(&python);
    cmd.args(["-I", "-B", "-m", "hug._worker", VERSION, &action])
        .arg(s.path)
        .arg(s.name);
    if let Some(script) = &s.script {
        cmd.env(
            "HUG_INTERNAL_SCRIPT",
            serde_json::to_string(script).map_err(|e| e.to_string())?,
        );
    } else {
        cmd.env_remove("HUG_INTERNAL_SCRIPT");
    }
    if no_open {
        cmd.arg("--no-open");
    }
    cmd.args(args);
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        Err(format!(
            "Cannot run {}: {}. Check HUG_PYTHON.",
            python.display(),
            cmd.exec()
        ))
    }
    #[cfg(not(unix))]
    Ok(cmd
        .status()
        .map_err(|e| format!("Cannot run {}: {e}", python.display()))?
        .code()
        .unwrap_or(1) as u8)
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
