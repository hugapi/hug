//! Offer inert words only. A completion request never imports or runs Python.
use std::{collections::BTreeSet, env, path::Path};

const USAGE: &str = "Usage: hug completion bash
Print a Bash completion function. Load it for this shell with:
  source <(hug completion bash)
Suggest public functions and statically inferred options without importing them.";

const BASH: &str = r#"_hug_complete() {
    local word current="${COMP_WORDS[COMP_CWORD]-}" context=()
    COMPREPLY=()
    if (( COMP_CWORD > 1 )); then context+=("${COMP_WORDS[1]}"); fi
    if (( COMP_CWORD > 2 )); then context+=("${COMP_WORDS[2]}"); fi
    while IFS= read -r word; do
        COMPREPLY+=("$word")
    done < <(command hug completion -- "${context[@]}" "$current" 2>/dev/null)
}
complete -F _hug_complete hug"#;

pub fn run(args: impl Iterator<Item = String>) -> Result<u8, String> {
    let args: Vec<_> = args.collect();
    match args.split_first() {
        Some((cmd, [])) if cmd == "bash" => println!("{BASH}"),
        Some((cmd, [])) if cmd == "-h" || cmd == "--help" => println!("{USAGE}"),
        Some((cmd, words)) if cmd == "--" && (1..=3).contains(&words.len()) => {
            let (prefix, context) = words.split_last().unwrap();
            let root = env::current_dir()
                .and_then(|p| p.canonicalize())
                .map_err(|e| e.to_string())?;
            for candidate in suggestions(&root, context, prefix) {
                if candidate.starts_with(prefix)
                    && candidate
                        .chars()
                        .all(|c| c.is_alphanumeric() || "_-.".contains(c))
                {
                    println!("{candidate}");
                }
            }
        }
        _ => return Err(USAGE.into()),
    }
    Ok(0)
}

fn suggestions(root: &Path, context: &[String], prefix: &str) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    let mut add = |words: &str| out.extend(words.split_whitespace().map(String::from));
    let Some(command) = context.first() else {
        return super::HELP
            .lines()
            .take_while(|line| !line.starts_with("Try this"))
            .filter(|line| line.starts_with("  "))
            .filter_map(|line| line.split_whitespace().next().map(String::from))
            .collect();
    };
    let target = context.get(1).map(String::as_str);
    match (command.as_str(), target) {
        ("completion", None) => add("bash"),
        ("run", Some(name)) if !name.ends_with(".py") && prefix.starts_with('-') => {
            add("--help");
            if let Ok(symbol) = hug_source::resolve(root, name) {
                for field in symbol.fields {
                    if field.control.is_none() || !field.named() {
                        continue;
                    }
                    let flag = field.name.replace('_', "-");
                    out.insert(format!("--{flag}"));
                    if matches!(field.control, Some("checkbox" | "nullable_checkbox")) {
                        out.insert(format!("--no-{flag}"));
                    }
                    if field.nullable() {
                        out.insert(format!("--null-{flag}"));
                    }
                }
            }
        }
        ("inspect", Some("--runtime")) => {}
        ("inspect", Some(_)) => add("--json --presentation --against"),
        ("profile", Some(_)) => add("--export"),
        ("start", Some(_)) => add("--origin --socket"),
        ("test", Some(_)) => add("--interfaces"),
        ("docs", Some("--manual")) => add("--build --no-open"),
        ("docs", Some(".")) => add("--build --explain --no-open"),
        ("ui", None | Some("--no-open" | "--preview"))
        | ("inspect" | "run" | "docs" | "serve" | "test" | "design", None) => {
            if command == "design" {
                add("--no-open .");
            }
            if command == "ui" {
                add("--no-open --preview");
            }
            if command == "inspect" {
                add("--runtime");
            }
            if command == "docs" {
                add(". --manual");
            }
            if !prefix.starts_with('-') {
                // Avoid choosing a namesake, even when both modules parse.
                if let Ok(symbols) = hug_source::discover(root) {
                    let mut seen = BTreeSet::new();
                    for s in symbols {
                        if seen.insert(s.name.clone()) {
                            out.insert(s.name);
                        } else {
                            out.remove(&s.name);
                        }
                    }
                }
            }
        }
        ("check", None) => add("--json --stdin --strict --runtime"),
        ("list", None) => add("--json"),
        ("diff", _) => add("--json --strict"),
        _ => {}
    }
    out
}
