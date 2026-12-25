//! Offer inert words only. A completion request never imports or runs Python.
use std::{collections::BTreeSet, env, path::Path};

const USAGE: &str = "Usage: hug completion bash
Print a Bash completion function. Load it for this shell with:
  source <(hug completion bash)
Suggest public functions, options and simple Literal choices without imports.
For a named choice, try Tab after --speed=e or --speed e.";

const BASH: &str = r#"_hug_complete() {
    local word current="${COMP_WORDS[COMP_CWORD]-}" context=()
    COMPREPLY=()
    if (( COMP_CWORD > 1 )); then context+=("${COMP_WORDS[1]}"); fi
    if (( COMP_CWORD > 2 )); then context+=("${COMP_WORDS[2]}"); fi
    local request="$current" previous strip=
    if (( COMP_CWORD > 2 )) && [[ ${COMP_WORDS[1]} == run ]]; then
        # Bash normally splits --speed=e at '='. A custom COMP_WORDBREAKS
        # can leave it intact. Only send the option name, never its value.
        previous=${COMP_WORDS[COMP_CWORD-1]}
        if [[ $current == --*=* ]]; then
            request=${current%%=*}=
            # macOS Bash 3.2 can keep the assignment in COMP_WORDS
            # while Readline replaces only the part after '='.
            if [[ $COMP_WORDBREAKS == *"="* ]]; then
                strip=$request
                current=${current#*=}
            fi
        elif [[ $previous == = && ${COMP_WORDS[COMP_CWORD-2]} == --* && ${COMP_WORDS[COMP_CWORD-2]} != *=* ]]; then
            strip=${COMP_WORDS[COMP_CWORD-2]}=
        elif [[ $previous == --* && $previous != *=* && $current != -* ]]; then
            strip=$previous=
            if [[ $current == = ]]; then current=; fi
        elif [[ $current != -* ]]; then
            return 0
        fi
        if [[ $strip ]]; then request=$strip; fi
    fi
    while IFS= read -r word; do
        word=${word#"$strip"}
        if [[ $word == "$current"* ]]; then COMPREPLY+=("$word"); fi
    done < <(command hug completion -- "${context[@]}" "$request" 2>/dev/null)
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
