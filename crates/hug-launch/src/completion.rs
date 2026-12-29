//! Shell adapters send tokens via stdin, never as process arguments. Scripts
//! embed an inert, public snapshot so pressing Tab never imports the project.
pub fn script(shell: &str, program: &str, manifest: &str) -> Option<String> {
    render(shell, program, manifest, "")
}

/// Keep the public command snapshot separate from the process arguments.
pub fn extension_script(shell: &str, manifest: &str) -> Option<String> {
    render(shell, "hug", manifest, " --extensions")
}

fn render(shell: &str, program: &str, manifest: &str, mode: &str) -> Option<String> {
    if !program.starts_with(|c: char| c.is_ascii_alphanumeric())
        || !program
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || "._-".contains(c))
        || manifest.contains(['\'', '\r', '\n', '\\'])
    {
        return None;
    }
    let template = match shell {
        "bash" => {
            r#"_hug_@id@() {
    local word
    COMPREPLY=()
    while IFS= read -r word; do COMPREPLY+=("$word"); done < <(
        printf '%s\n' '@data@' "${COMP_WORDS[@]:1:COMP_CWORD-1}" "${COMP_WORDS[COMP_CWORD]-}" | command hug completion --stdin@mode@ 2>/dev/null
    )
}
complete -F _hug_@id@ @prog@"#
        }
        "zsh" => {
            r#"_hug_@id@() {
    local -a replies
    replies=("${(@f)$(printf '%s\n' '@data@' "${(@)words[2,CURRENT-1]}" "$PREFIX" | command hug completion --stdin@mode@ 2>/dev/null)}")
    [[ -n $replies[1] ]] && compadd -- "${replies[@]}"
}
compdef _hug_@id@ @prog@"#
        }
        "fish" => {
            r#"function _hug_@id@
    set -l args (commandline -opc)
    printf '%s\n' '@data@' $args[2..-1] (commandline -ct | string collect -N | string trim -r -c \n) | command hug completion --stdin@mode@ 2>/dev/null
end
complete -c @prog@ -f -a '(_hug_@id@)'"#
        }
        "powershell" => {
            r#"Register-ArgumentCompleter -Native -CommandName '@prog@' -ScriptBlock {
    param($wordToComplete, $commandAst, $cursorPosition)
    $tokens = @('@data@')
    foreach ($item in ($commandAst.CommandElements | Select-Object -Skip 1)) {
        if ($item.Extent.EndOffset -lt $cursorPosition) { $tokens += $item.Extent.Text }
    }
    $tokens += [string]$wordToComplete
    $tokens | & hug completion --stdin@mode@ 2>$null | ForEach-Object {
        [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
    }
}"#
        }
        _ => return None,
    };
    Some(
        template
            .replace("@id@", &program.replace(['-', '.'], "_"))
            .replace("@prog@", program)
            .replace("@mode@", mode)
            .replace("@data@", manifest),
    )
}
