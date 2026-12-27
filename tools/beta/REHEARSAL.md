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
