# Change one reminder while a tool is on loan

The [Maple Street tool library](README.md#maple-street-tool-library)
has separate checkout and return desks. A volunteer wants different
advice when the borrower has lost a slip. The reminder is currently
shared. Can a single notice change without touching the loan, either
of the other notices or the permission to record a return?

This is a local exercise for trusted volunteers with fictional slips.
Anyone who reaches this demo can try either action. A slip number is
a record identifier. The demo supplies no personal accounts.

## Prepare the first loan

Use the [installed environments](../../docs/runtime.md) and a fresh
directory. From the checkout root in a POSIX shell run the following.

```sh
DEMO=$(mktemp -d)
cp designer/research/acceptance/library.py "$DEMO/"
cd "$DEMO"
hug dev library.py
```

Open the loopback address. Lend the **Fruit picker** on slip `72418`.
Check that the updated shelf says **On loan**. Stop the worker before
changing Python. Leave `loans.sqlite3` in the directory.

## Make the existing component editable

The original `_desk_note` is private and takes two unannotated positional arguments.
The [original checks](test_library.py) verify that the editor leaves
it read-only. Make one manual change to the Python in your copy.
Replace that helper with the following public section.

```python
def desk_note(*, title: str, instructions: str):
    """Public guidance for volunteers.

    Designer: Tell volunteers how to handle paper slips.
    Designer.instructions: Describe the next step without naming a borrower.
    """
    return hug.column(
        hug.heading(title, level=2),
        hug.text(instructions),
        hug.text("Ask the desk lead for help."),
    )
```

Change both calls in `returns` to use `desk_note` and pass their existing
strings as `title=` and `instructions=`. Preserve their text. The two
required keyword-only inputs let hug associate each value with its
heading or paragraph. The last paragraph belongs to the definition.
Read [the section guide](../../docs/components.md) before making a
similar change to a helper with other callers.

## Reuse and revise

1. Run `hug design --web library.py`. Open **checkout** and search **Reusable
   sections** for `borrower`. This word appears in the instructions hint.
   Choose **Add section · desk_note** and place it last in the outer
   column. Enter **New loan** for the title and **Use a fresh paper slip.**
   for the instructions. Check the hint. Review the insertion and save.
2. Browse to **returns**. Select **Missing slip** in the preview. Choose
   **Edit shared text** and check **Give each use its own text**. Enter
   `reminder` as the new parameter. Choose **Review shared change**.
   Review both pages using **Preview affected page**. There should be
   one reminder on checkout and two on returns. Check the new required
   parameter and the three explicit arguments before saving.
3. Select **Missing slip** again. Choose **Edit this use**, select
   `reminder` and enter **Attach a note and tell the desk lead.**
   Review the single-call diff and save. The **Slip in hand** and
   **New loan** notices should keep the old reminder. Review and save
   an undo, then a redo. Stop the editor.

The [automated rehearsal](test_lending.py) also checks every displayed
diff against independently expected Python bytes, including undo and
redo. It checks that the import marker remains absent and the SQLite
file stays byte-for-byte unchanged before and after every save. It
removes the test-only marker code before a separate Hug-only worker
runs the saved app.

## Test a stale return

1. Start `hug dev library.py` again. Check the new notice on `/` and
   open `/returns` in two separate browser profiles. Both should show
   the fruit picker on loan. Fill in the old slip in both forms.
2. Return the tool in one profile. Refresh checkout and lend the tool
   again on slip `72419`. Submit the pending return on `72418` in the
   other profile. Expect HTTP 403, a focused warning and no stale table.
3. Restart the worker. The tool should still be on loan. Return it on
   `72419`. Both ledger entries should now show a completed return.

The later loan survives because the Python update checks the tool,
the slip and whether that exact loan is still open. Editing notices
cannot change the SQL. The visible shelf never includes a slip number.

## Reproduce the checks

Use [Playwright and the named browsers](../../benchmarks/browser.md).
Run from the checkout root with matching installations.

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
for browser in chromium firefox webkit; do
    GUIBUILDER_BROWSER=$browser "$CHECK/both/bin/python" -IB \
        designer/research/acceptance/test_lending.py -v || break
done
```

The exercise passed on 25 December 2026 on Linux x86-64, CPython
3.12.16, Playwright 1.66.1, Chromium 161.0.8219.4, Firefox 162.0.1
and WebKit 27.2, including a 320-pixel return desk. The four original
library checks and the [earlier Chromium walk](browser_walk.py) also
passed on this pair. These are local scripted checks. They leave
volunteer comprehension and multi-host ledger behavior unmeasured.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `659740ae` | `5c491f3af57414ffbc924875eccab70a636b12f6b2869b4672b4e0fcf07979c5` |
| hug-studio 0.1.0a1 | `23965602b164d135652f94ad0202838aa800cabaa96bf9e40f952889950eceaf` |
