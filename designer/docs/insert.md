# Add a form and a reader to a saved page

Use **Manage page** → **Insert component** to add one control to an
existing literal row or column. Review each insertion separately. A
protected page can have a read-only layout while allowing this operation
when hug can resolve the provider and the proposed target.

## Prepare a local exercise

This [test fixture](../tests/test_insert_runtime.py) includes a guarded
`home` page at `/` and a public `quotes` page at `/shipping`. The
[fictional identity provider and task functions](../tests/test_actor_runtime.py)
use test headers, marker files and local data. Keep them out of deployed
applications.

With the [paired installation](../tools/README.md) active, run the
following from the checkout root in a POSIX shell. The setup copies the
fixture bytes into a new directory without importing the application.

```sh
DEMO=$(mktemp -d)
python -IB - "$DEMO" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, str(Path("designer/tests").resolve()))
from test_insert_runtime import APP, AUTH, SHIPPING, TASKS

files = {"app.py": APP, "auth.py": AUTH, "tasks.py": TASKS, "shipping.py": SHIPPING}
for name, source in files.items():
    (Path(sys.argv[1]) / name).write_bytes(source)
PY
cd "$DEMO"
hug design --web .
```

## Add the writer

1. Choose `home`. Check that the [identity provider](creation.md#protect-a-different-page)
   is `identify` in `auth.py`. The heading reads **My tasks**.
2. Choose **Manage page**, then **Insert component**. Set **Component**
   to **Form**. Choose `save · tasks.py` under **Form action**. Enter
   `editor` for **Local binding**. Leave the caption empty.
3. Under **Parent**, keep the outer column. Set **Position** to
   **After My tasks · 1**. Use **Review insertion**.
4. Check the proposed import, `editor = hug.form(save)` and the placement
   above the note. The public input should be `text`. hug supplies
   `_actor` from the request provider. Check how `save` restricts writing
   before acknowledging the review and choosing **Save page change**.

## Connect the reader

Reopen the saved `home` page and insert another component. For **Table**,
choose `mine · tasks.py`. Use `text` for **Public columns**, `10` for
**Rows per page**, `editor.success` for **Refresh after** and **After
editor · 2** for **Position**. Check the diff and save. The updated
declaration should look like this.

```python
@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    editor = hug.form(save)
    return hug.column(
        hug.heading("My tasks"),
        editor,
        hug.table(
            mine,
            columns=["text"],
            page_size=10,
            refresh_on=editor.success,
        ),
        hug.text("Only your own tasks appear here"),
    )
```

Review the imports of `save` and `mine` above the pages. The shipping
page should be unchanged. Select each new control and check **Account**.
Both should say **Passed as _actor**. Read `mine` in Python to verify it
[filters rows by account](../../docs/scoped-readers.md). A regular
browser without the fixture's test identity should receive HTTP 403 at
`/`. Use the automated exercise below for authenticated requests.

Try **Undo page change** and review the removal of the table and its
import. The form stays in place. **Redo page change** restores the table.
Keep the current files if either operation detects an outside edit.

## If the proposal stops

- A success link needs an existing named form. Insert and save the form
  first. Inserting another instance of an unkeyed action can require
  explicit [component keys](../../docs/repeated-forms.md) in Python.
- Select a gap in a row or column. For the public shipping exercise,
  use the row containing **Rates per kilogram** and place a form for
  `calculate_shipping` first. The page at `/` must retain its provider.
- Reopen after a source edit. A provider-only change can invalidate a
  review even when the upcoming Python diff is identical. Inspect the
  current provider before making a new decision.

## Check the result

With the [two installed environments](runtime.md), run the following.

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_insert_runtime.py" -v
```

On 25 December 2026 all four tests passed on Linux x86-64 with CPython
3.12.16. They checked exact source across two saves and a reopen,
isolation between two accounts, refusal after a provider-only edit,
and a public international quote of 45.0. The nested shipping edit
preserved a comment and Windows line endings. A separate keyboard
rehearsal in Chromium saved both protected insertions, undid the second
and restored it. No import, read or write markers appeared during editing.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 at `957a232e` | `7a4e32822d20081fec2ecdd7645c5cab2ad9f7bfc5a3104d1f06b94cc6d5ec02` |
| hug-studio 0.1.0a1 | `da189d615682353fb0c5d9e1338b7d189485a8e66991b57355278ce6c68546b6` |
