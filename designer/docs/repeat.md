# Give each copy its own feedback and pagination

A notebook shows a form and a list of recent notes. Add a quick-entry
form near the top and a second list below it. Both forms should save to
the current account. A successful submission should refresh only the
list connected to that form.

## Set up the exercise

With the [paired installation](../tools/README.md), run this from the
checkout root in a POSIX shell. This copies a [working example](../tests/test_repeat_runtime.py)
without importing the app. Keep the [test identities](../tests/test_actor_runtime.py)
local. The notes are fictional and vanish when the worker stops.

```sh
DEMO=$(mktemp -d)
python -IB - "$DEMO" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, str(Path("designer/tests").resolve()))
from test_repeat_runtime import APP, AUTH, TASKS

for name, data in {"app.py": APP, "auth.py": AUTH, "tasks.py": TASKS}.items():
    (Path(sys.argv[1]) / name).write_bytes(data)
PY
cd "$DEMO"
hug design --web .
```

Open `home`. The existing form's Python name is `editor`. Its default
key is `save`, the action name. The table reads `recent` after
`editor.success`. In `tasks.py`, check how the two functions use the
verified account. The reader also returns a private field called
`_owner`. Keep it out of **Public columns**.

## Add the second pair

Choose **Manage page** → **Insert component** for each addition. Use
the outer column as **Parent**. Each addition has its own review.

1. For **Form**, choose `save · tasks.py` as the **Form action**.
   Select **Use another copy**. Enter `quick` for **Local binding**,
   **Quick save** for **Button caption** and **After My notes · 1** for
   **Position**. Choose **Review insertion**.
2. The original call gains `key="save"`. The second call should be
   `quick = hug.form(save, key="quick", button="Quick save")`.
   Check that `identify` supplies the account and that `text` is the
   only public input. Acknowledge the review and choose **Save page change**.
3. For **Table**, choose `recent · tasks.py` as the **Table reader**.
   Select **Use another copy**. Enter `text` for **Public columns** and
   `1` for **Rows per page**. Set **Refresh after** to `quick.success`
   and **Position** to **After quick · 2**. Review and save.

| Placement | Form key | Reader key | Refresh event |
| --- | --- | --- | --- |
| New pair above the row | `quick` | `recent_1` | `quick.success` |
| Original row | `save` | `recent` | `editor.success` |

The lists have distinct pagination and update independently. They
read the same account's notes. A full reload can show a new note in
both lists.

## Rename or preserve a key

Select the upper table and choose **Component key**. Check **Current
key**. Enter `history` for **New key** and choose **Review key**.
Check that only `key="recent_1"` changes. A link containing
`cursor.recent_1` can now fail. After saving, open the page without the
old cursor and use the new pagination links.

Changing a form key separates that placement from pending feedback.
Reload open forms before submitting. Keep the Python binding in the
success event. A form with `key="bottom"` can still have the local
name `quick` and the event `quick.success`. Use **Undo page change**
to inspect and restore the previous identity. To make a default key
explicit without changing it, keep the inferred name in **New key**.

[Moving a group](move.md) within its current key scope preserves its
existing keys. Check both events after a move. [hug's key guide](../../docs/placement-key.md)
covers collisions and keyed groups.

## Check independent behavior

Use the [two test environments](runtime.md) to exercise the saved page.

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_repeat_runtime.py" -v
```

On 25 December 2026 all five cases passed on Linux x86-64 with CPython
3.12.16. They covered the two insertions above and a separate test that
copied a connected row in one proposal, renamed its keys and moved it
below the original. Each submission returned only its own table in
the partial response. A fresh session using the obsolete form key
received HTTP 409. A stale pagination URL returned 400 and an unknown
table returned 404. Unauthenticated, revoked and unauthorized requests
failed. The tests checked exact source, private output, separate
accounts, undo and conflicting edits.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 at `8a729bb7` | `0729b5edc6a47d522826e0997459218c8b49ebd8319e1e3fa065cc7377078d21` |
| hug-studio 0.1.0a1, py3-none | `8bcb00347658db88529308143f3497e9e3dbeff858a50fda7cc542d66ad5bdb0` |
