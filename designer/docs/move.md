# Move a form without losing its refresh connection

The [notebook exercise](../tests/test_move_runtime.py) has two buttons
that call `save`. Only **Save and refresh** updates the reader after
a successful submission. Put the buttons together and move the reader
beside the note. A move should change the order of controls on the page
while preserving each form's key and the event the table observes.

## Set up a local notebook

With [both wheels installed](../tools/README.md), start at the checkout
root in a POSIX shell. This [test provider](../tests/test_actor_runtime.py)
accepts fictional identities sent in headers. Keep the exercise local.
Use real authentication and review the reader and writer before using
such a pattern for actual notes.

```sh
DEMO=$(mktemp -d)
python -IB - "$DEMO" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, str(Path("designer/tests").resolve()))
from test_move_runtime import APP, AUTH, SCOPED

for name, data in {"app.py": APP, "auth.py": AUTH, "tasks.py": SCOPED}.items():
    (Path(sys.argv[1]) / name).write_bytes(data)
PY
cd "$DEMO"
hug design --web .
```

Choose `home` and check the provider in `auth.py`. Select each control
and check **Account**. The reader and both forms receive `_actor`.
The table named `feed` listens to `first.success`.

## Move both ends of the connection

1. Select **Save and refresh** and choose **Move component**.
   Set **Destination** to the column containing **Recent notes**,
   `0.2 · Column`. Use the position just after `summary`, before
   **Save only**.
2. Choose **Review move**. Only the reference `first` should move.
   Check that `key="first"`, the comment above the form assignment and
   `refresh_on=first.success` stay put. Acknowledge the review and
   choose **Save page change**.
3. Select `summary`, choose **Move component** and set **Destination**
   to `0.1 · Row`. Place it after **Write a note for yourself.**
   Review and save. The page now returns the following layout.

```python
    return hug.column(
        hug.heading("My notebook"),
        hug.row(hug.text("Write a note for yourself."), feed),
        hug.column(hug.heading("Recent notes", level=2), first, last),
    )
```

Check the reading order. The **Recent notes** heading now precedes
the forms. After trying undo and redo, [change that heading](guarded-display.md)
to **Add a note** or move it back above the table.

**Undo page change** reverses the most recent saved move after another
review. **Redo page change** restores it. If the page, provider or
functions have changed elsewhere, return to the latest source before
reviewing another move. Stored notes stay in place.

## If the move is unavailable

A group must keep at least one child. Move an entire row or column to
keep its children together. A group cannot enter its own descendants.
A keyed group changes the identity of its contents, so crossing that
boundary requires a decision in Python. Keep comments attached to the
intended statements and resolve unknown controls or providers in the
source. [hug's movement guide](../../docs/movement.md) explains how
positions are counted before the move.

## Check the saved result

Use the [paired test environments](runtime.md) to verify the saved
Python with a separate hug worker.

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_move_runtime.py" -v
```

On 25 December 2026 all four tests passed on Linux x86-64 with CPython
3.12.16. The tests moved both placements, checked exact Python and
Windows line endings, reversed a move and refused an undo after outside
edits to the source, provider or functions. A public row moved with
its internal comment. On the saved protected page both buttons still
saved a note. Only `first` refreshed the reader. Another account could
not see those notes and the worker refused a revoked account.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 at `e90cdcf6` | `865c50992d0fa888a24411e61306c0c3ec1902445d82d1d1ddfe2888a91b783f` |
| hug-studio 0.1.0a1 | `8bc83f2ad4854edc0eac41baf7b59b29c70556f10cbf7516d3942f1ddb150766` |
