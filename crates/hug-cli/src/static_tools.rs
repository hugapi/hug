//! Import-free command reports. Checks are also available to Rust callers.
use hug_source as source;
use serde_json::json;
use std::{env, path::Path};

const CHECK: &str = "Usage: hug check [--strict] [--json] [--stdin | --runtime] FILE.py
Check syntax, exports, duplicate functions, discarded registrations, literal routes and hug.form fields.
For imported functions use both calls, e.g. hug.ui(\"/calculator\")(calculate_shipping).
Source checks recognize direct hug.<name> declarations without running Python.
Saved files can check form fields against a directly imported sibling function.
--stdin reads unsaved UTF-8 source (up to 16 MiB). FILE.py is a label only.
--runtime imports trusted code to check final registrations without invoking handlers.
Exit 1 for errors, or for unresolved findings with --strict. Exit 2 for usage errors.";
const LIST: &str = "Usage: hug list [--json] [FILE.py | .]
List public functions and class declarations without importing them. Defaults to the current tree.";

pub fn run(action: &str, args: impl Iterator<Item = String>) -> Result<u8, String> {
    let checking = action == "check";
    let help = if checking { CHECK } else { LIST };
    let mut target = None;
    let mut json = false;
    let mut strict = false;
    let mut stdin = false;
    let mut runtime = false;
    for arg in args {
        match arg.as_str() {
            "-h" | "--help" => {
                println!("{help}");
                return Ok(0);
            }
            "--json" if !json => json = true,
            "--strict" if checking && !strict => strict = true,
            "--stdin" if checking && !stdin => stdin = true,
            "--runtime" if checking && !runtime => runtime = true,
            "." if !checking && target.is_none() => target = Some(arg),
            file if target.is_none() && !file.starts_with('-') && file.ends_with(".py") => {
                target = Some(arg)
            }
            _ => return Err(format!("Unexpected argument {arg:?}.\n{help}")),
        }
    }
    if checking {
        let file = Path::new(target.as_deref().ok_or(CHECK)?);
        if runtime && stdin {
            return Err(
                "Choose either --stdin or --runtime. Unsaved code cannot be imported.".into(),
            );
        }
        if runtime {
            return super::runtime_check(file, strict, json);
        }
        let findings = if stdin {
            super::lsp::check_stdin(file)?
        } else {
            source::check(file)?
        };
        report(findings, strict, json)
    } else {
        let root = env::current_dir()
            .and_then(|p| p.canonicalize())
            .map_err(|e| e.to_string())?;
        list(&root, target.as_deref().unwrap_or("."), json)
    }
}

pub fn list(root: &Path, target: &str, json: bool) -> Result<u8, String> {
    let source::Inventory {
        functions: symbols,
        classes,
    } = source::inventory(root, (target != ".").then(|| Path::new(target)))?;
    let file = |c: &source::ClassDeclaration| {
        c.path
            .strip_prefix(root)
            .unwrap_or(&c.path)
            .display()
            .to_string()
    };
    if json {
        let functions: Vec<_> = symbols
            .iter()
            .map(|s| {
                let mut value = json!(s);
                value["target"] = super::location(root, s).into();
                value
            })
            .collect();
        let declarations = classes
            .iter()
            .map(|c| json!({"name":c.name,"line":c.line,"file":file(c),"evidence":"source"}))
            .collect::<Vec<_>>();
        println!(
            "{}",
            json!({"version": 1, "functions": functions,"classes":declarations})
        );
    } else {
        if symbols.is_empty() {
            println!("No public functions found. Check __all__ and names beginning with _.");
        }
        if !classes.is_empty() {
            println!("Classes (source references only)");
            for c in &classes {
                println!("  {}  class {} (line {})", file(c), c.name, c.line);
            }
            if !symbols.is_empty() {
                println!("Functions");
            }
        }
        for s in &symbols {
            println!(
                "{}{} (line {})  {}",
                super::location(root, s),
                s.signature,
                s.line,
                s.doc
            );
            super::requirements(s);
            for warning in &s.warnings {
                eprintln!("{warning}");
            }
        }
    }
    Ok(0)
}

fn report(findings: Vec<source::Diagnostic>, strict: bool, json: bool) -> Result<u8, String> {
    let failed = findings
        .iter()
        .any(|d| d.severity == "error" || (strict && d.severity == "unresolved"));
    let scope =
        "Checked source only. Imports, permissions and runtime registrations were not verified.";
    if json {
        println!(
            "{}",
            json!({"version": 1, "evidence":"source", "scope":scope, "diagnostics": findings})
        );
    } else {
        for d in &findings {
            let span = &d.span;
            eprintln!(
                "{}:{}:{}-{}:{}  {} {}\n  {}\n  {}",
                span.file,
                span.line,
                span.column,
                span.end_line,
                span.end_column,
                d.code,
                d.severity,
                d.reason,
                d.correction
            );
            if let Some(r) = &d.related {
                eprintln!(
                    "  Related declaration at {}:{}:{}-{}:{}",
                    r.file, r.line, r.column, r.end_line, r.end_column
                );
            }
        }
        eprintln!("{scope} No application code ran.");
    }
    Ok(u8::from(failed))
}
