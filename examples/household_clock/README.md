# Household Clock

## Try the actions with Python

From the checkout with only Hug core installed, run

```sh
python -IB examples/household_clock/walkthrough.py
```

The script creates a temporary journal and removes it on exit. Two Paint
logs total **240 ml**. It checks that rejecting **−10** leaves the entry
unchanged, corrects one log to **150 ml** and marks it Checked. After
renaming Paint to Glaze and reopening the journal, expect **270 ml**
under Glaze, with **120 ml** Pending and **150 ml** Checked.

## Check the day's paint use

Use fictional entries in a fresh, writable folder containing only this
example's app.py. The three clients below share demo.sqlite3 in that
folder. Use one installed Hug environment with the paired Flutter client.
If you already have a fictional journal from the earlier example, read
**Upgrade a copy** before opening it with this version.

1. Run `hug tui app.py`. Press **4** for Activities. Use Tab to move and
   Enter to edit or submit. Create **Paint** with unit **ml**, leaving
   the timer settings at zero. Press **1** for Home. Open Activity, submit
   an empty search and select Paint. Leave Action at Log. Record **120**
   twice, with blank notes. Press **3** for Timeline. Expect two logs
   totaling **240 ml**. Quit with **q**.
2. In the same folder run `hug ui app.py`. In Journal choose Edit on the
   latest row. Try **-10** for Quantity and press Correct. Check that the
   error identifies the amount and the original row is unchanged. Replace
   the draft amount with **150**, enter **Cabinet** for Note and press
   Correct. Timeline now totals **270 ml**. Choose **With note** and
   **Apply filters** to see one log of **150 ml**. Close the window.
3. Run `hug web app.py`. Edit the Cabinet row in Journal. Set Review to
   **Checked** and press Correct. In Timeline choose **Checked** under
   Review and apply the filters. The **150 ml** result should stay visible
   when you resize the browser. Stop the local server.
4. Reopen `hug tui app.py`. In Timeline use Enter on Review to cycle
   through **All**, **Pending** and **Checked**. Pending leaves **120 ml**
   to check. **No note** also finds that entry. Whitespace counts as empty.
   If another client saved a correction first, refresh Journal, select the
   row again and compare the new values before resubmitting.

Timeline groups completed logs by local finish time. Day shows separate
hours, including both offsets when the clock goes back. Week starts on
Sunday. Week and Month show daily totals. Add the rows for the period
if the logs span multiple buckets. Renaming Paint to Glaze updates linked
rows. Changing the activity unit leaves previous amounts in their original
units. To time a job, use Start with no quantity. In Journal choose Done
and enter the amount, including zero if appropriate. Running timers must
finish before you check them. Cancelled entries stay out of totals.

## Read one page from the command line

In the same fictional journal folder, try

```sh
hug run app.py:recent --limit 1
hug run app.py:timeline --review Checked --limit 1
```

Each command prints JSON with `items` and `next_cursor`. If `next_cursor`
is a string, repeat the command with `--cursor` and that exact value.
Keep the reader and filters the same. Stop at `null`. Omit `--cursor`
to start again after a change. The CLI prints the journal fields,
including notes, so keep its output local.

`catalog` and `recent` read up to 100 stored rows at a time and default
to 10 and 8 respectively. `timers` and `timeline` default to 20 and
page through computed rows. A positive limit bounds the rows returned,
even though computing them can require reading the whole journal.

## Change units while a timer runs

In a fresh copy, create **Paint** with unit **ml** and **10** minutes.
Log **120**, then start a timer with Minutes Ago set to **15** and no
quantity. Edit the activity to **Glaze**, unit **L**, **30** minutes.
Create a second activity called **Paint** with unit **ml**. Reopen Home.
The Glaze timer should already be over its original ten minutes.

In Journal finish that timer with **150**, note **Cabinet** and review
**Checked**. The timer still uses ml. Log **0.25** for Glaze and **50**
for the new Paint. Reopen Timeline. Across the relevant hours, expect
**270 ml** and **0.25 L** for Glaze and **50 ml** for Paint. Apply
**Checked** and **With note** together to see only **150 ml** for Glaze.

Each event links to an activity ID and keeps the unit and duration it
started with. Home and Timeline read events first and look up linked
activities in batches. This lets another client add a new activity and
its first log while a refresh starts. Refresh again to see later changes.
A refresh spanning multiple pages does not freeze the whole database.

## Upgrade a copy

The previous sample at `2b0eae17` had no review field. To rehearse this
change, complete step 1 with that version. Stop all clients. Keep the
original folder intact, including SQLite sidecars. Copy the whole folder
to a new private location and replace only app.py there with this version.
Use the same Python and Hug installation. From the copy, inspect the plan
for this trusted example.

```sh
python -B -c 'from app import events; print(events.plan_migration())'
```

Expect only `review` and the existing event count (two in step 1).
Stop on a different change or an unexpected count. Choose a new backup
name. Apply once on the copy and continue at step 2.

```sh
python -B -c 'from app import events; print(events.migrate(backup="before.sqlite3"))'
```

Existing entries start **Pending**. Check IDs, revisions and amounts
against the original. To go back, stop the clients and reopen the original
folder with its earlier app.py. Keep any newer work separate.

From the checkout, run these installed tests for the upgrade, clock
changes, stale submissions, linked rename and timer completion.

```sh
python -IB tests/test_household_clock.py
python -IB tests/test_household_relationships.py
python -IB tests/test_tui_application.py
```

## Share just the source

Run `hug build app.py` and send only `app.hug`. It leaves the journal
behind. The recipient needs a matching Hug environment and should
keep it in place. Inspect the source before installing into a fresh folder.

```sh
hug install app.hug --inspect
hug install app.hug --to Clock
./Clock/launch tui
```

Quit with **q** and repeat the last command to reopen the journal in
`Clock/demo.sqlite3`. For a folder that brings its own Python, use the
separate build below.

## Send a movable Linux folder

On the sender, set `RUNTIME` to a trusted, clean, relocatable
python-build-standalone install tree with pip. Set `CORE` and `FLUTTER`
to the paths of the trusted matching Hug and Hug Flutter wheels.
Use a fresh output name.

```sh
hug build app.py --standalone --runtime "$RUNTIME" --wheel "$CORE" \
  --wheel "$FLUTTER" --output Clock --capability 'Write local demo.sqlite3'
```

Review source.hug, the files in app, the wheel hashes in wheels.json,
launch and the whole runtime before use. Verify the delivery independently.
Hashes describe inputs and cannot authenticate a folder. The builder runs
the supplied interpreter and pip, checks wheel dependencies offline and
does not infer application imports. Repeat --wheel for every dependency.
An omitted app-only import can still fail on first use. On a disposable
copy, try each feature that uses another package. For a function with a
reviewed example, use `./launch test --example NAME`. If a module is
missing, rebuild with its trusted wheel. If Flutter is absent, try
`./launch tui` or rebuild with the matching Flutter wheel.

The builder adjusts pip's standard Python entry scripts in runtime/bin
to use the neighboring interpreter and updates the installed RECORD.
Custom scripts and native libraries may still depend on fixed paths.
Preserve licenses, notices, symlinks and executable bits. Check redistribution
rights for the interpreter, its bundled libraries and every wheel separately.

Send the fresh folder before first launch to exclude local records.
Recipients with a compatible Linux x86-64 desktop can run `./launch ui`
or `./launch tui` inside Clock and reopen from the same folder. The
journal lives in `app/demo.sqlite3` inside Clock. Plain `./launch`
starts the local HTML host where supported. GTK 3, system libraries and
a display are still required for Flutter desktop. No automatic upgrade or
data migration is provided. Keep backups with SQLite sidecars. A change
from Python 3.12 to 3.14 changed the Unicode version for unique names in
testing. The store refused that database. Retain the original runtime and
review migration on a separate copy before switching.

### Rehearse delivery

From the checkout on Fedora x86-64 with Bubblewrap, tmux and the private
desktop tools used by Flutter's native smoke test, run the following with
system Python and an installed sender. Use a short private temporary path
for the display and terminal sockets.

```sh
/usr/bin/python3 -IBu tools/check_portable_clock.py \
  "$SENDER/bin/hug" "$RUNTIME" "$CORE" "$FLUTTER"
```

The check builds a fresh folder and reports its regular file bytes before
use. It opens `launch tui` in an offline namespace, logs 120 ml, moves the
folder and opens `launch ui`. The desktop must reject −10, save 150 ml as
Checked and find it in the filtered Timeline. After a second move, both
clients must reopen the correction. Times include process startup through
the first visible heading. The test uses paths with spaces and separate
private displays. It shares the host kernel, libraries, locale, fonts,
time zone, shell and dirname. It does not qualify another distribution.

One Fedora 45 x86-64 run with glibc 2.44, GTK 3.24, CPython 3.14.10,
core `f163fdc9` and Flutter client `8eef1442` measured 177,306,113 bytes
before use. The terminal heading appeared in 485 and 595 ms. The two
desktop launches took 3,969 and 4,302 ms. A separate 128,247,981-byte
Clock without Flutter reported the missing client on `launch ui`, then
accepted the log through `launch tui`. These are individual observations
on one machine. Recheck the actual folder on the intended recipient.
