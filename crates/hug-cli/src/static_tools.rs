//! Import-free command reports. Checks are also available to Rust callers.
use hug_source::{self as source, ExampleExpectation, ExampleValue, Symbol};
use serde_json::json;
use std::{env, path::Path};

const CHECK: &str = "Usage: hug check [--strict] [--json] [--stdin | --runtime | --examples] FILE.py
Use hug check [FILE.py | .] --readability [--json] for offline review questions.
Check syntax, exports, duplicate functions, discarded registrations, literal routes and hug.form fields.
For imported functions use both calls, e.g. hug.ui(\"/calculator\")(calculate_shipping).
Source checks recognize direct hug.<name> declarations without running Python.
Saved files can check form fields against a directly imported sibling function.
--stdin reads unsaved UTF-8 source (up to 16 MiB). FILE.py is a label only.
--examples also validates saved companions for public functions without importing code.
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
    let mut examples = false;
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
            "--examples" if checking && !examples => examples = true,
            "." if !checking && target.is_none() => target = Some(arg),
            file if target.is_none() && !file.starts_with('-') && file.ends_with(".py") => {
                target = Some(arg)
            }
            _ => return Err(format!("Unexpected argument {arg:?}.\n{help}")),
        }
    }
    if checking {
        let file = Path::new(target.as_deref().ok_or(CHECK)?);
        if examples && (stdin || runtime) {
            return Err("Use --examples on a saved file without --stdin or --runtime.".into());
        }
        if runtime && stdin {
            return Err(
                "Choose either --stdin or --runtime. Unsaved code cannot be imported.".into(),
            );
        }
        if runtime {
            return super::runtime_check(file, strict, json);
        }
        let buffer = stdin.then(super::lsp::read_stdin).transpose()?;
        let (findings, compositions) = source::check_report(file, buffer.as_deref(), examples)?;
        report(findings, compositions, strict, json, examples)
    } else {
        let root = env::current_dir()
            .and_then(|p| p.canonicalize())
            .map_err(|e| e.to_string())?;
        list(&root, target.as_deref().unwrap_or("."), json, false)
    }
}

pub fn list(root: &Path, target: &str, json: bool, form_drafts: bool) -> Result<u8, String> {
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
                if form_drafts {
                    super::add_form_drafts(s, &mut value);
                }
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

fn report(
    findings: Vec<source::Diagnostic>,
    compositions: Vec<source::CheckedComposition>,
    strict: bool,
    json: bool,
    examples: bool,
) -> Result<u8, String> {
    let failed = findings
        .iter()
        .any(|d| d.severity == "error" || (strict && d.severity == "unresolved"));
    let scope = if examples {
        "Checked source and matching public example companions. No examples were run."
    } else {
        "Checked source only. Imports, permissions and runtime registrations were not verified."
    };
    if json {
        let mut report =
            json!({"version": 1, "evidence":"source", "scope":scope, "diagnostics": findings});
        if !compositions.is_empty() {
            report["compositions"] = json!(compositions);
        }
        println!("{report}");
    } else {
        for review in compositions {
            println!(
                "{}",
                review.composition.describe(&review.name, &review.signature)
            );
        }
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

pub(super) fn literal(value: &ExampleValue) -> String {
    match value {
        ExampleValue::Null => "None".into(),
        ExampleValue::Bool(true) => "True".into(),
        ExampleValue::Bool(false) => "False".into(),
        ExampleValue::Int(n) => n.to_string(),
        ExampleValue::Float(n) => format!("{n:?}"),
        ExampleValue::Text(s) => serde_json::to_string(s).unwrap(),
    }
}

pub(super) fn typed_literal(
    value: &ExampleValue,
    kind: Option<&str>,
    annotation: Option<&str>,
) -> String {
    let text = literal(value);
    match kind {
        Some("enum") => format!(
            "{}({text})",
            annotation.unwrap_or_default().trim_end_matches(" | None")
        ),
        Some("decimal") => format!("Decimal({text})"),
        Some("date") => format!("date.fromisoformat({text})"),
        _ => text,
    }
}

pub(super) fn example_call(symbol: &Symbol, example: &source::Example) -> String {
    // Use signature order and omit every argument left to a default.
    let args = symbol
        .fields
        .iter()
        .filter_map(|field| {
            let value = typed_literal(
                example.inputs.get(&field.name)?,
                example.typed.get(&field.name).copied(),
                field.annotation.as_deref(),
            );
            Some(if field.binding == "positional_only" {
                value
            } else {
                format!("{}={value}", field.name)
            })
        })
        .collect::<Vec<_>>()
        .join(", ");
    format!("{}({args})", symbol.name)
}

pub(super) fn command_word(value: &str) -> Option<String> {
    if !value
        .bytes()
        .all(|c| c.is_ascii_alphanumeric() || b"._-:/ ".contains(&c))
    {
        return None;
    }
    Some(if value.contains(' ') {
        format!("\"{value}\"")
    } else {
        value.to_owned()
    })
}

pub(super) fn companion_hint(symbol: &Symbol, target: &str) {
    if symbol.example_eligible
        && symbol
            .path
            .with_extension(format!("{}.examples.json", symbol.name))
            .symlink_metadata()
            .is_ok_and(|m| m.is_file())
    {
        let target = command_word(target).unwrap_or_else(|| "TARGET".into());
        eprintln!("Companion cases are separate. Review with hug inspect {target} --examples, then run hug test {target} --example NAME_OR_ID.");
    }
}

pub(super) fn examples(symbol: &Symbol, target: &str) -> Result<(), String> {
    let catalog = source::read_examples(symbol)?;
    println!("Examples from source. No application code ran. Live signatures may differ.");
    for issue in &catalog.issues {
        println!("  {issue}");
    }
    if !catalog.issues.is_empty() {
        println!("  Repair these issues before selecting a case.");
    }
    if catalog.cases.is_empty() && catalog.issues.is_empty() {
        if symbol.example_eligible {
            println!("  No examples found. Add a literal doctest or @hug.example.");
        } else {
            println!("  Choose an unregistered public function with nonsensitive scalar inputs.");
        }
    }
    // Direct replay validates the Python declaration alone. Offer the
    // import-free interface plan for assertions that depend on a stub.
    let adjacent = symbol
        .fields
        .iter()
        .any(|f| f.type_source == Some("adjacent"));
    if adjacent
        && catalog.issues.is_empty()
        && catalog
            .cases
            .iter()
            .any(|case| matches!(case.example.expectation, ExampleExpectation::Returns(_)))
    {
        let target = command_word(target).unwrap_or_else(|| "TARGET".into());
        println!("  Review return assertions with the adjacent stub: hug test {target} --interfaces --examples all --plan");
    }
    // A companion id can match another label. Never suggest an ambiguous command.
    let mut selectors = std::collections::HashMap::new();
    for case in &catalog.cases {
        for key in case
            .example
            .name
            .iter()
            .filter(|name| **name != case.id)
            .chain([&case.id])
        {
            *selectors.entry(key).or_insert(0) += 1;
        }
    }
    for case in &catalog.cases {
        let e = &case.example;
        let origin = match e.source {
            "decorator" => "Python decorator",
            "doctest" => "Python doctest",
            _ => "Companion file",
        };
        if let Some(label) = &e.name {
            println!("\n  {label} ({origin}, id {})", case.id);
        } else {
            println!("\n  {origin} (id {})", case.id);
        }
        println!("    {}", example_call(symbol, e));
        match &e.expectation {
            ExampleExpectation::Unspecified => {
                println!("    Inputs only. Add an expectation to test this case.");
                continue;
            }
            ExampleExpectation::Returns(value) => {
                println!(
                    "    Expected result {}",
                    typed_literal(value, e.typed_return, symbol.return_type.as_deref())
                )
            }
            ExampleExpectation::Raises(name) => println!("    Expected exception {name}"),
        }
        if adjacent || !catalog.issues.is_empty() {
            continue;
        }
        let mut keys = [e.name.as_ref(), Some(&case.id)];
        if e.source == "companion" {
            keys.reverse(); // Companion ids survive label edits.
        }
        let selector = keys
            .into_iter()
            .flatten()
            .filter(|key| selectors[*key] == 1)
            .find_map(|key| command_word(key));
        match (command_word(target), selector) {
            (Some(target), Some(selector)) => {
                println!("    hug test {target} --example {selector}")
            }
            (_, None) => {
                println!("    Resolve ambiguous names and ids before selecting this case.")
            }
            _ => println!("    Run hug test TARGET --example NAME_OR_ID with your quoted target."),
        }
    }
    println!();
    Ok(())
}
