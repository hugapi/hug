# Only new terminals with a compatible preview load this file.
source "$HUG_BETA_HOME/shell.bash"

# Scope the migration trial to this shell. An editor or child process must
# never inherit a switch that changes its reviewed command.
_hug_flutter_first=0
hug-flutter() {
    _hug_flutter_first=1
    printf 'Flutter selected for ui, web and design in this terminal. Use hug web --html for a semantic page.\n'
}

hug() {
    if [[ $_hug_flutter_first == 1 ]]; then
        case "${1-} ${2-} ${3-}" in
            "web --html "*|*" --help "*|*" -h "*|*" --flutter "*|"design --web --flutter") ;;
            "ui "*|"web "*|"design "*) set -- "$1" --flutter "${@:2}" ;;
        esac
    fi
    case "${1-} ${2-} ${3-}" in
        "ui --flutter "*|"web --flutter "*|"design --flutter "*|"design --web --flutter")
            "$VIRTUAL_ENV/bin/python" -IB "$HUG_FLUTTER_PREVIEW/dispatch.py" "$@" ;;
        *) "$VIRTUAL_ENV/bin/hug" "$@" ;;
    esac
}

# Delegate target discovery to the installed CLI with just the private
# renderer flag removed. Keep Readline's words intact, including empty ones.
_hug_flutter_targets() {
    local -a COMP_WORDS=("$@")
    local COMP_CWORD=$((COMP_CWORD - 1)) word browser=
    _hug_complete
    local -a candidates=("${COMPREPLY[@]}")
    COMPREPLY=()
    for word in "${COMP_WORDS[@]:1:COMP_CWORD-1}"; do
        if [[ $word == --web ]]; then browser=yes; fi
    done
    for word in "${candidates[@]}"; do
        case "$word" in
            --no-open) [[ ${COMP_WORDS[1]} == web || $browser ]] || continue ;;
            --web) [[ ${COMP_WORDS[1]} == design ]] || continue ;;
            -*) continue ;;
        esac
        COMPREPLY+=("$word")
    done
}

_hug_preview_complete() {
    local position=2
    case ${COMP_WORDS[1]-} in
        ui|web) ;;
        design) if [[ ${COMP_WORDS[2]-} == --web ]]; then position=3; fi ;;
        *) _hug_complete; return ;;
    esac
    if (( COMP_CWORD > position )) && [[ ${COMP_WORDS[position]} == --flutter ]]; then
        _hug_flutter_targets "${COMP_WORDS[@]:0:position}" "${COMP_WORDS[@]:position+1}"
    else
        _hug_complete
        if (( COMP_CWORD == position )) && [[ --flutter == "${COMP_WORDS[position]-}"* ]]; then
            [[ " ${COMPREPLY[*]} " == *" --flutter "* ]] || COMPREPLY+=(--flutter)
        fi
    fi
}
if declare -F _hug_complete >/dev/null; then
    complete -F _hug_preview_complete hug
fi

printf '\nType hug-flutter to try the Flutter app and studio commands for this terminal.\n'
printf 'Or select Flutter for one command in a trusted project.\n'
printf '  hug ui --flutter calculate_shipping\n  hug web --flutter calculate_shipping\n'
printf '  hug design --flutter calculate_shipping\n  hug design --web --flutter calculate_shipping\n'
printf 'Type hug-offline for examples. A fresh terminal restores the established commands.\n'

hug-offline() {
    cat <<'GUIDE'
From shipping, run cd ../blank. Keep any existing work. Use fictional data.
Write a typed function in file.py or run hug design --flutter . and choose
New function. Review and save, implement the body in your editor, then
Refresh. Try hug list. Use typing.Literal for choices and str = "" for notes.

Run hug ui file.py or hug web file.py. Add --flutter before file.py to
try the preview. After edits, close the window or stop the server with
Ctrl+C, run hug check --strict file.py and launch again.

Read ../board/board.py for a UTC timestamp, SQLite and a table that
refreshes after saving. See ../workshop/journal/file.py for updates
with an entry and revision. Reopen from the same folder.

After writing your actions and reader, use hug design . and Ctrl+N for a
new page. For local guides run hug docs --manual.
GUIDE
}


hug-morning() {
    cat "$HUG_BETA_HOME/projects/workshop/MORNING.md"
}

if [[ -f "$HUG_BETA_HOME/projects/workshop/MORNING.md" ]]; then
    printf '\nType hug-morning for the workshop guide. Try cd ../workshop/journal && hug ui file.py\n'
fi

hug-execution() {
    cat "$HUG_BETA_HOME/projects/execution/MORNING.md"
}

if [[ -f "$HUG_BETA_HOME/projects/execution/MORNING.md" ]]; then
    printf '\nType hug-execution to try one function from several clients, or hug execution for syntax.\n'
fi
