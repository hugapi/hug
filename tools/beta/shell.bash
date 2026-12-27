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
            printf '%s\n' 'Create a fresh private copy with hug-try records, schedule, team or blank.'
            return
        fi
        if [[ $# != 1 ]]; then
            printf '%s\n' 'Choose one of records, schedule, team or blank.' >&2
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
            schedule)
                cat <<'GUIDE'
Review file.py and hug.layout.toml. Run hug ui . or hug web .
Enter Saw and 2026-11-01T01:30. Choose Schedule with Occurrence unset.
This time occurs twice in Los Angeles. Choose earlier and save. Change
Saw to Drill, choose later and save again. Look for offsets -07:00 and -08:00.
Enter 2026-11-01 in both First and Last. Choose During to see both checks.
Use hug design . to change the timeline. No reminders are sent.
GUIDE
                ;;
            team)
                cat <<'GUIDE'
Inspect app.py and run hug check --strict app.py. When you trust the code,
run hug-team here. It prints two temporary codes and runs
hug web --no-open --sign-in app.py for this process only.

Keep the codes and link private. Open the complete URL in two browser
profiles on this computer. Paste just the code into Authorization and
sign in as Kim in one profile and Jo in the other.

Kim creates Cabinet. Jo chooses a project, searches for bin, selects
Cabinet and starts a Cut. As Kim, refresh Recent. Edit the row in both
profiles. Kim chooses Done, adds a note and saves. Jo tries saving
another note against the old revision. Expect a conflict.
Both members can edit every row. Use fictional data. Ctrl+C stops the
server. Run hug-team again here for fresh codes and the same saved rows.
GUIDE
                ;;
            blank) printf '%s\n' 'Run hug design . to create a function or begin in your Python editor.' ;;
        esac
    }
    complete -W 'records schedule team blank' hug-try
    hug-team() (
        set +x
        if [[ $# != 0 || ${PWD%/*} != "$HUG_BETA_HOME/projects" ||
              ${PWD##*/} != team-* || ! -f app.py || -L app.py ||
              "$(pwd -P)" != "$PWD" ]]; then
            printf '%s\n' 'Run hug-team in a trusted hug-try team folder containing app.py.' >&2
            exit 2
        fi
        if [[ ! -t 1 ]]; then
            printf '%s\n' 'Run in a private terminal to see the temporary codes.' >&2
            exit 2
        fi
        umask 077
        WORKSHOP_KIM=$("$VIRTUAL_ENV/bin/python" -IBS -c 'import secrets; print(secrets.token_hex(32))') || exit 1
        WORKSHOP_JO=$("$VIRTUAL_ENV/bin/python" -IBS -c 'import secrets; print(secrets.token_hex(32))') || exit 1
        export WORKSHOP_KIM WORKSHOP_JO
        printf 'Private workshop codes for this run only. Keep the link private.\nKim %s\nJo  %s\n' "$WORKSHOP_KIM" "$WORKSHOP_JO"
        exec "$VIRTUAL_ENV/bin/hug" web --no-open --sign-in app.py
    )
    hug-offline() {
        cat <<'GUIDE'
Start in shipping. Open hug design . or hug design --web .
Review a label change, save it, close studio and run hug ui . or hug web .
For a semantic HTML form use hug web --html calculate_shipping.

From any directory, try a fresh workspace. Each command enters a new folder,
prints how to reopen it and leaves earlier copies and their databases alone.
  hug-try records   # A timestamped dataclass, a rule and persistent history
  hug-try schedule  # A timeline and a calendar for inspection times
  hug-try team      # Two members, project search, shared edits and conflicts
  hug-team          # Run that trusted team copy locally with fresh codes
  hug-try blank     # Design first, then implement in your Python editor
Use fictional data. Close each app or stop its server before switching.
GUIDE
    }
    hug-morning() { cat "$HUG_BETA_HOME/projects/workshop/MORNING.md"; }
    hug-execution() { cat "$HUG_BETA_HOME/projects/execution/MORNING.md"; }
    [[ ! -f "$HUG_BETA_HOME/projects/workshop/MORNING.md" ]] || echo 'Type hug-morning for the workshop.'
    [[ ! -f "$HUG_BETA_HOME/projects/execution/MORNING.md" ]] || echo 'Type hug-execution for worker exercises.'
fi
