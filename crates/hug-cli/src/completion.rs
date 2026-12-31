//! Offer inert words only. A completion request never imports or runs Python.
use std::{
    collections::{BTreeMap, BTreeSet},
    env,
    path::Path,
};

const USAGE: &str = "Usage: hug completion bash|zsh|fish|powershell
Print a shell completion function. Load it for this shell with:
  source <(hug completion bash)
Suggest public functions, options and simple Literal choices without imports.
For a named choice, try Tab after --speed=e or --speed e.";

pub fn run(args: impl Iterator<Item = String>) -> Result<u8, String> {
    let args: Vec<_> = args.collect();
    match args.split_first() {
        Some((cmd, [])) if cmd == "bash" => print!("{}", hug_launch::completion::BASH),
        Some((cmd, [])) if cmd == "--stdin" => return complete_stdin(false, false),
        Some((cmd, [flag])) if cmd == "--stdin" && flag == "--descriptions" => {
            return complete_stdin(false, true)
        }
        Some((cmd, [flag])) if cmd == "--stdin" && flag == "--extensions" => {
            return complete_stdin(true, false)
        }
        Some((cmd, [])) if matches!(cmd.as_str(), "zsh" | "fish" | "powershell") => {
            println!(
                "{}",
                hug_launch::completion::script(cmd, "hug", "null").unwrap()
            );
        }
        Some((cmd, [])) if cmd == "-h" || cmd == "--help" => println!("{USAGE}"),
        Some((cmd, words)) if cmd == "--" && (1..=7).contains(&words.len()) => {
            let (prefix, context) = words.split_last().unwrap();
            let root = env::current_dir()
                .and_then(|p| p.canonicalize())
                .map_err(|e| e.to_string())?;
            for candidate in suggestions(&root, context, prefix) {
                if candidate.starts_with(prefix) && candidate.split('=').all(inert) {
                    println!("{candidate}");
                }
            }
        }
        _ => return Err(USAGE.into()),
    }
    Ok(0)
}

fn inert(word: &str) -> bool {
    !word.is_empty()
        && word
            .chars()
            .all(|c| c.is_alphanumeric() || "_-.".contains(c))
}

/// Include every spelling for a known named input in completion and offline docs.
pub(crate) fn named_flags(field: &hug_source::StaticField) -> Vec<String> {
    let flag = field.name.replace('_', "-");
    let mut flags = vec![format!("--{flag}")];
    if matches!(field.control, Some("checkbox" | "nullable_checkbox")) {
        flags.push(format!("--no-{flag}"));
    }
    if field.nullable() {
        flags.push(format!("--null-{flag}"));
    }
    flags
}

fn operation(name: &str) -> bool {
    name.chars().count() <= 128
        && name.starts_with(char::is_alphabetic)
        && name.chars().all(|c| c.is_alphanumeric() || c == '_')
}

fn suggestions(root: &Path, context: &[String], prefix: &str) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    let mut add = |words: &str| out.extend(words.split_whitespace().map(String::from));
    let Some(command) = context.first() else {
        return super::COMMANDS
            .lines()
            .filter_map(|line| line.split_whitespace().next().map(String::from))
            .collect();
    };
    let target = context.get(1).map(String::as_str);
    let action = command.as_str();
    if matches!(action, "init" | "agents") {
        if action == "agents" && target.is_none() {
            add("init check update instructions");
        } else if context.last().is_some_and(|s| s == "--target") {
            add("agents claude skill claude-skill");
        } else if target != Some("instructions") {
            if action == "init" {
                add("--agents");
            }
            add("--target --dry-run --diff");
        }
        return out;
    }
    if action == "mcp" && context.iter().any(|s| s == "--development") {
        add("--allow");
        return out;
    }
    if action == "extensions" && target.is_none() {
        add("list inspect check new stubs docs completion");
        return out;
    }
    if action == "extensions" && target == Some("completion") && context.len() == 2 {
        add("bash zsh fish powershell");
        return out;
    }
    if action == "run"
        && target.is_some_and(|t| root.join(t).is_dir())
        && !context.iter().any(|s| s.starts_with("--"))
    {
        return super::project::commands(&root.join(target.unwrap()), &context[2..])
            .unwrap_or_default();
    }
    let client = matches!(action, "run" | "ui" | "web" | "test" | "inspect");
    let lifecycle = matches!(action, "deploy" | "status" | "rollback" | "undeploy");
    let aws = context.iter().any(|word| word == "--aws");
    if (client && (aws || context.iter().any(|word| word == "--on"))) || (lifecycle && aws) {
        if aws {
            add("--account --profile --region --function");
        }
        if client && action != "test" {
            add("--remote-only");
        }
        match action {
            "deploy" => add("--build --module --plan --role --wheel"),
            "rollback" | "undeploy" => add("--plan"),
            "inspect" => add("--json"),
            "web" => add("--no-open"),
            "test" => add("--example"),
            _ => {}
        }
        out.retain(|word| !context.contains(word));
        return out;
    }
    if let ("run", Some(file)) = (action, target) {
        if file.ends_with(".py") && (context.len() > 2 || !prefix.starts_with('-')) {
            return file_commands(root, Path::new(file), &context[2..], prefix);
        }
    }
    if matches!(action, "run" | "serve" | "ui" | "web" | "tui" | "mcp")
        && target.is_some_and(|n| n.ends_with(".py"))
        && prefix.starts_with('-')
    {
        if !context.iter().any(|word| word == "--explicit") {
            add("--explicit");
        }
        if !context.iter().any(|word| word == "--preview") {
            add("--preview");
        }
    }
    match (action, target) {
        (_, Some(name)) if lifecycle && operation(name) => add("--aws"),
        ("serve", Some(name)) if operation(name) => add("--socket"),
        ("completion", None) => add("bash zsh fish powershell"),
        ("run", Some(name)) if !name.ends_with(".py") && prefix.starts_with('-') => {
            add("--help");
            if operation(name) {
                add("--on --aws");
            }
            if let Ok(symbol) = hug_source::resolve(root, name) {
                if !temporary(&symbol, false) {
                    return BTreeSet::new();
                }
                for field in symbol.fields {
                    if field.control.is_none() || !field.named() {
                        continue;
                    }
                    let flags = named_flags(&field);
                    if let Some((option, _)) = prefix.split_once('=') {
                        if option == flags[0]
                            && matches!(field.control, Some("select" | "nullable_select"))
                        {
                            out.extend(
                                field
                                    .choices
                                    .into_iter()
                                    .filter(|v| inert(v))
                                    .map(|v| format!("{option}={v}")),
                            );
                        }
                        continue;
                    }
                    out.extend(flags);
                }
            }
        }
        ("inspect", Some("--runtime")) => match &context[2..] {
            [file] if file.ends_with(".py") => add("--json --openapi"),
            [file, name] if file.ends_with(".py") && !name.starts_with('-') => {
                add("--json --openapi --data")
            }
            [_, _, flag] if flag == "--data" => add("--json"),
            _ => {}
        },
        ("inspect", Some(file)) if file.ends_with(".py") => match &context[2..] {
            [] => add("--data --json --layout"),
            [flag] if flag == "--json" => add("--data --layout"),
            [flag] if flag == "--layout" || flag == "--data" => add("--json"),
            _ => {}
        },
        ("inspect", Some(_)) if context.iter().any(|v| v == "--data") => {
            if !context.iter().any(|v| v == "--json") {
                add("--json");
            }
        }
        ("inspect", Some(name)) => {
            if name != "." && context[2..].iter().all(|f| f == "--json") {
                add("--data");
            }
            add("--json --presentation --against --examples");
            if operation(name) {
                add("--on --aws");
            }
        }
        ("library", None) => add("--builtins --search"),
        ("library", Some("--search")) => {
            if context.len() > 2 {
                add("--json --root");
            }
        }
        ("library", Some("--builtins")) => match &context[2..] {
            [] => add("--trust-interpreter --json"),
            [flag] if flag == "--trust-interpreter" => add("--json"),
            [flag] if flag == "--json" => add("--trust-interpreter"),
            _ => {}
        },
        ("library", Some(_)) => {
            let args = &context[2..];
            let has = |flag: &str| args.iter().any(|arg| arg == flag);
            if args.last().is_some_and(|arg| arg == "--root") {
                return out;
            }
            if !has("--json") {
                add("--json");
            }
            if has("--forms") {
                return out;
            }
            if args.is_empty() || args == ["--json"] {
                add("--forms --source-only");
            }
            if !has("--root") && !has("--builtin") {
                add("--root");
            }
            if has("--source-only") {
                if !has("--only") {
                    add("--only");
                }
                return out;
            }
            if !has("--project") && !has("--only") {
                if !has("--inspect")
                    && !has("--trust-library")
                    && !has("--builtin")
                    && !has("--library-review")
                {
                    add("--project --only");
                }
                if !has("--inspect") {
                    add("--inspect");
                }
                if !has("--trust-library") {
                    add("--trust-library");
                }
                if !has("--root") && !has("--builtin") {
                    add("--builtin");
                }
            }
        }
        ("profile", Some(_)) => add("--export"),
        ("start", Some(_)) => add("--origin --socket"),
        ("test", Some(name)) if context.get(2).is_some_and(|arg| arg == "--example") => {
            if context.len() >= 4 && !context[4..].iter().any(|arg| arg == "--json") {
                add("--json");
                if operation(name) {
                    add("--on --aws");
                }
            }
        }
        ("test", Some(_)) if context.get(2).is_some_and(|arg| arg == "--interfaces") => {
            match &context[3..] {
                [] => add("--case --examples --plan --json"),
                [flag] if flag == "--examples" => {
                    add("all python cli tui flutter flutter_web http mcp browser native")
                }
                [flag, _] if flag == "--examples" => add("--plan --json"),
                [flag, _, adapter] if flag == "--case" && adapter == "--adapter" => {
                    add("python cli tui flutter flutter_web http mcp browser native")
                }
                [flag, _] if flag == "--case" => add("--adapter"),
                [flag] if flag == "--plan" => add("--json"),
                _ => {}
            }
        }
        ("test", Some(name)) => {
            add("--interfaces --example");
            if operation(name) {
                add("--on --aws");
            }
        }
        ("docs", Some("--manual")) => add("--build --no-open"),
        ("docs", Some(file)) if file.ends_with(".py") => match &context[2..] {
            [] => add("--commands"),
            [flag, rest @ ..] if flag == "--commands" && rest.len() % 2 == 0 => {
                for option in ["--name", "--title", "--output"] {
                    if !rest.iter().any(|word| word == option) {
                        add(option);
                    }
                }
            }
            _ => {}
        },
        ("docs", Some(".")) => add("--build --examples --explain --no-open"),
        ("example", Some(_)) if context.len() == 2 => {
            add("--tui");
            add("--ui");
        }
        ("mcp", None) if prefix.starts_with('-') => {
            add("--development --extension --preview --explicit")
        }
        ("mcp" | "example" | "review", None) => targets(root, &mut out, Targets::Endpoints),
        ("adapt", Some(_)) => {
            let args = &context[2..];
            match args.last().map(String::as_str) {
                Some("--bytes") => add("ascii hex utf-8"),
                Some("--result") => add("array columns items text"),
                Some("--output" | "--overload" | "--field" | "--json-input") => {}
                _ => {
                    if args.iter().any(|arg| arg == "--guide") {
                        for flag in ["--construct", "--design", "--output", "--overload"] {
                            if !args.iter().any(|arg| arg == flag) {
                                add(flag);
                            }
                        }
                        return out;
                    }
                    if !args.iter().any(|arg| {
                        matches!(
                            arg.as_str(),
                            "--preview"
                                | "--json-input"
                                | "--required-only"
                                | "--field"
                                | "--bytes"
                                | "--result"
                        )
                    }) {
                        add("--guide");
                    }
                    if !args
                        .iter()
                        .any(|arg| matches!(arg.as_str(), "--preview" | "--design"))
                    {
                        add("--preview --design");
                    }
                    add("--json-input");
                    for flag in ["--construct", "--output", "--overload", "--required-only"] {
                        if !args.iter().any(|value| value == flag) {
                            add(flag);
                        }
                    }
                    if !args
                        .iter()
                        .any(|arg| matches!(arg.as_str(), "--bytes" | "--result" | "--field"))
                    {
                        add("--bytes --result --field");
                    }
                }
            }
        }
        ("mcp", Some(_)) => add("--preview --tool --explicit"),
        ("tui", _) => {
            if target.is_none() {
                add("--page --sign-in --project-browser . stdlib");
                targets(root, &mut out, Targets::FormsAndPages);
            } else if let [_, flag, route] = context {
                if flag == "--page" && route.starts_with('/') {
                    targets(root, &mut out, Targets::FormsAndPages);
                }
            }
        }
        ("ui" | "web" | "design", _) => {
            let ui = command != "design";
            let browser = command == "web";
            let args = &context[1..];
            let flutter = ui && args.first().is_some_and(|f| f == "--flutter");
            let html = browser && args.first().is_some_and(|f| f == "--html");
            if ui && args.is_empty() {
                add("--flutter --project-browser stdlib");
                if browser {
                    add("--html");
                }
            }
            let args = if html || flutter { &args[1..] } else { args };
            let mut words = args.iter();
            let mut is_file = None;
            let mut flags = BTreeSet::new();
            // Browser-only launch, with optional navigation to a fixed page.
            if browser {
                flags.insert("--web");
            }
            while let Some(arg) = words.next() {
                match arg.as_str() {
                    "--project-browser" if ui && !html && !flutter => {}
                    "--package" if ui && words.next().is_some() => {}
                    "--page" if ui => {
                        if !words.next().is_some_and(|path| {
                            hug_core::route::parameters(path).is_ok_and(|args| args.is_empty())
                        }) {
                            return out;
                        }
                    }
                    "--sign-in" if command == "ui" => {}
                    "--preview" if ui => {}
                    "--native" | "--web" | "--no-open" => {}
                    name if !name.starts_with('-') && is_file.is_none() => {
                        is_file = Some(name.ends_with(".py"));
                        continue;
                    }
                    _ => return out,
                }
                if !flags.insert(arg.as_str()) {
                    return out;
                }
            }
            let has = |flag: &str| flags.contains(flag);
            if has("--project-browser") {
                if flags.iter().any(|flag| {
                    !matches!(*flag, "--project-browser" | "--package")
                        && !(browser && matches!(*flag, "--web" | "--no-open"))
                }) {
                    return out;
                }
                if !has("--package") {
                    add("--package");
                }
                if browser && !has("--no-open") {
                    add("--no-open");
                }
                if is_file.is_none() {
                    add(".");
                }
                return out;
            }
            if has("--package") {
                return out;
            }
            let page = has("--page") || has("--sign-in");
            let native = has("--native") || (page && !browser);
            let web = has("--web") || has("--no-open") || has("--preview");
            if (native && web) || (page && (is_file == Some(false) || has("--preview"))) {
                return out;
            }
            if flutter {
                if (browser && flags.len() == 1) || (!browser && flags.is_empty()) {
                    if browser {
                        out.insert("--no-open".into());
                    }
                } else if !(browser && flags.len() == 2 && has("--no-open")) {
                    return out;
                }
                if is_file.is_none() && !prefix.starts_with('-') {
                    out.insert(".".into());
                    targets(root, &mut out, Targets::FormsAndPages);
                }
                return out;
            }
            if ui
                && args.iter().any(|arg| operation(arg))
                && (flags.is_empty() || (browser && !page && !native && !has("--preview")))
            {
                add("--on --aws");
            }
            let native_page = ui && !web && is_file != Some(false);
            let browser_page = browser && !has("--preview") && is_file != Some(false);
            for (flag, allowed) in [
                ("--native", !web),
                ("--web", !native),
                ("--no-open", !native),
                ("--preview", ui && !native && !page),
                ("--page", native_page || browser_page),
                ("--sign-in", native_page),
            ] {
                if allowed && !has(flag) {
                    out.insert(flag.to_owned());
                }
            }
            if is_file.is_none() && !prefix.starts_with('-') {
                if !ui {
                    out.insert(".".into());
                }
                let mode = if page {
                    Targets::Pages
                } else if !ui || has("--preview") {
                    Targets::Functions
                } else if has("--no-open") && !has("--web") {
                    Targets::Forms
                } else {
                    Targets::FormsAndPages
                };
                targets(root, &mut out, mode);
            }
        }
        ("inspect" | "run" | "docs" | "serve" | "deploy" | "test" | "dev", None) => {
            if command == "inspect" {
                add("--runtime");
            }
            if command == "docs" {
                add(". --manual");
            }
            if !prefix.starts_with('-') {
                let mode = match command.as_str() {
                    "run" => Targets::Commands,
                    "serve" | "deploy" => Targets::Endpoints,
                    "dev" => Targets::WebApps,
                    _ => Targets::Functions,
                };
                targets(root, &mut out, mode);
            }
        }
        ("check", None) => add("--examples --json --stdin --strict --runtime --readability"),
        ("check", Some(_)) => add("--readability --json"),
        ("list", None) => add("--json"),
        ("diff", _) => add("--json --strict"),
        _ => {}
    }
    out
}

/// A file without authored interfaces can also run a public Python function.
/// Use the same project exclusions as bare-name discovery. Never use the
/// supplied command path to resolve a new file or import a module.
fn plain_file_commands(
    root: &Path,
    file: &Path,
    path: &[String],
    prefix: &str,
) -> BTreeSet<String> {
    use hug_source::adaptive::{self, Registration};

    let mut out = BTreeSet::new();
    let source = root.join(file);
    if path.len() > 1
        || file.components().any(|c| {
            !matches!(
                c,
                std::path::Component::Normal(_) | std::path::Component::CurDir
            )
        })
        || file
            .file_name()
            .is_none_or(|name| name.as_encoded_bytes().starts_with(b"_"))
        || !adaptive::files(root).is_ok_and(|files| files.binary_search(&source).is_ok())
        || !source
            .symlink_metadata()
            .is_ok_and(|m| m.is_file() && m.len() <= 1024 * 1024)
    {
        return out;
    }
    let Ok((symbols, Registration::Undeclared)) = adaptive::declarations(&source) else {
        return out;
    };
    // A literal group without a mount is still an authored selection.
    // Do not infer a plain module if a Hug import uses unresolved aliases.
    let Ok(text) = std::fs::read_to_string(&source) else {
        return out;
    };
    let Ok(imports) = hug_source::local_imports(&text, file) else {
        return out;
    };
    if imports.iter().any(|path| path == Path::new("hug.py"))
        && (!hug_source::stable_binding(&text, "hug") || hug_source::commands(root, file).is_ok())
    {
        return out;
    }
    for symbol in symbols {
        if !symbol.library_bindable || !symbol.example_eligible || !operation(&symbol.name) {
            continue;
        }
        match path {
            [] => {
                out.insert(symbol.name);
            }
            [name] if *name == symbol.name && prefix.starts_with('-') => {
                out.insert("--help".into());
                for field in symbol.fields.iter().filter(|f| f.named()) {
                    out.extend(named_flags(field).into_iter().filter(|word| inert(word)));
                }
            }
            _ => (),
        }
    }
    out
}

/// Literal registrations, including a completely hidden app, take precedence.
fn file_commands(root: &Path, file: &Path, path: &[String], prefix: &str) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    if path.len() > 32
        || path
            .iter()
            .any(|word| !inert(word) || word.starts_with('-'))
    {
        return out;
    }
    let Ok(commands) = hug_source::mounted_command_completions(root, file) else {
        return plain_file_commands(root, file, path, prefix);
    };
    for (name, flags) in commands {
        let mut parts = name.split_whitespace();
        if !path.iter().all(|word| parts.next() == Some(word.as_str())) {
            continue;
        }
        if let Some(next) = parts.next() {
            if inert(next) && !next.starts_with('-') {
                out.insert(next.to_owned());
            }
        } else if prefix.starts_with('-') {
            out.extend(
                flags
                    .into_iter()
                    .filter(|flag| inert(flag) && flag.starts_with('-')),
            );
        }
    }
    out
}

enum Targets {
    Functions,
    Commands,
    Endpoints,
    WebApps,
    Forms,
    FormsAndPages,
    Pages,
}

// Authored registrations use an application file. A temporary interface
// cannot supply private context, and only a form can receive a file.
fn temporary(s: &hug_source::Symbol, form: bool) -> bool {
    !s.requires_private_input
        && s.authored_surfaces.is_empty()
        && (form || !s.fields.iter().any(|field| field.has_file_hint()))
}

fn targets(root: &Path, out: &mut BTreeSet<String>, mode: Targets) {
    let Ok(symbols) = hug_source::discover(root) else {
        return;
    };
    let mut seen = BTreeSet::new();
    for s in symbols {
        let module = match mode {
            Targets::Pages | Targets::FormsAndPages => s.authored_surfaces.contains(&"page"),
            Targets::Commands => s.authored_surfaces.contains(&"cli"),
            Targets::WebApps => s
                .authored_surfaces
                .iter()
                .any(|kind| !matches!(*kind, "cli" | "desktop" | "web" | "tui" | "mcp")),
            _ => false,
        };
        if module {
            if let Some(file) = s.path.strip_prefix(root).ok().and_then(|p| p.to_str()) {
                if inert(file) && !file.starts_with(['_', '-']) {
                    out.insert(file.to_owned());
                }
            }
        }
        // Count even ineligible namesakes. Bare-name lookup is ambiguous.
        if !seen.insert(s.name.clone()) {
            out.remove(&s.name);
            continue;
        }
        let function = match mode {
            Targets::Functions => true,
            Targets::Commands | Targets::Endpoints => temporary(&s, false),
            Targets::Forms | Targets::FormsAndPages => temporary(&s, true),
            Targets::Pages | Targets::WebApps => false,
        };
        if function {
            out.insert(s.name);
        }
    }
}

#[derive(serde::Deserialize)]
#[serde(untagged)]
enum Choices {
    // Keep accepting existing completion scripts and extension manifests.
    Words(Vec<String>),
    Detailed {
        words: Vec<String>,
        #[serde(default)]
        descriptions: BTreeMap<String, String>,
        #[serde(default)]
        ignore_case: bool,
        // All spellings of one repeated option share a public flag.
        #[serde(default)]
        once: Option<String>,
        #[serde(default)]
        trace: Option<String>,
        #[serde(default)]
        diagnostic: Option<usize>,
        #[serde(default)]
        stem_from: Vec<String>,
    },
}

// Only an explicit application query needs these coordinates. Keep user
// strings and even the application's names out of the response.
#[derive(serde::Serialize, Debug, PartialEq, Eq)]
struct Diagnostic {
    diagnostic: usize,
    word: usize,
    length: usize,
}

fn public_word(s: &str) -> bool {
    s.len() <= 128 && s.is_ascii() && s.split(['/', ':']).all(inert)
}

// Never serialize raw input. Only the active option's canonical public
// spelling and complete words found in its declared vocabulary may appear.
fn trace_suggestions(flag: &str, words: &[String], previous: &[(&str, &str)]) {
    if !flag.starts_with('-') || !public_word(flag) {
        return;
    }
    let mut shown = Vec::new();
    let mut redacted = Vec::new();
    for &(_, value) in previous.iter().filter(|(name, _)| *name == flag) {
        shown.push(Some(flag));
        let choice = words
            .iter()
            .find(|word| word.as_str() == value && public_word(word));
        if choice.is_none() {
            redacted.push(shown.len());
        }
        shown.push(choice.map(String::as_str));
    }
    shown.push(Some(flag));
    let message = serde_json::json!({"words": shown, "redacted": redacted});
    eprintln!("{message}");
}

#[derive(serde::Deserialize)]
struct Command {
    // null means a switch. An empty list means free text.
    flags: BTreeMap<String, Option<Choices>>,
    positional: Vec<Choices>,
    help_option: Option<bool>,
    #[serde(default)]
    description: String,
}

// A launcher request carries the typed words, never a live Python object.
// Reuse the application matcher for literal choices and repeated options.
fn mounted_values(
    root: &Path,
    context: &[String],
    prefix: &str,
    labels: &mut BTreeMap<String, String>,
) -> Option<BTreeSet<String>> {
    let [action, file, args @ ..] = context else {
        return None;
    };
    if action != "run"
        || !file.ends_with(".py")
        || args.is_empty()
        || args.len() > 64
        || args
            .iter()
            .any(|s| matches!(s.as_str(), "--" | "--on" | "--aws") || s.starts_with("--on="))
    {
        return None;
    }
    let end = args
        .iter()
        .position(|s| s.starts_with('-'))
        .unwrap_or(args.len());
    if end == 0
        || end > 32
        || (end == args.len() && !prefix.starts_with('-'))
        || !args[..end].iter().all(|s| inert(s))
    {
        return None;
    }
    let path = args[..end].join(" ");
    let options = hug_source::mounted_option_suggestions(root, Path::new(file), &path).ok()?;
    let mut flags = BTreeMap::new();
    for option in options {
        let mut words = Vec::new();
        let mut descriptions = BTreeMap::new();
        for (word, label) in option.words {
            if public_word(&word) {
                if plain_label(&label) {
                    descriptions.insert(word.clone(), label);
                }
                words.push(word);
            }
        }
        for flag in std::iter::once(&option.flag).chain(&option.aliases) {
            if prefix.starts_with('-') && flag.starts_with(prefix) && plain_label(&option.help) {
                labels.insert(flag.clone(), option.help.clone());
            }
            // Do not duplicate the vocabulary for unused aliases.
            if !words.is_empty()
                && (args[end..].iter().any(|s| {
                    s.split('=').next() == Some(flag) || (flag.len() == 2 && s.starts_with(flag))
                }) || prefix.split_once('=').is_some_and(|(f, _)| f == flag))
            {
                flags.insert(
                    flag.clone(),
                    Some(Choices::Detailed {
                        words: words.clone(),
                        descriptions: descriptions.clone(),
                        ignore_case: false,
                        once: option.once.then(|| option.flag.clone()),
                        trace: option.trace.then(|| option.flag.clone()),
                        diagnostic: None,
                        stem_from: vec![],
                    }),
                );
            }
        }
    }
    let pending = prefix
        .split_once('=')
        .map(|(key, _)| key)
        .or_else(|| args.iter().rev().find(|s| *s != "=").map(String::as_str))?;
    if !flags.contains_key(pending) || prefix.starts_with('-') && !prefix.contains('=') {
        return None;
    }
    let command = Command {
        flags,
        positional: vec![],
        help_option: Some(false),
        description: String::new(),
    };
    Some(
        app_words(
            root,
            BTreeMap::from([(path, command)]),
            args,
            prefix,
            labels,
        )
        .0,
    )
}

fn plain_label(text: &str) -> bool {
    !text.is_empty()
        && text.len() <= 240
        && text
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || " .,!?_:/-".contains(c))
}

fn complete_stdin(extensions: bool, describe: bool) -> Result<u8, String> {
    use std::io::Read;
    let mut data = String::new();
    std::io::stdin()
        .take(1_048_577)
        .read_to_string(&mut data)
        .map_err(|e| e.to_string())?;
    if data.len() > 1_048_576 {
        return Ok(0);
    }
    let mut lines = data.lines();
    let Some(manifest) = lines.next() else {
        return Ok(0);
    };
    let words: Vec<String> = lines.map(str::to_owned).collect();
    let Some((prefix, context)) = words.split_last() else {
        return Ok(0);
    };
    let root = env::current_dir().map_err(|e| e.to_string())?;
    let mut descriptions = BTreeMap::new();
    if describe && manifest == "null" && context.is_empty() {
        for line in super::COMMANDS.lines() {
            if let Some((word, help)) = line.trim().split_once("  ") {
                if word.starts_with(prefix) && inert(word) {
                    descriptions.insert(word.to_owned(), help.trim().to_owned());
                }
            }
        }
    }
    let mounted = if manifest == "null" && !extensions {
        mounted_values(&root, context, prefix, &mut descriptions)
    } else {
        None
    };
    let mut candidates = if let Some(values) = mounted {
        values
    } else if manifest == "null" || extensions {
        if let [cmd, target, .., flag] = context {
            if cmd == "run"
                && flag.starts_with("--")
                && !flag.contains('=')
                && !prefix.starts_with('-')
            {
                let key = format!("{flag}=");
                for word in suggestions(&root, &[cmd.clone(), target.clone()], &key) {
                    if let Some(value) = word
                        .strip_prefix(&key)
                        .filter(|v| inert(v) && v.starts_with(prefix))
                    {
                        println!("{value}");
                    }
                }
                return Ok(0);
            }
        }
        suggestions(&root, context, prefix)
    } else {
        let Ok(commands) = serde_json::from_str(manifest) else {
            return Ok(0);
        };
        let (words, diagnostic) = app_words(&root, commands, context, prefix, &mut descriptions);
        if let Some(event) = diagnostic {
            eprintln!("{}", serde_json::json!(event));
        }
        words
    };
    if extensions {
        if let Ok(commands) = serde_json::from_str(manifest) {
            candidates.extend(app_words(&root, commands, context, prefix, &mut descriptions).0);
        }
    }
    // Detailed choices have already matched their own prefix policy,
    // which can ignore case while retaining the original spelling.
    for word in candidates {
        if (word.starts_with(prefix) || prefix == "=" || descriptions.contains_key(&word))
            && word
                .split('=')
                .all(|part| part.split(['/', ':']).all(|p| inert(p) || p.is_empty()))
            && !word.is_empty()
        {
            if let Some(label) = descriptions
                .get(&word)
                .filter(|text| describe && !text.is_empty() && !text.chars().any(char::is_control))
            {
                println!("{word}\t{label}");
            } else {
                println!("{word}");
            }
        }
    }
    Ok(0)
}

/// Only use a single, explicit filename. Never inspect the filesystem or
/// echo a directory, a dotfile, or text that could become a shell expression.
fn suggested_stem<'a>(sources: &[String], supplied: &[(&str, &'a str)]) -> Option<&'a str> {
    let mut matching = supplied
        .iter()
        .filter(|(flag, _)| sources.iter().any(|s| s == flag));
    let (_, path) = *matching.next()?;
    if matching.next().is_some() || path.ends_with(['/', '\\']) {
        return None;
    }
    let mut parts = path.split(['/', '\\']);
    let file = parts.next_back()?;
    if parts.any(|part| part.starts_with('.') && part != ".")
        || file.starts_with(['.', '-'])
        || !inert(file)
    {
        return None;
    }
    Path::new(file).file_stem()?.to_str()
}

fn app_words(
    root: &Path,
    commands: BTreeMap<String, Command>,
    context: &[String],
    prefix: &str,
    descriptions: &mut BTreeMap<String, String>,
) -> (BTreeSet<String>, Option<Diagnostic>) {
    let mut out = BTreeSet::new();
    let mut diagnostic = None;
    let mut matching_commands = 0;
    let original_len = context.len();
    let equals = prefix == "=";
    // Bash splits --flag=value into three words with default COMP_WORDBREAKS.
    let context = match context {
        [head @ .., flag, equals] if equals == "=" && flag.starts_with('-') => {
            &context[..head.len() + 1]
        }
        _ => context,
    };
    let prefix = if prefix == "=" { "" } else { prefix };
    for (path, command) in commands {
        let parts: Vec<_> = path.split_whitespace().collect();
        if !parts.iter().zip(context).all(|(a, b)| *a == b) {
            continue;
        }
        if context.len() < parts.len() {
            let next = parts[context.len()];
            if next.starts_with(prefix) {
                matching_commands += 1;
                if parts.len() == context.len() + 1 {
                    descriptions.insert(next.to_owned(), command.description);
                }
                out.insert(next.to_owned());
            }
            continue;
        }
        matching_commands += 1;
        let mut positional = 0;
        let mut pending: Option<(&str, &Choices)> = None;
        let mut filenames = Vec::new();
        let mut used = BTreeSet::new();
        let mut previous = Vec::new();
        // Bound trace work independently of request length. An ambiguous
        // request can still receive suggestions, but has no diagnostic.
        let mut traceable = context.len() <= 64;
        let mut options = true;
        let mut args = context[parts.len()..].iter().peekable();
        while let Some(arg) = args.next() {
            if let Some((flag, choices)) = pending.take() {
                if matches!(choices, Choices::Words(words) if words == &["/"]) {
                    filenames.push((flag, arg.as_str()));
                }
                if arg.starts_with('-') {
                    traceable = false;
                }
                if let Choices::Detailed { once, trace, .. } = choices {
                    if let Some(key) = once {
                        used.insert((key.as_str(), arg.as_str()));
                    }
                    if let Some(key) = trace.as_ref().filter(|_| traceable) {
                        previous.push((key.as_str(), arg.as_str()));
                    }
                }
                continue;
            }
            if options && arg == "--" {
                options = false;
            } else if options && arg.starts_with('-') {
                // Support --flag=value, Bash's split equals, and -fvalue.
                let (flag, attached) = if let Some(pair) = arg.split_once('=') {
                    (pair.0, Some(pair.1))
                } else if !arg.starts_with("--") && arg.len() > 2 && arg.is_char_boundary(2) {
                    (&arg[..2], Some(&arg[2..]))
                } else {
                    (arg.as_str(), None)
                };
                if let Some(Some(choices)) = command.flags.get(flag) {
                    if let Some(value) = attached {
                        if matches!(choices, Choices::Words(words) if words == &["/"]) {
                            filenames.push((flag, value));
                        }
                        if let Choices::Detailed { once, trace, .. } = choices {
                            if let Some(key) = once {
                                used.insert((key.as_str(), value));
                            }
                            if let Some(key) = trace.as_ref().filter(|_| traceable) {
                                previous.push((key.as_str(), value));
                            }
                        }
                    } else {
                        if args.peek().is_some_and(|word| word.as_str() == "=") {
                            args.next();
                        }
                        pending = Some((flag, choices));
                    }
                } else if attached.is_some() || !command.flags.contains_key(flag) {
                    traceable = false;
                }
            } else {
                positional += 1;
            }
        }
        let mut attach = String::new();
        let mut value = prefix;
        if options && pending.is_none() {
            if let Some((key, start)) = prefix.split_once('=') {
                pending = command
                    .flags
                    .get(key)
                    .and_then(Option::as_ref)
                    .map(|c| (key, c));
                attach = format!("{key}=");
                value = start;
            } else if prefix.starts_with('-') || positional >= command.positional.len() {
                out.extend(command.flags.keys().cloned());
                if command.help_option != Some(false) {
                    out.insert("--help".into());
                }
            }
        }
        if let Some(choices) = pending
            .map(|(_, choices)| choices)
            .or_else(|| command.positional.get(positional))
        {
            let (words, labels, ignore_case, once, id) = match choices {
                Choices::Words(words) => (words, None, false, None, None),
                Choices::Detailed {
                    words,
                    descriptions,
                    ignore_case,
                    once,
                    trace,
                    diagnostic,
                    stem_from,
                } => {
                    if traceable && pending.is_some() {
                        if let Some(stem) = suggested_stem(stem_from, &filenames)
                            .filter(|stem| stem.starts_with(value))
                        {
                            out.insert(format!("{attach}{stem}"));
                        }
                        if let Some(flag) = trace {
                            trace_suggestions(flag, words, &previous);
                        }
                    }
                    (
                        words,
                        Some(descriptions),
                        *ignore_case,
                        once.as_deref(),
                        *diagnostic,
                    )
                }
            };
            let id = id.filter(|_| {
                traceable
                    && original_len <= 64
                    && positional <= command.positional.len()
                    && !value.starts_with('-')
                    && match pending {
                        Some((flag, _)) => flag.starts_with('-') && public_word(flag),
                        None => attach.is_empty() && !equals && context.len() == original_len,
                    }
            });
            let folded = ignore_case.then(|| value.to_ascii_lowercase());
            for (word, choice) in words.iter().enumerate() {
                if once.is_some_and(|key| used.contains(&(key, choice.as_str()))) {
                    continue;
                }
                if choice == "/" {
                    // Do not offer positional filenames as the value of an
                    // unknown option or a switch that takes no value.
                    if pending.is_some() || attach.is_empty() {
                        paths(root, value, &attach, &mut out);
                    }
                } else if choice.split(['/', ':']).all(inert)
                    && (choice.starts_with(value)
                        || folded
                            .as_ref()
                            .is_some_and(|prefix| choice.to_ascii_lowercase().starts_with(prefix)))
                {
                    // Give Python a slice of a declared suggestion, never
                    // the input. Case-folded matches cannot recover its exact spelling.
                    if let Some(id) = id.filter(|_| {
                        diagnostic.is_none() && public_word(choice) && choice.starts_with(value)
                    }) {
                        diagnostic = Some(Diagnostic {
                            diagnostic: id,
                            word,
                            length: value.len(),
                        });
                    }
                    let candidate = format!("{attach}{choice}");
                    if let Some(labels) = labels {
                        descriptions.insert(
                            candidate.clone(),
                            labels.get(choice).cloned().unwrap_or_default(),
                        );
                    }
                    out.insert(candidate);
                }
            }
        }
    }
    if matching_commands != 1 {
        diagnostic = None;
    }
    (out, diagnostic)
}

/// Suggest only visible, inert names below the working directory. Don't
/// descend through a symlink or scan a path outside the user's project.
fn paths(root: &Path, value: &str, attach: &str, out: &mut BTreeSet<String>) {
    let parent = value.rfind('/').map_or("", |index| &value[..=index]);
    if parent.starts_with('/') {
        return;
    }
    let mut directory = root.to_path_buf();
    for part in parent.split('/').filter(|p| !p.is_empty() && *p != ".") {
        if !inert(part) || part.starts_with(['.', '-']) {
            return;
        }
        directory.push(part);
        if directory.is_symlink() {
            return;
        }
    }
    let Ok(files) = directory.read_dir() else {
        return;
    };
    for file in files.flatten().take(4096) {
        let Ok(name) = file.file_name().into_string() else {
            continue;
        };
        if !inert(&name) || name.starts_with(['.', '-']) {
            continue;
        }
        let Ok(kind) = file.file_type() else {
            continue;
        };
        if kind.is_dir() {
            out.insert(format!("{attach}{parent}{name}/"));
        } else if kind.is_file() {
            out.insert(format!("{attach}{parent}{name}"));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn plain_file_completion_uses_only_public_undeclared_functions() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let write = |src: &str| std::fs::write(root.join("main.py"), src).unwrap();
        let complete = |args: &[&str], prefix| {
            let mut context = vec!["run".to_owned(), "main.py".to_owned()];
            context.extend(args.iter().map(|s| s.to_string()));
            suggestions(&root, &context, prefix)
        };
        write(
            r#"
raise AssertionError("never import")
import hug
def hello(name: str | None = None): pass
def bye(name: str | None = None): pass
if __name__ == "__main__":
    hug.CLI(commands=[hello, bye])()
"#,
        );
        assert_eq!(
            complete(&[], ""),
            BTreeSet::from(["hello".into(), "bye".into()])
        );
        assert_eq!(
            complete(&["hello"], "--"),
            BTreeSet::from(["--help".into(), "--name".into(), "--null-name".into()])
        );
        assert!(complete(&["hello", "value"], "--").is_empty());

        write(
            r#"
__all__ = ["main"]
def main(name: str = "World"): pass
def helper(other: bool = False): pass
"#,
        );
        assert_eq!(complete(&[], ""), BTreeSet::from(["main".into()]));
        assert_eq!(
            complete(&["main"], "--"),
            BTreeSet::from(["--help".into(), "--name".into()])
        );
        assert!(complete(&["helper"], "--").is_empty());

        for src in [
            "from hug import CLI\ndef main(): pass\napp = CLI(commands=[main], hidden=True)",
            "import hug as h\n@h.cli(hidden=True)\ndef hidden(): pass\ndef main(): pass",
            "from hug import cli\n@cli(hidden=True)\ndef hidden(): pass\ndef main(): pass",
            "def _private(name: str = 'x'): pass",
            "def main(name: str = 'x', *, _actor): pass",
            "def main(token: str = 'x'): pass",
            "def main(name: str = 'x'): pass\ndef main(name: int = 0): pass",
            "import hug\n@hug.option(hidden=True)\ndef main(name: str = 'x'): pass",
            "import hug\n@hug.cli(hidden=True)\ndef main(name: str = 'x'): pass\ndef helper(): pass",
            "import hug\n@hug.get('/')\ndef _private(): pass\ndef main(name: str = 'x'): pass",
            "import hug\ndef main(name: str = 'x'): pass\napp = hug.CLI(commands=[main], hidden=True)",
        ] {
            write(src);
            assert!(complete(&[], "").is_empty(), "{src}");
            assert!(complete(&["main"], "--").is_empty(), "{src}");
        }
        write("def main(name: str = 'x'): pass");
        std::fs::write(root.join(".hugignore"), "main.py").unwrap();
        assert!(complete(&[], "").is_empty());
        assert!(complete(&["main"], "--").is_empty());
    }

    #[test]
    fn help_option_is_local_to_the_selected_leaf() {
        let complete = |args: &[&str]| {
            let commands = serde_json::from_str(
                r#"{
                    "users copy":{"flags":{"--force":null},"positional":[],"help_option":false},
                    "users list":{"flags":{},"positional":[]}
                }"#,
            )
            .unwrap();
            let context: Vec<_> = args.iter().map(|word| word.to_string()).collect();
            app_words(
                Path::new("."),
                commands,
                &context,
                "-",
                &mut BTreeMap::new(),
            )
            .0
        };
        assert_eq!(
            complete(&["users", "copy"]),
            BTreeSet::from(["--force".into()])
        );
        assert_eq!(
            complete(&["users", "list"]),
            BTreeSet::from(["--help".into()])
        );
    }

    #[test]
    fn diagnostics_reference_only_a_matching_public_suggestion() {
        let complete = |args: &[&str], prefix: &str| {
            let commands = serde_json::from_str(
                r#"{"go":{"flags":{"--quiet":null,"--label":[],"--name":{"words":["Lin","Ada","Adam"],"diagnostic":2,"once":"--name"}},
                    "positional":[{"words":["bad!","Λ","Ada","-dash"],"diagnostic":0,"ignore_case":true}]}}"#,
            ).unwrap();
            let context: Vec<_> = args.iter().map(|arg| arg.to_string()).collect();
            app_words(
                Path::new("."),
                commands,
                &context,
                prefix,
                &mut BTreeMap::new(),
            )
            .1
        };
        let event = |diagnostic, word, length| {
            Some(Diagnostic {
                diagnostic,
                word,
                length,
            })
        };
        assert_eq!(complete(&["go"], ""), event(0, 2, 0));
        assert_eq!(complete(&["go", "--quiet"], "Ad"), event(0, 2, 2));
        assert_eq!(complete(&["go", "--name"], "A"), event(2, 1, 1));
        assert_eq!(complete(&["go", "--name", "="], "A"), event(2, 1, 1));
        assert_eq!(complete(&["go"], "--name=Ad"), event(2, 1, 2));
        assert_eq!(complete(&["go"], "--name="), event(2, 0, 0));
        assert_eq!(complete(&["go", "--name=Ada"], "--name=Ad"), event(2, 2, 2));
        for prefix in [
            "-",
            "-d",
            "--unknown=A",
            "--quiet=A",
            "=",
            "Λ",
            "bad",
            "ad",
            "private",
        ] {
            assert_eq!(complete(&["go"], prefix), None, "{prefix}");
        }
        assert_eq!(complete(&["go", "--name"], "secret"), None);
        assert_eq!(complete(&["go", "--label"], "A"), None);
        assert_eq!(complete(&["go", "--unknown"], "A"), None);
        assert_eq!(complete(&["go", "--quiet", "="], "A"), None);
        assert_eq!(complete(&["go", "--label", "--quiet"], "A"), None);
        assert_eq!(complete(&["go", "one", "extra"], "--name=A"), None);
    }

    #[test]
    fn ambiguous_or_oversized_matches_have_no_diagnostic() {
        for manifest in [
            serde_json::json!({"go":{"flags":{},"positional":[{"words":["A".repeat(129)],"diagnostic":1}]}}),
            serde_json::json!({"go":{"flags":{},"positional":[{"words":["Ada"],"diagnostic":1}]},"go Add":{"flags":{},"positional":[]}}),
        ] {
            let commands = serde_json::from_value(manifest).unwrap();
            let (_, event) = app_words(
                Path::new("."),
                commands,
                &["go".into()],
                "A",
                &mut BTreeMap::new(),
            );
            assert_eq!(event, None);
        }
    }

    #[test]
    fn filename_stems_require_one_explicit_public_path() {
        let sources = ["--output".into(), "-o".into()];
        let stem = |values| suggested_stem(&sources, values);
        assert_eq!(
            stem(&[("-o", "parent dir/report.en.txt")]),
            Some("report.en")
        );
        assert_eq!(stem(&[("--output", r"C:\folder\item.txt")]), Some("item"));
        assert_eq!(stem(&[("--output", "./draft")]), Some("draft"));
        assert_eq!(stem(&[("--other", "private.txt")]), None);
        assert_eq!(
            stem(&[("-o", "first.txt"), ("--output", "second.txt")]),
            None
        );
        for path in [
            "dir/",
            ".env",
            ".private/file",
            "-bad.txt",
            "x;bad.txt",
            "a$(b).txt",
        ] {
            assert_eq!(suggested_stem(&sources, &[("-o", path)]), None);
        }
    }

    #[test]
    fn positional_file_suggestions_stay_in_the_declared_slot_and_project() {
        let root = tempfile::tempdir().unwrap();
        for name in ["demo.txt", ".hidden", "-option", "two words"] {
            std::fs::write(root.path().join(name), "").unwrap();
        }
        let folder = root.path().join("src");
        std::fs::create_dir(&folder).unwrap();
        std::fs::write(folder.join("read.py"), "").unwrap();
        #[cfg(unix)]
        std::os::unix::fs::symlink(&folder, root.path().join("link")).unwrap();
        let complete = |words: &[&str], prefix: &str| {
            let commands = serde_json::from_str(
                r#"{"read":{"flags":{"--label":[],"--quiet":null},"positional":[["/"],[]]}}"#,
            )
            .unwrap();
            let context: Vec<_> = words.iter().map(|word| word.to_string()).collect();
            app_words(
                root.path(),
                commands,
                &context,
                prefix,
                &mut BTreeMap::new(),
            )
            .0
        };
        let files = BTreeSet::from(["demo.txt".into(), "src/".into()]);
        assert_eq!(complete(&["read"], ""), files);
        assert_eq!(complete(&["read", "--quiet", "--"], ""), files);
        assert_eq!(complete(&["read", "--label", "value"], ""), files);
        assert_eq!(
            complete(&["read"], "src/"),
            BTreeSet::from(["src/read.py".into()])
        );
        assert!(complete(&["read", "demo.txt"], "").is_empty());
        assert!(complete(&["read", "--label"], "").is_empty());
        for prefix in ["--unknown=", "--quiet=", "../", "/", ".private/", "link/"] {
            assert!(complete(&["read"], prefix).is_empty(), "{prefix}");
        }
    }

    #[test]
    fn positional_completion_waits_for_a_dash_before_offering_flags() {
        let complete = |args: &[&str], prefix: &str| {
            let commands = serde_json::from_str(
                r#"{
                    "delete":{"flags":{"--force":null,"--no-force":null},"positional":[[]]},
                    "select":{"flags":{"--all":null},"positional":[["Ada","Lin"]]}
                }"#,
            )
            .unwrap();
            let context: Vec<_> = args.iter().map(|word| word.to_string()).collect();
            app_words(
                Path::new("."),
                commands,
                &context,
                prefix,
                &mut BTreeMap::new(),
            )
            .0
        };
        let flags = BTreeSet::from(["--force".into(), "--no-force".into(), "--help".into()]);
        assert!(complete(&["delete"], "").is_empty());
        assert!(complete(&["delete", "--force"], "").is_empty());
        assert_eq!(complete(&["delete"], "-"), flags);
        assert_eq!(complete(&["delete", "Ada"], ""), flags);
        assert!(complete(&["delete", "--", "Ada"], "-").is_empty());
        assert_eq!(
            complete(&["select"], ""),
            BTreeSet::from(["Ada".into(), "Lin".into()])
        );
    }
}
