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
