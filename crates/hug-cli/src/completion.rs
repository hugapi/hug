//! Offer inert words only. A completion request never imports or runs Python.
use std::{collections::BTreeSet, env, path::Path};

const USAGE: &str = "Usage: hug completion bash|zsh|fish|powershell
Print a shell completion function. Load it for this shell with:
  source <(hug completion bash)
Suggest public functions, options and simple Literal choices without imports.
For a named choice, try Tab after --speed=e or --speed e.";

const BASH: &str = r#"_hug_complete() {
    local word current="${COMP_WORDS[COMP_CWORD]-}" context=()
    COMPREPLY=()
    if (( COMP_CWORD > 1 )); then context+=("${COMP_WORDS[1]}"); fi
    # Never forward destination values, even with custom word breaks or
    # options preceding the operation. Only the selector changes suggestions.
    local destination= i
    case ${COMP_WORDS[1]-} in
        run|ui|web|test|inspect|serve|deploy|status|rollback|undeploy)
            for (( i=2; i<=COMP_CWORD; i++ )); do
                case ${COMP_WORDS[i]%%=*} in
                    --on|--aws)
                        if (( i < COMP_CWORD )); then
                            destination=${COMP_WORDS[i]%%=*}
                            if [[ ${COMP_WORDS[i]} == --on ]] && (( i+1 == COMP_CWORD )); then return 0; fi
                        elif [[ $current == *=* ]]; then return 0; fi ;;
                    --account|--profile|--region|--function|--role|--module|--wheel|--build|--approve|--socket)
                        if (( i < COMP_CWORD )); then
                            [[ $destination ]] || return 0
                            [[ ${COMP_WORDS[i]} == *=* ]] || (( i+1 < COMP_CWORD )) || return 0
                        elif [[ $current == *=* ]]; then return 0; fi ;;
                esac
            done ;;
    esac
    if [[ $destination ]]; then
        [[ $current == --* && $current != *=* && ${COMP_WORDS[COMP_CWORD-1]} != = ]] || return 0
        context+=("$destination")
    elif (( COMP_CWORD > 2 )); then
        case ${COMP_WORDS[1]} in
            ui|web|tui|design)
                # Only flags and the target kind are needed. Keep page paths local.
                for (( i=2; i<COMP_CWORD; i++ )); do
                    case ${COMP_WORDS[i]} in
                        --page)
                            (( i+1 < COMP_CWORD )) || return 0
                            [[ ${COMP_WORDS[i+1]} == /* ]] || return 0
                            context+=(--page /)
                            i=$((i+1)) ;;
                        --package)
                            (( i+1 < COMP_CWORD )) || return 0
                            context+=(--package pkg)
                            i=$((i+1)) ;;
                        .) context+=(.) ;;
                        --project-browser|--web|--native|--preview|--explicit|--no-open|--sign-in|--html|--flutter) context+=("${COMP_WORDS[i]}") ;;
                        -*) return 0 ;;
                        *.py)
                            # Bash splits file.py:function at the colon by default.
                            if (( i+2 < COMP_CWORD )) && [[ ${COMP_WORDS[i+1]} == : ]]; then
                                context+=(file.py:target)
                                i=$((i+2))
                            else
                                context+=(file.py)
                            fi ;;
                        *:*|*.*|*/*|_*) context+=(file.py:target) ;;
                        *) context+=(target) ;;
                    esac
                done ;;
            adapt|example)
                context+=(target)
                for (( i=3; i<COMP_CWORD; i++ )); do
                    case ${COMP_WORDS[i]} in
                        --field|--json-input|--output|--bytes|--result|--overload)
                            context+=("${COMP_WORDS[i]}")
                            if (( i+1 < COMP_CWORD )); then context+=(value); i=$((i+1)); fi ;;
                        --preview|--guide|--design|--construct|--required-only|--tui|--ui) context+=("${COMP_WORDS[i]}") ;;
                        *) return 0 ;;
                    esac
                done ;;
            library)
                context+=("${COMP_WORDS[2]}")
                local i=3
                if [[ ${COMP_WORDS[2]} == --search ]]; then
                    (( COMP_CWORD > 3 )) || return 0
                    context+=(query)
                    i=4
                fi
                for (( ; i<COMP_CWORD; i++ )); do
                    case ${COMP_WORDS[i]} in
                        --root)
                            (( i+1 < COMP_CWORD )) || return 0
                            context+=(--root directory)
                            i=$((i+1)) ;;
                        --project|--json|--only|--forms|--source-only|--inspect|--trust-library|--builtin|--trust-interpreter)
                            context+=("${COMP_WORDS[i]}") ;;
                        *) return 0 ;;
                    esac
                done ;;
            run)
                context+=("${COMP_WORDS[2]}")
                if [[ -d ${COMP_WORDS[2]} ]]; then
                    for (( i=3; i<COMP_CWORD; i++ )); do
                        [[ ${COMP_WORDS[i]} =~ ^[[:alnum:]_-]+$ ]] || return 0
                        context+=("${COMP_WORDS[i]}")
                    done
                fi ;;
            test)
                context+=("${COMP_WORDS[2]}")
                if [[ ${COMP_WORDS[3]-} == --interfaces ]] && (( COMP_CWORD > 3 )); then
                    context+=(--interfaces)
                    if (( COMP_CWORD > 4 )); then
                        case ${COMP_WORDS[4]} in
                            --plan) context+=(--plan) ;;
                            --examples)
                                context+=(--examples)
                                if (( COMP_CWORD > 5 )); then context+=(selection); fi
                                if (( COMP_CWORD > 6 )); then return 0; fi ;;
                            --case)
                                context+=(--case)
                                if (( COMP_CWORD > 5 )); then context+=(1); fi
                                if (( COMP_CWORD > 6 )) && [[ ${COMP_WORDS[6]} == --adapter ]]; then context+=(--adapter); fi ;;
                            *) return 0 ;;
                        esac
                    fi
                fi ;;
            *) context+=("${COMP_WORDS[2]}") ;;
        esac
    fi
    local request="$current" previous strip=
    if (( COMP_CWORD > 2 )) && [[ ${COMP_WORDS[1]} == run && ! $destination ]]; then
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
        Some((cmd, [])) if cmd == "--stdin" => return complete_stdin(false),
        Some((cmd, [flag])) if cmd == "--stdin" && flag == "--extensions" => {
            return complete_stdin(true)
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
        return super::HELP
            .lines()
            .take_while(|line| !line.starts_with("Try this"))
            .filter(|line| line.starts_with("  "))
            .filter_map(|line| line.split_whitespace().next().map(String::from))
            .collect();
    };
    let target = context.get(1).map(String::as_str);
    let action = command.as_str();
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
        ("docs", Some(".")) => add("--build --examples --explain --no-open"),
        ("example", Some(_)) if context.len() == 2 => {
            add("--tui");
            add("--ui");
        }
        ("mcp", None) if prefix.starts_with('-') => add("--extension --preview --explicit"),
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
        ("check", None) => add("--examples --json --stdin --strict --runtime"),
        ("list", None) => add("--json"),
        ("diff", _) => add("--json --strict"),
        _ => {}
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
struct Command {
    // null means a switch. An empty list means free text.
    flags: std::collections::BTreeMap<String, Option<Vec<String>>>,
    positional: Vec<Vec<String>>,
}

fn complete_stdin(extensions: bool) -> Result<u8, String> {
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
    let mut candidates = if manifest == "null" || extensions {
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
        app_words(&root, commands, context, prefix)
    };
    if extensions {
        if let Ok(commands) = serde_json::from_str(manifest) {
            candidates.extend(app_words(&root, commands, context, prefix));
        }
    }
    for word in candidates {
        if (word.starts_with(prefix) || prefix == "=")
            && word
                .split('=')
                .all(|part| part.split('/').all(|p| inert(p) || p.is_empty()))
            && !word.is_empty()
        {
            println!("{word}");
        }
    }
    Ok(0)
}

fn app_words(
    root: &Path,
    commands: std::collections::BTreeMap<String, Command>,
    context: &[String],
    prefix: &str,
) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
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
            out.insert(parts[context.len()].to_string());
            continue;
        }
        let mut positional = 0;
        let mut pending = None;
        let mut options = true;
        for arg in &context[parts.len()..] {
            if pending.take().is_some() {
                continue;
            }
            if options && arg == "--" {
                options = false;
            } else if options && arg.starts_with('-') {
                if !arg.contains('=') {
                    pending = command.flags.get(arg).and_then(Option::as_ref);
                }
            } else {
                positional += 1;
            }
        }
        let mut attach = String::new();
        let mut value = prefix;
        if options && pending.is_none() {
            if let Some((key, start)) = prefix.split_once('=') {
                pending = command.flags.get(key).and_then(Option::as_ref);
                attach = format!("{key}=");
                value = start;
            } else {
                out.extend(command.flags.keys().cloned());
                out.insert("--help".into());
            }
        }
        if let Some(choices) = pending.or_else(|| command.positional.get(positional)) {
            for choice in choices {
                if choice == "/" {
                    paths(root, value, &attach, &mut out);
                } else if inert(choice) {
                    out.insert(format!("{attach}{choice}"));
                }
            }
        }
    }
    out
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
