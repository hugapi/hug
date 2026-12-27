# Loaded only by the private beta's interactive Bash process.
unset HISTFILE PROMPT_COMMAND
PS1='(hug beta) \W $ '
source <("$VIRTUAL_ENV/bin/hug" completion bash)

hug-guide() {
    cat <<'GUIDE'
Start in shipping with file.py. Type hug run calc and press Tab to complete.

  hug run calculate_shipping 10       # Expect 12.5
  hug ui calculate_shipping           # Try 10 with International checked for 45
  hug web calculate_shipping          # Open the same app in a browser
  hug design calculate_shipping       # Edit the form in hug studio
  hug design --web calculate_shipping # Open hug studio in a browser

Close each window or press Ctrl+C to stop a server before continuing.
Use fictional data. Only run projects you trust.

Try another project from shipping
  cd ../board  && hug ui board.py
  cd ../board  && hug design board.py:home
  cd ../quotes && hug test quote_shipping --example International
  cd ../blank  && hug design .

Run hug docs --manual for offline help or hug-guide to see this again.
GUIDE
    printf 'Return to shipping with cd %q\n' "$HUG_BETA_HOME/projects/shipping"
    printf 'Run %q with status, update or rollback.\n' "$HUG_BETA_HOME/start"
    printf 'After a change, type exit and reopen with %q\n' "$HUG_BETA_HOME/start"
}

printf 'Welcome to hug 3 private beta preview.\n%s\n\n' "$HUG_BETA_VERSION"
hug-guide

if [[ ${HUG_APP_RENDERER-} == flutter ]]; then
    printf '\nFlutter apps and studio. Try hug-try records or hug-offline for a walkthrough.\n'
    hug-try() {
        if [[ $# == 0 ]]; then
            printf '%s\n' 'Create a fresh private copy with hug-try records, hug-try team or hug-try blank.'
            return
        fi
        if [[ $# != 1 ]]; then
            printf '%s\n' 'Choose one of records, team or blank.' >&2
            return 2
        fi
        local folder
        folder=$("$HUG_BETA_HOME/start" new "$1") || return
        [[ $folder == "$HUG_BETA_HOME/projects/$1-"* && ! -L $folder ]] || return 1
        builtin cd -- "$folder" || return
        printf 'Fresh folder. Return later with cd %q\n' "$PWD"
        case $1 in
            records)
                cat <<'GUIDE'
Inspect file.py with hug check --strict file.py and hug design .
Run hug ui . and try a reminder with zero minutes, then set 15 and save.
Close the app. Run hug web . to see the same history. No alarms are sent.
Use fictional tasks. Next try hug-try team from anywhere in this shell.
GUIDE
                ;;
            team)
                cat <<'GUIDE'
Inspect app.py and run hug check --strict app.py. To try two members locally,
paste the following block in this shell. It prints two temporary codes.

(
  export WORKSHOP_KIM="$(python -c 'import secrets; print(secrets.token_hex(32))')"
  export WORKSHOP_JO="$(python -c 'import secrets; print(secrets.token_hex(32))')"
  printf 'Kim %s\nJo  %s\n' "$WORKSHOP_KIM" "$WORKSHOP_JO"
  hug web --no-open --sign-in app.py
)

Keep the codes and private link to yourself. Open the complete URL in two
browser profiles. Kim creates Cabinet. Jo selects Cabinet and starts a Cut.
Refresh as Kim. Edit the row in both profiles, save one and try the stale edit.
Both members can edit every row. Use fictional data. Stop with Ctrl+C.
GUIDE
                ;;
            blank) printf '%s\n' 'Run hug design . to create a function or begin in your Python editor.' ;;
        esac
    }
    complete -W 'records team blank' hug-try
    hug-offline() {
        cat <<'GUIDE'
Start in shipping. Open hug design . or hug design --web .
Review a label change, save it, close studio and run hug ui . or hug web .
For a semantic HTML form use hug web --html calculate_shipping.

From any directory, try a fresh workspace. Each command enters a new folder,
prints how to reopen it and leaves earlier copies and their databases alone.
  hug-try records   # A timestamped dataclass, a rule and persistent history
  hug-try team      # Two members, project search, shared edits and conflicts
  hug-try blank     # Design first, then implement in your Python editor
Use fictional data. Close each app or stop its server before switching.
GUIDE
    }
    hug-morning() { cat "$HUG_BETA_HOME/projects/workshop/MORNING.md"; }
    hug-execution() { cat "$HUG_BETA_HOME/projects/execution/MORNING.md"; }
    [[ ! -f "$HUG_BETA_HOME/projects/workshop/MORNING.md" ]] || echo 'Type hug-morning for the workshop.'
    [[ ! -f "$HUG_BETA_HOME/projects/execution/MORNING.md" ]] || echo 'Type hug-execution for worker exercises.'
fi
