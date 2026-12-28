# Three applications to try

Use the matching Linux development wheel in a fresh Python 3.12 environment.
Start each exercise from the repository root. Inspect the files before
running them. The examples use fictional data. A local user with access to
the directory can read everything you enter.

## Convert an export and count records

Copy [the converter](../examples/csv_tool/file.py), its presentation settings
and [the optional report](../examples/csv_tool/report.py) to an empty folder.

```sh
trial=$(mktemp -d)
cp examples/csv_tool/file.py examples/csv_tool/file.hug.toml examples/csv_tool/report.py "$trial/"
cd "$trial"
hug inspect convert_csv
hug test convert_csv
hug run convert_csv '001;Oak' --source semicolon --target comma
hug run prepare_export --sheet.text '001;Oak' --sheet.source semicolon
```

The two examples should pass. The converter prints `001,Oak`. The report
returns `{"csv":"001,Oak","rows":1}`. It groups the input fields in an
ordinary dataclass and counts CSV records, so a quoted newline inside a cell
doesn't inflate the count. The original converter stays independent of Hug.
Use `hug inspect prepare_export` to see the fields. Try `pipe` for
`--sheet.source` and correct the rejected choice to `semicolon`.

Try `hug tui convert_csv`, `hug ui convert_csv` and
`hug web --html convert_csv` one at a time. The terminal needs an interactive
TTY. Desktop and `hug web convert_csv` need the matching Flutter client.
Enter `001;Oak` as text, select semicolon for source and comma for target,
then submit. The result should keep both leading zeros. The terminal lets
you select a field with Enter. Close each app before starting the next.

With the optional MCP SDK, review `hug mcp report.py:prepare_export --preview`.
Configure a local stdio client to start `hug mcp report.py:prepare_export` in
this directory with the same environment. Call `prepare_export` with
`{"sheet":{"text":"001;Oak","source":"semicolon"}}`. Expect the same
report under `structuredContent.result`. Use `file.py:convert_csv` to expose
only the original converter. Each server runs the selected trusted source.

## Keep a workshop journal

Start with [the local journal](../examples/linked_journal/file.py).
This exercise uses one local SQLite file with no sign-in. All readers can
see every event. Filtering changes the view only.

```sh
trial=$(mktemp -d)
cp examples/linked_journal/file.py "$trial/"
cd "$trial"
hug inspect file.py --data
hug run create_activity Glaze
hug run create_person Ari
hug run record 1 2 --note Kiln
hug run record 1 2
hug web --html file.py
```

Use the printed activity and person IDs if they differ from 1 and 2. A
blank name or missing person is rejected. Choose **No note** in the Recent
filter. Only the second event remains. Return to **All** and rename the
activity to Blue using its ID and revision. Both events now refer to Blue.
Submitting the earlier revision again requires a refresh.

Stop the server. With the matching Flutter client, open `hug ui file.py`
and resize the window. Check that both events still show Blue, then try
`hug web file.py` at a narrow width. Each host reads the same
`workshop.sqlite3` in this directory. Keep the file in place.

### Add a location to existing events

Close all writers and save the original file as `before.txt`. In the Event
dataclass, add `location: str = "Studio"` immediately after the note field.
This is a local schema exercise. Keep synchronized devices and outstanding
drafts out of it. The commands below import the edited file.

```sh
python -B -c 'import file; print(file.events.plan_migration())'
```

For the two events above expect `Migration(fields=('location',), records=2)`.
If the plan differs, stop and review the change. Choose a new backup path.

```sh
python -B -c 'import file; file.events.migrate(backup="before.db")'
python -B -c 'import file; print([s.record.location for s in file.events.snapshots().items])'
hug web --html file.py
```

Both locations should read Studio. The table still shows the original event
IDs, person, notes and renamed activity. To recover the old version, copy
`before.txt` as `file.py` and `before.db` as `workshop.sqlite3` into a
separate empty directory. See [linked records](linked-journal.md) for a
separate synchronization exercise.

## Send a calculator with a packing guide

Follow [Give someone a shipping calculator](application-sharing.md).
Transfer the two-page version. Inspect it and install it under a new name.
Try a bad weight, correct it, open the second page and reopen the calculator
to quote an international package. The [source](../examples/shipping/app.py)
keeps navigation and pickup instructions separate from the price function.

## Verification scope

The installed-wheel tests in [test_reference_apps.py](../tests/test_reference_apps.py)
exercise CLI calls, loopback HTML forms, a filtered read, a stale update,
SQLite migration and a fresh launch. [test_bundle.py](../tests/test_bundle.py)
checks the isolated module, including a source file that writes a marker
on import. To rerun both from the repository root, use the matching wheel.

```sh
python -IB -m unittest discover -s tests -p test_reference_apps.py
python -IB -m unittest discover -s tests -p test_bundle.py
```

The Linux rehearsal also checked a terminal submission, the Flutter session
responses for conversion and journal filtering, and a Python MCP SDK call.
The session checks do not verify window layout, keyboard focus or phone use.
