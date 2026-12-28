# Five minutes from a blank folder

Open `hug docs --manual` in another terminal. Work in an empty directory.
Save each version as `file.py`. Close the window or stop a server with
Ctrl+C before changing code. Run only trusted files. Inspection and
preview work without importing them.

## Try the private beta examples

In a Flutter beta shell with the matching examples installed, type
`hug-try records`. Each `hug-try` command creates and enters a fresh
private folder, prints the command to reopen it and leaves earlier
work alone. No application code runs until you launch the app.

1. Inspect `file.py` and open `hug design .`. Find the task fields.
   Close studio and run `hug ui .`. Try a reminder at zero minutes,
   correct it to 15 and save. The table shows a new timestamped task.
   Close the app and run `hug web .` to check that the task is still there.
   The reminder is a stored preference. It sends no alerts.
2. Stop the server with Ctrl+C and type `hug-try team`. This is a
   separate example with an empty history. Review `app.py`, then run `hug-team` for
   [a shared workshop](workshop-team.md) in two local browser profiles.
   Try editing one session in both profiles and saving both versions.
3. Stop the server and type `hug-try blank` to start your own project.
   Run `hug design .` to start visually or try the Python steps below.

Try `hug-try schedule` for a [timeline and calendar](temporal.md#a-timeline-and-calendar-in-the-private-beta)
with a date range and a repeated hour.

Keep these trials fictional. Choosing another example never copies your
existing settings, credentials or data. The beta checks the source archive
for the version in this shell. On older installations without the archive,
use a new empty directory and follow the steps below.

## One input

```python
def ticket(activity):
    return f"Practice · {activity}"
```

Run `hug ui ticket`, then `hug web ticket`. Enter `007`. Selecting this
ordinary function by name passes all three characters as text. Add a
type to join automatic layout.

## Two tools

```python
from typing import Literal


def ticket(activity: Literal["Sketch", "Read"], minutes: int = 10):
    return f"{activity} · {minutes} minutes"


def hours(minutes: int):
    return minutes / 60
```

Run `hug ui .` or `hug web .`. Try the choices and convert 90 minutes.
Open `hug design .` or `hug design --web .`. Select ticket, change the
Minutes label, review the diff and save. Close studio and reopen the
app. Reset the override in studio to restore the default.
See [presentation settings](presentation.md).

To review a module before importing it, try `hug ui --project-browser .`.
This opens the browser of local source files even if there is only one.
In a larger project, `hug web --project-browser . --package shop.billing`
starts at the public package `shop/billing`. Search and Up navigation
stay within that branch. Choose a module, review its imports and open it
only if you trust the code. A package is a navigation scope. It cannot
restrict the files that trusted Python can import. To choose a different
module after opening one, close the app and browse again. For a protected
root page use a dedicated launch such as `hug ui --sign-in app.py`.

To choose which modules appear in the Flutter project picker, edit
`hug.layout.toml`. Use project-relative paths even inside package settings.

```toml
[project]
excluded_modules = ["scratch.py"]

[packages.shop]
included_modules = ["shop/billing.py", "shop/catalog.py"]
```

New modules outside `shop` appear automatically. Inside `shop`, only the two
listed files appear. Each package can narrow its parent's choices. An empty
`included_modules = []` hides everything in that scope. Remove the setting
to inherit the parent’s choices. Listing `shop/__init__.py` controls its own
declarations separately from the modules inside it.

Picker search follows the same choices. Hiding a file also prevents `hug ui .`
and `hug web .` from opening it automatically when it is the only file.
Direct file launches, source inspection and Python imports remain available.
Use access rules to protect data.

## Add a rule and a case

Keep hours if you like. Replace ticket and its imports with this version.

```python
from typing import Annotated, Literal

import hug

Positive = Annotated[int, hug.Range(ge=1)]


@hug.example(activity="Read", minutes=15).named("Quarter").returns("Read · 15 minutes")
def ticket(activity: Literal["Sketch", "Read"], minutes: Positive = 10):
    return f"{activity} · {minutes} minutes"
```

Run `hug inspect ticket --examples`, then `hug test ticket --example Quarter`.
Try `hug run ticket Read --minutes 0`. The adapter refuses zero before
calling ticket. Direct Python calls keep ordinary Python semantics.
See [bounds and guarantees](invariants.md).

## A journal that remembers

Start in another empty folder. In the private beta you can also open
`$HUG_BETA_HOME/projects/foundation/practice` for an editable copy.
Save this as `file.py`. With the matching Flutter client, run
`hug ui --flutter file.py` or `hug web --flutter file.py`. Use fictional
entries. If your existing copy predates row selection, use a fresh
directory to keep your edits.

```python
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal

import hug

Positive = Annotated[int, hug.Range(ge=1)]


@dataclass
class Session:
    recorded: datetime
    activity: str
    minutes: int
    note: str


sessions = hug.store.sqlite("practice.sqlite3").collection("sessions", Session)


def record(activity: Literal["Sketch", "Read"], minutes: Positive = 10, note: str = ""):
    """Save a practice session."""
    entry = sessions.add(Session(datetime.now(UTC), activity, minutes, note))
    return f"Saved entry {entry}."


def correct(entry: Positive, revision: Positive, minutes: Positive):
    """Only the practice time changes."""
    try:
        sessions.update(entry, revision, minutes=minutes)
        return f"Updated entry {entry}."
    except hug.store.Conflict:
        raise hug.InputError(
            "revision", "Check the latest entry and revision."
        ) from None


def _row(item):
    event = item.record
    return {
        "entry": item.id,
        "revision": item.revision,
        "activity": event.activity,
        "minutes": event.minutes,
        "note": event.note,
        "time": event.recorded.astimezone().strftime("%b %d %H:%M"),
    }


def recent(cursor=None, limit=5):
    return sessions.snapshots(cursor, limit).map(_row)


@hug.page("/")
def practice():
    add = hug.form(record, clear_on_success=["note"])
    edit = hug.form(correct)
    return hug.column(
        hug.heading("Practice journal"),
        hug.row(add, edit),
        hug.table(
            recent,
            columns=["entry", "revision", "time", "activity", "minutes", "note"],
            page_size=5,
            refresh_on=(add.success, edit.success),
            edit=edit.from_row(
                identity="entry", revision="revision", fields={"minutes": "minutes"}
            ),
        ),
    )
```

1. Record 10 minutes of Sketch with a note. The table refreshes after
   saving. The note clears. Try zero and verify the draft survives.
2. Choose **Edit entry 1** on the row. Change 10 to 15 and press
   **Correct**. Its revision advances and its timestamp stays the same.
   To try a conflict, select the same row in two windows before saving.
   Only the first write succeeds. Refresh the other window and compare
   its draft with the latest row. Choosing Edit again asks before
   replacing your draft.
3. Close the app. Run `hug web --flutter file.py` in the same folder. Add
   `"Write"` to the choices, restart and check history. The stored field
   is a string so changing the choices keeps the schema.

The table copies only the columns you name. The keys in `fields` are
form inputs and the values are displayed column names. In the workshop
journal, `{"new_quantity": "quantity"}` prefills a differently named
input. The identity and revision columns match the writer's parameter
names. Selecting a row never submits. The Flutter client keeps that
revision fixed even when the table refreshes. Semantic HTML still shows
the manual fields.

Use non-null text and numeric inputs for corrections. The writer must
check permission for the specific row on every submission. Someone
can send different values even when a control appears read-only.
This single-user lesson permits all local corrections to minutes.
`sessions.update` checks the revision in the write itself.

## Keep these operations handy

| Python | What it does |
| --- | --- |
| `db = hug.store.sqlite("practice.sqlite3")` | Choose a file relative to the working directory. Keep it outside published assets. |
| `db.collection("sessions", Session)` | Bind a record schema. Back up before changing it. |
| `db.backup("before.sqlite3")` | Write a separate backup to a new destination. |
| `sessions.add(record)` | Insert and return the ID. |
| `sessions.recent(cursor, limit)` | Read newest insertions first. |
| `sessions.snapshots(cursor, limit)` | Also get each ID and revision. |
| `page.map(_row)` | Transform only the loaded page and retain its next cursor. |
| `sessions.update(entry, revision, minutes=15)` | Change one observed version. A conflict leaves stored data alone. |
| `hug.form`, `hug.table` | Choose actions and visible columns. Link success to a fresh read with `refresh_on`. |

Store UTC timestamps and display local time. If a read fails after saving,
refresh the view. Repeating the write can create a duplicate. A form rule
cannot protect a direct store call. See [storage and correction](2.-message-board.md#correct-a-saved-record)
and [success behavior](form-success.md).

## When something goes wrong

- No form? Try `hug list` and select a name. Use `file.py:function`
  for duplicates. Check `hug inspect ticket` for an unresolved annotation.
- History empty? Check your working directory and database filename.
- In the paired Linux trial, `hug ui file.py` and `hug web file.py`
  use Flutter by default. Open the same source in `hug design .`
  or `hug design --web .` for visual editing. Android experiments
  and iPhone builds are separate. This journal runs locally on one
  computer and provides no device synchronization.

See the [command reference](commands.md), [first steps](1.-first-steps.md),
[message board](2.-message-board.md) and [troubleshooting](troubleshooting.md).
