> Historical Qt procedure at `7d29a570`. For current desktop builds see the [Flutter editor guide](../flutter/README.md).

# Compare a desktop draft with disk

Choose **File → Compare with disk** (Ctrl+Shift+R) when a file changes while
you have unsaved edits. **Keep draft** is the default. Press Escape to
return without changing your work. **Reload** discards the draft after
confirmation.

## Resolve a form conflict

Suppose you changed the caption for `weight` to “Box mass” while another
editor changed the caption to “Parcel weight” and added a hint.
**Conflicts** compares the competing setting side by side.

| Property | On disk | Your draft |
| --- | --- | --- |
| `fields.weight.label` | `"Parcel weight"` | `"Box mass"` |

**Reapply and review** proposes “Box mass” and keeps the new hint.
It uses your draft for every listed conflict. There is no per-row choice.
The order of inputs counts as one setting. **Removed** means a setting
was deleted. A literal caption with that spelling appears as `"Removed"`.

Use the arrow keys to inspect rows. Press Ctrl+Tab in the table to reach
**All settings**. The three read-only views show the original settings,
the disk version and your draft, including long values that may be clipped
in the table.

Check the proposed diff before choosing **Save changes**. To adjust the
proposal, choose **Back to design**. Undo then restores the settings from
disk. If the disk version already includes your changes, **Use saved
settings** checks that version again and refreshes the editor without
writing a file or opening another review.

## When reapply is unavailable

A changed function input calls for a fresh look at the Python signature.
For a page, the editor checks the route, site settings, visible layers,
controls and connections. A notice can point to a changed site accent,
a table filter or an input on a particular layer. Layer `0` is the root.
Layer `0.1` is its second child. The notice identifies the first difference
it can explain. Check the source for other changes.

Only wording, button captions and heading levels on matching public pages
can be reapplied. Guarded pages, shared sections and unresolved settings
require reopening. Copy any wording you need from **Your draft** before
discarding it. A matching display says nothing about changes to Python
behavior. Read the code before running it.

Another write during comparison or review blocks the stale operation.
Compare again to see the latest files. Neither comparison nor preview
runs the application.

## Verification

The offscreen tests (`7d29a570:designer/tests/qt_compare.py`) use disposable Python and TOML
files with the installed editor. They cover independent changes, conflicting
deletions and ordering, changed controls and site settings, guarded and shared
pages, keyboard access to long values, undo, and repeated external writes.
Run them from the repository root in an environment with matching hug and
hug studio wheels and the native dependencies.

```sh
QT_QPA_PLATFORM=offscreen python -IB designer/tests/qt_compare.py -v
```

These are automated widget and file checks. They do not establish screen
reader behavior or human usability.
