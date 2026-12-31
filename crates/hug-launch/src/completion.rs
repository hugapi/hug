//! Shell adapters send tokens via stdin, never as process arguments. Scripts
//! embed an inert, public snapshot so pressing Tab never imports the project.
pub const BASH: &str = r#"_hug_complete() {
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
                if [[ ${COMP_WORDS[2]} == *.py && ${COMP_WORDS[3]-} == : ]] && (( COMP_CWORD > 4 )); then
                    # Bash may split file.py:function at its default colon break.
                    [[ ${COMP_WORDS[4]} =~ ^[[:alpha:]][[:alnum:]_]*$ ]] || return 0
                    context=(run "${COMP_WORDS[2]}:${COMP_WORDS[4]}")
                elif [[ ${COMP_WORDS[2]} == *.py && ! -d ${COMP_WORDS[2]} ]]; then
                    # Prior words may include values. Keep them off argv and
                    # reject line breaks in the line-oriented stdin protocol.
                    (( COMP_CWORD <= 67 )) || return 0
                    for (( i=2; i<COMP_CWORD; i++ )); do
                        [[ ${COMP_WORDS[i]} != *$'\n'* && ${COMP_WORDS[i]} != *$'\r'* ]] || return 0
                    done
                    # Readline may split --name=value into three words. For
                    # an intact assignment only send the flag and separator.
                    local kind=
                    if [[ $current == -*=* ]]; then
                        kind=${current%%=*}=
                    elif [[ $current == -* ]]; then
                        kind=-
                    fi
                    [[ $kind != *$'\n'* && $kind != *$'\r'* ]] || return 0
                    while IFS= read -r word; do
                        if [[ $word == "$current"* ]]; then COMPREPLY+=("$word"); fi
                    done < <(printf '%s\n' null "${COMP_WORDS[@]:1:COMP_CWORD-1}" "$kind" | command hug completion --stdin)
                    return 0
                elif [[ -d ${COMP_WORDS[2]} ]]; then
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
complete -F _hug_complete hug
"#;

pub fn script(shell: &str, program: &str, manifest: &str) -> Option<String> {
    if shell == "bash" && program == "hug" && manifest == "null" {
        return Some(BASH.into());
    }
    // The launcher discovers opt-in traces at completion time. Standalone
    // programs already know whether they need stderr when exporting.
    let launcher = program == "hug" && manifest == "null";
    render(shell, program, manifest, "", launcher)
}

/// The application explicitly requested diagnostics on the terminal.
pub fn traced_script(shell: &str, program: &str, manifest: &str) -> Option<String> {
    render(shell, program, manifest, "", true)
}

/// Keep the public command snapshot separate from the process arguments.
pub fn extension_script(shell: &str, manifest: &str) -> Option<String> {
    render(shell, "hug", manifest, " --extensions", false)
}

fn valid_program(program: &str) -> bool {
    program.starts_with(|c: char| c.is_ascii_alphanumeric())
        && program
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || "._-".contains(c))
}

/// A tool manager may expose the application without exposing its dependencies.
/// For a tree with no parameter grammar, compile each edge once at export.
/// The adapters only look up an exact parent and a literal word prefix.
pub fn command_script<'a>(
    shell: &str,
    program: &str,
    commands: impl Iterator<Item = (&'a str, &'a str, bool)>,
) -> Option<String> {
    use std::collections::BTreeMap;
    use std::fmt::Write;

    if !valid_program(program) {
        return None;
    }
    let mut edges = BTreeMap::new();
    for (path, label, help) in commands {
        if label.len() > 240
            || !label
                .chars()
                .all(|c| c.is_ascii_alphanumeric() || " .,!?_:/-".contains(c))
            || path.split(' ').count() > 32
        {
            return None;
        }
        let mut parent = "";
        for word in path.split(' ') {
            if !valid_program(word) {
                return None;
            }
            let end = parent.len() + usize::from(!parent.is_empty()) + word.len();
            let next = &path[..end];
            let edge = edges.entry((parent, word)).or_insert("");
            if next == path {
                *edge = label;
            }
            parent = next;
        }
        if help {
            edges.insert((path, "--help"), "");
        }
    }
    let mut table = String::new();
    for ((parent, word), label) in edges {
        writeln!(table, "{parent}|{word}|{label}").ok()?;
        if table.len() > 1_048_576 {
            return None;
        }
    }
    if table.is_empty() {
        return None;
    }
    let template = match shell {
        "bash" => {
            r#"_hug_@id@() {
    local parent word label context= current="${COMP_WORDS[COMP_CWORD]-}" i
    COMPREPLY=()
    for ((i=1; i<COMP_CWORD; i++)); do
        [[ ${COMP_WORDS[i]} != *' '* && -n ${COMP_WORDS[i]} ]] || return 0
        context+=${context:+" "}${COMP_WORDS[i]}
    done
    while IFS='|' read -r parent word label; do
        if [[ $parent == "$context" && $word == "$current"* ]]; then COMPREPLY+=("$word"); fi
    done <<< '@data@'
}
complete -F _hug_@id@ @prog@"#
        }
        "zsh" => {
            r#"_hug_@id@() {
    local -a replies labels
    local parent word label context= i
    local -i described=0
    for ((i=2; i<CURRENT; i++)); do
        [[ $words[i] != *' '* && -n $words[i] ]] || return 1
        context+=${context:+" "}$words[i]
    done
    while IFS='|' read -r parent word label; do
        if [[ $parent == "$context" && $word == "$PREFIX"* ]]; then
            replies+=("$word")
            labels+=("$word${label:+ -- $label}")
            if [[ -n $label ]]; then described=1; fi
        fi
    done <<< '@data@'
    (( ${#replies} )) || return 1
    if (( described )); then compadd -d labels -- "${replies[@]}"; else compadd -- "${replies[@]}"; fi
}
compdef _hug_@id@ @prog@"#
        }
        "fish" => {
            r#"function _hug_@id@
    set -l args (commandline -opc)
    set -l current (commandline -ct)
    set -l length (string length -- "$current")
    set -l context ''
    if test (count $args) -gt 1
        string match -qr ' |^$' -- $args[2..-1]; and return
        set context (string join ' ' -- $args[2..-1])
    end
    for row in (string split \n -- '@data@')
        set -l fields (string split '|' -- "$row")
        if test "$fields[1]" = "$context"
            if test "$length" -gt 0
                test (string sub -l "$length" -- "$fields[2]") = "$current"; or continue
            end
            if test -n "$fields[3]"
                printf '%s\t%s\n' "$fields[2]" "$fields[3]"
            else
                printf '%s\n' "$fields[2]"
            end
        end
    end
end
complete -c @prog@ -f -a '(_hug_@id@)'"#
        }
        "powershell" => {
            r#"Register-ArgumentCompleter -Native -CommandName '@prog@' -ScriptBlock {
    param($wordToComplete, $commandAst, $cursorPosition)
    $prior = foreach ($item in ($commandAst.CommandElements | Select-Object -Skip 1)) {
        if ($item.Extent.EndOffset -lt $cursorPosition) { $item.Extent.Text }
    }
    $context = $prior -join ' '
    foreach ($row in ('@data@' -split '\r?\n')) {
        $parent, $word, $label = $row.Split('|')
        if ($parent -ceq $context -and $word.StartsWith([string]$wordToComplete, [StringComparison]::Ordinal)) {
            if (!$label) { $label = $word }
            [System.Management.Automation.CompletionResult]::new($word, $word, 'ParameterValue', $label)
        }
    }
}"#
        }
        _ => return None,
    };
    Some(
        template
            .replace("@id@", &program.replace(['-', '.'], "_"))
            .replace("@prog@", program)
            .replace("@data@", table.trim_end_matches('\n')),
    )
}

fn render(shell: &str, program: &str, manifest: &str, mode: &str, trace: bool) -> Option<String> {
    if !valid_program(program) || manifest.contains(['\'', '\r', '\n', '\\']) {
        return None;
    }
    // Preserve the core Bash adapter's word breaks and destination filtering.
    let (base, fallback) = if shell == "bash" && !mode.is_empty() {
        (
            BASH,
            r#"    local key="\"${COMP_WORDS[1]-}\":{"
    if (( COMP_CWORD > 1 )) && [[ ${COMP_WORDS[1]} != extensions && $catalog != *"$key"* ]]; then
        _hug_complete
        return
    fi
"#,
        )
    } else {
        ("", "")
    };
    let template = match shell {
        "bash" => {
            r#"@base@_hug_@id@() {
    local catalog='@data@'
@fallback@    local word strip= index=$COMP_CWORD current="${COMP_WORDS[COMP_CWORD]-}"
    if (( index > ${#COMP_WORDS[@]} )); then index=1; current=; fi
    # Readline replaces only the suffix after a colon when it is a word break.
    if [[ $COMP_WORDBREAKS == *:* ]]; then
        if (( index >= 2 )) && [[ $current == : ]]; then
            strip="${COMP_WORDS[index-1]}:"
            current=
            index=$((index-1))
        fi
        while (( index >= 3 )) && [[ ${COMP_WORDS[index-1]} == : ]]; do
            strip="${COMP_WORDS[index-2]}:$strip"
            index=$((index-2))
        done
    fi
    COMPREPLY=()
    while IFS= read -r word; do COMPREPLY+=("${word#"$strip"}"); done < <(
        printf '%s\n' "$catalog" "${COMP_WORDS[@]:1:index-1}" "$strip$current" | command hug completion --stdin@mode@@quiet@
    )
}
complete -F _hug_@id@ @prog@"#
        }
        "zsh" => {
            r#"_hug_@id@() {
    local -a replies labels
    local word label
    local -i described=0
    while IFS=$'\t' read -r word label; do
        replies+=("$word")
        if [[ -n $label ]]; then
            described=1
            labels+=("$word -- $label")
        else
            labels+=("$word")
        fi
    done < <(printf '%s\n' '@data@' "${(@)words[2,CURRENT-1]}" "$PREFIX" | command hug completion --stdin@details@@quiet@)
    (( ${#replies} )) || return 1
    if (( described )); then compadd -d labels -- "${replies[@]}"; else compadd -- "${replies[@]}"; fi
}
compdef _hug_@id@ @prog@"#
        }
        "fish" => {
            r#"function _hug_@id@
    set -l args (commandline -opc)
    set -l current (commandline -ct)
    printf '%s\n' '@data@' $args[2..-1] "$current" | command hug completion --stdin@details@@quiet@
end
complete -c @prog@ -f -a '(_hug_@id@)'"#
        }
        "powershell" => {
            r#"Register-ArgumentCompleter -Native -CommandName '@prog@' -ScriptBlock {
    param($wordToComplete, $commandAst, $cursorPosition)
    $tokens = @('@data@')
    foreach ($item in ($commandAst.CommandElements | Select-Object -Skip 1)) {
        # A host replacing just the separator cannot insert a whole --name=value.
        if ($wordToComplete -eq '=' -and $item.Extent.EndOffset -eq $cursorPosition -and
            $item.Extent.Text -match '^--[^=]+=$') { return }
        if ($item.Extent.EndOffset -lt $cursorPosition) { $tokens += $item.Extent.Text }
    }
    $tokens += [string]$wordToComplete
    $tokens | & hug completion --stdin@details@@quiet@ | ForEach-Object {
        $pair = $_ -split "`t", 2
        $tip = if ($pair.Length -eq 2) { $pair[1] } else { $pair[0] }
        [System.Management.Automation.CompletionResult]::new($pair[0], $pair[0], 'ParameterValue', $tip)
    }
}"#
        }
        _ => return None,
    };
    Some(
        template
            .replace("@base@", base)
            .replace("@fallback@", fallback)
            .replace("@id@", &program.replace(['-', '.'], "_"))
            .replace("@prog@", program)
            .replace("@mode@", mode)
            .replace(
                "@details@",
                if mode.is_empty() {
                    " --descriptions"
                } else {
                    mode
                },
            )
            .replace(
                "@quiet@",
                if trace {
                    ""
                } else if shell == "powershell" {
                    " 2>$null"
                } else {
                    " 2>/dev/null"
                },
            )
            .replace("@data@", manifest),
    )
}
