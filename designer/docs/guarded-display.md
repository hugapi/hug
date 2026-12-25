# Edit the wording of a protected page

Consider a page with two **Save** buttons and a table of the current
user's notes. Both buttons call the same Python function. Only the
first form triggers a table refresh. Make the page heading easier to
find and change the second caption without changing what either form
does.

## Start with the local fixture

Use the [paired installation](../tools/README.md). From the checkout
root in a POSIX shell, copy this [test page](../tests/test_guarded_display_runtime.py)
and its [provider and functions](../tests/test_actor_runtime.py) to a new
directory. The fixture accepts **test identities** from request headers.
Keep it local. It cannot authenticate real users.

```sh
DEMO=$(mktemp -d)
python -IB - "$DEMO" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, str(Path("designer/tests").resolve()))
from test_guarded_display_runtime import APP, AUTH, SCOPED

for name, data in {"app.py": APP, "auth.py": AUTH, "tasks.py": SCOPED}.items():
    (Path(sys.argv[1]) / name).write_bytes(data)
PY
cd "$DEMO"
hug design --web .
```

Open `home`. The identity provider is `identify` in `auth.py`. In
`tasks.py`, read how `save` limits the action and how `summary` filters
rows by `_actor`. Check both forms and the table in the inspector. All
three should say **Passed as _actor** under **Account**. Passing an
account to Python still leaves those decisions to each function.

## Change three pieces of copy

1. Select **Tasks** and choose **Edit display text**. Change **Heading**
   to `My tasks` and **Level** to **Heading 1**. This is the main heading.
2. Select **Notes** in the row. Set **Text** to
   `Only your notes appear here.`
3. Select **Save below**. Set **Button caption** to `Save another`.
   The other form should still read **Save above**.

Use Tab to reach a layer and the arrow keys to select adjacent layers.
Enter moves focus to the inspector. Press **Ctrl+S** to review the
Python changes. Check the added lines against these three.

```diff
-    last = hug.form(save, key="last", button="Save below")
+    last = hug.form(save, key="last", button="Save another")
-        hug.heading("Tasks", level=2),  # Page title
-        hug.row(hug.text("Notes"), first),
+        hug.heading("My tasks", level=1),  # Page title
+        hug.row(hug.text("Only your notes appear here."), first),
```

The page decorator, `key="first"`, `key="last"`, `columns=["text"]` and
`refresh_on=first.success` should all survive unchanged. Choose **Save
changes** and reopen `home`. Check the provider source and the three
controls again.

## When editing stops

- A guarded page can offer display edits while still warning that its
  layout is restricted. Use the separate reviews for
  [inserting](insert.md) or [removing](remove.md) a control and
  [changing a connection](manage.md#change-a-protected-page).
- If the editor cannot verify the page body, provider or control
  signatures, inspect the Python definitions. Keep the guard in place
  when repairing them. Avoid replacing the page with an unguarded copy.
- A provider or action can change during the edit even if the three
  lines above stay identical. Reopen and check the new definitions
  before reviewing the change again.

## Check access after the edit

The editor can show the captions without running the page. Use the
[paired test environments](runtime.md) to check the saved behavior on
hug alone.

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_guarded_display_runtime.py" -v
```

On 25 December 2026 all five tests passed on Linux x86-64 with CPython
3.12.16. The saved page kept its provider, event, comment and Windows
line endings. The worker denied anonymous access, an unauthorized write
and a revoked account. A second account could not see the first
account's note. A separate test changed the reader to a shared function.
The preview looked identical, yet the editor rejected the earlier save
and showed the new account setting. An automated keyboard rehearsal in
Chromium saved these edits and reopened the page without creating import,
read or write markers.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 at `3c538cea` | `7b59cc850657c18ecd0135413102ae9b9b1edf4e27d797143741ab39929ae13b` |
| hug-studio 0.1.0a1 | `f3bd47487d02b1fad7e4fbb0fc04e930a247ae0826662ff8d4f000e7cc740e9c` |
