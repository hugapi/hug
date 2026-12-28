# Household Clock

Use a fresh, writable copy of app.py in an empty folder. Use fictional
entries only. Run `hug tui app.py`, add **Paint** with unit **ml** under
Activities, then log 120 ml twice with a note on just one entry. In Journal,
select a row and correct its note or quantity. A stale revision requires
refreshing and choosing the row again. Start a timer with no quantity.
Choose Done in Journal and enter the amount when you finish it.

Close the terminal and reopen the same folder with `hug ui app.py` or
`hug web app.py` using the paired Flutter client. In Timeline, select Day,
Week or Month, then apply **No note** to find completed entries that need
context. Whitespace alone counts as empty. The new filter reads existing
records without changing the database. Renaming Paint updates linked
rows while keeping each logged unit. Cancelled timers stay out of totals.

The installed terminal rehearsal in tests/test_tui_application.py creates
five entries totaling 480 ml, corrects a note, rejects stale edits, renames
the activity Glaze and finishes a timer. No note selects one zero-ml entry.

## Send a movable Linux folder

For source alone run `hug build app.py`. The offline folder option needs
a trusted clean, relocatable python-build-standalone install tree with pip
and trusted compatible wheels on the sender. Use a fresh output name.
Include the paired Flutter wheel for ui and flutter-web.

```sh
hug build app.py --standalone --runtime "$RUNTIME" --wheel "$CORE" \
  --wheel "$FLUTTER" --output Clock --capability 'Write local demo.sqlite3'
```

Review source.hug, the files in app, the wheel hashes in wheels.json,
launch and the whole runtime before use. Verify the delivery independently.
Hashes describe inputs and cannot authenticate a folder. The builder runs
the supplied interpreter and pip, checks wheel dependencies offline and
does not infer application imports. Repeat --wheel for every dependency.
Preserve licenses, notices, symlinks and executable bits. Check redistribution
rights for the interpreter, its bundled libraries and every wheel separately.

Send the fresh folder before first launch to exclude local records.
Recipients with a compatible Linux x86-64 desktop can run `./launch ui`
or `./launch tui` and reopen from the same folder. Plain `./launch`
starts the local HTML host where supported. GTK 3, system libraries and
a display are still required for Flutter desktop. No automatic upgrade or
data migration is provided. Keep backups with SQLite sidecars. A change
from Python 3.12 to 3.14 changed the Unicode version for unique names in
testing. The store refused that database. Retain the original runtime and
review migration on a separate copy before switching.
