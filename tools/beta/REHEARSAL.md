# Rehearse a Flutter beta update offline

Run from the repository root on Linux with Python 3.12. Set
`PREVIOUS_STUDIO` and `CANDIDATE_STUDIO` to the directories holding the
two verified studio wheel files. Set `SDK` to the offline directory with
the exact wheels pinned in `launcher.py`. Set `CANDIDATE` to a current
trial including the records, team and schedule samples. The directories can be shared
only when both reports refer to the same studio wheel bytes.

```sh
python3.12 -IB tools/beta/rehearse.py \
  --flutter target/trial-be2eac09 "$CANDIDATE" \
  --previous-studio-wheels "$PREVIOUS_STUDIO" \
  --studio-wheels "$CANDIDATE_STUDIO" --aws-sdk "$SDK" --check-samples
```

Each trial supplies `verified.json`, the core wheel under `dist/` and its
Flutter wheel under `renderer/`. For `--check-samples`, the candidate
also needs its matching source archive under `dist/`. A rollback slot
can lack these samples. Keep the trial reports and source packages intact.

The command creates a throwaway home under `target/` and uses the real
staging, installation, loopback smoke tests, completion and rollback
commands. A fake editor wrapper prepends a separate executable directory
and opens a private draft. The check never launches a real editor. Two
Python sessions keep making shipping calls from their original slots.
After a successful switch and a no-op, the test rolls back, corrupts the
scratch protocol receipt, verifies refusal and recovers the newer slot.

## Exercise the installed apps from the terminal

For an additional Linux check, use a Python 3.12 environment with Playwright
and append `--chromium "$CHROMIUM"` to the preceding command. Supply a trusted
local Chromium executable. Leave `--check-samples` enabled. The candidate needs
the matching workshop samples in its source archive. The checkout supplies
the two Flutter browser exercises. No browser tooling is added to either slot.

This opens the stand-in editor shell on a controlling terminal, creates fresh
copies with `hug-try`, then checks the following before rollback.

- **Schedule** saves both occurrences of 01:30 in Los Angeles on November 1,
  2026 and filters the calendar to that day.
- **Team** checks the source, refuses redirected output and starts the actual
  `hug-team` command. Two isolated Chromium profiles use the temporary codes
  printed by that process. They exercise project lookup, competing edits,
  interrupted saves, revocation and reconnect. The browser exercise also
  checks change notices when the sample opts into `notify_peers`.
- **Shutdown** sends Ctrl+C, checks that neither member variable remains
  set in Bash and looks for the codes and link fragment in the sample files.
  The terminal transcript stays in memory. The stand-in editor must still
  resolve after the server stops.

## What this does not change

The rehearsal starts with the checkout's current `launcher.py` (installed
as `start`), `shell.bash` and `smoke.py`. It does not replace these files
in an existing beta home. Ordinary staging updates the available report
and package cache. A preexisting installation needs a separately reviewed
launcher and shell refresh to provide `start new` and `hug-try`. Preserve
local customizations and rollback copies. Never initialize an existing home
again. A passing run does not certify the user's editor or activate an update.

## Refresh the two managed scripts separately

For an initialized private Flutter home, first inspect the planned change.

```sh
python3.12 -IB tools/beta/refresh_launcher.py "$BETA_HOME"
```

After rehearsal and review, use the same checkout and add `--apply`.
The helper recognizes the original be2eac09 scripts and its deployed
launcher variant with a single unwrapped usage message. It refuses
customizations or links. It saves the original files as
`start.before-hug-try` and `shell.bash.before-hug-try`. It uses the
switch lock and replaces each script atomically, launcher first. If
interrupted, repeat the same command. Run with `--restore` to put the
checked backups back in reverse order. Both commands retain backups.

This does not switch packages, edit editor wrappers or replace projects.
Existing shells retain their definitions. When switching back to an older
package with no sample archive, use `hug-try blank`.

## Recorded scratch run

On Linux with CPython 3.12.16 and Chromium headless shell build 1194, the
optional browser check passed for core `7b28f852`, studio `ba02888c` and
Flutter wheel digest beginning `99b92827`. The rehearsal upgraded from
`be2eac09` / `81f678de`, ran both apps, rolled back, refused the altered
protocol receipt and recovered the candidate. Both pinned Python processes
and the edited shipping file survived. This candidate used refresh on
return. The test used a QuickPython stand-in and disposable local data.

For a release change, select `--release-upgrade` in tools/check_candidate.py.
The previous release must be older. The driver writes a new SQLite rate
under the candidate, reads it under the previous release, restores the
original database and reinstalls the candidate. The same-version protocol
gate still requires a strictly newer protocol. A rebuilt wheel with an
unchanged protocol needs a separate byte comparison and force reinstall.
Existing private installations must retain a smoke checker that understands
both slots before switching. Staging a report does not replace that script.

For an existing Flutter home, first copy its launcher, shell and smoke checker
into an isolated rehearsal home. Recreate the old slot there. Save the old
checker outside the home, stage the reviewed tools/beta/smoke.py beside it
and replace smoke.py by atomic rename. Run update, rollback and update again
there before making the same backed-up replacement in the live home. Refuse
a changed launcher or receipt. Restore the saved checker if abandoning the
upgrade after rollback. These checks cover the disposable application table
and developer slots. They do not certify Studio history or task store migration.
