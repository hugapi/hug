# Choosing a related record while editing

In the [team workshop](../docs/workshop-team.md), pick a task and write a
note before choosing a project. Open **Choose Project**. If you need a
new project, keep the picker open and use **Create Project** in the other
form. Choose **Refresh choices** with a blank search. For a narrower list,
type part of the title and choose **Search**. Both start at the newest
matches. Every choice shows a stable ID to distinguish duplicate names.

Only a deliberate selection changes the draft. Cancel or Escape keeps
the previous selection. **Previous page** and **Next page** read the
collection again with the current member's access. The picker keeps at
most 32 earlier page cursors. Changes to the collection can move the
boundaries. If a cursor is no longer valid, search again.

If another member deletes a project before you save, the rejected draft
retains its task and note. Use **Change Project** and select an available
record before submitting again. The same rule applies to a project
retired using the optional archive field. Access ending closes the
protected view, including its draft.

## Repeat the checks

Use the two installed development wheels in a private environment.
For browser tests use a Python with Playwright and a local Chromium.

```sh
python flutter/test_relationships_live.py --venv "$VENV" --chromium "$CHROMIUM"
python flutter/test_reference_live.py --venv "$VENV" --chromium "$CHROMIUM"
python3 flutter/test_reference_live.py --venv "$VENV" --native
```

The signed-in check runs at 360 and 1280 logical pixels in Chromium. The
disposable copy adds an archive field and records calls to its reader
and writer. After three project creations, one deletion, one archival
and two rejected submissions, the call log must still contain only
the initial read. Correcting the choice adds one write and one refresh.
Revoking membership prevents another lookup. All browser requests stay
on loopback.

The separate reference check exercises duplicate labels, stale selection,
creation, search and one successful save. Native mode uses a private Linux
KWin compositor and AT-SPI. Neither check establishes physical phone support.
