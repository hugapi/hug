> Historical Qt procedure at `7d29a570`. For current desktop builds see the [Flutter editor guide](../flutter/README.md).

# Review reading order and behavior on the desktop

Open **Edit → Accessibility and behavior** in the
[native editor](native.md). On Linux the shortcut is **Ctrl+Shift+A**.
The report includes unsaved changes once the preview has accepted them.
If a preview fails, fix or undo that change first. Resolve source conflicts
and any required settings repair before reviewing.

The list opens on **Items to review** when there are findings. On a
page with actions and no findings, it starts on **Actions and updates**.
Use Up and Down to inspect entries. Shift+Tab moves to **Review group**.
Choose a group with the arrow keys and Tab back to the list. Tab again
for the full, read-only explanation.

Press **Enter** on an entry or choose **Select layer**. The editor clears
the layer search, expands parent groups and focuses the relevant layer,
even when Layers was hidden in a narrow window. Escape closes the report
without changing selection. Opening a report and following links leaves
the draft and files unchanged.

## Try the board

Copy [board.py](../../examples/board/board.py) to a private folder.
From that folder run `hug design board.py:home`. In the
report, choose **Read · recent_posts**. The reader refreshes after
`composer.success` and polls every 30 seconds. Inspect **Submit · composer**
to see which inputs clear and where focus moves on success. The report
distinguishes a refresh from a signal that only marks a table stale.

1. In the copy, add `hug.heading("Contribute", level=3),` below
   `hug.heading("Post board"),`. Wait for the clean page to reload.
2. In the report, select **Check heading level · Contribute** and press
   Enter. Check that the Contribute layer is selected.
3. Change **Heading level** to 2 in Properties. Reopen the report and
   check **Heading order**. The jump from H1 to H3 should be gone.
4. Check **Forms and tables in reading order**. Review the public fields
   and columns. Check access rules in the Python application before
   deciding whether to save the draft.

## What the report can tell you

- On a standalone function, **Form order** follows the preview's input
  order and submit button. Repeated labels ignore case and extra spaces.
  For [shipping](../../examples/shipping/file.py), try changing Weight
  to `International`. The duplicate entry points to the second field.
  The report reads labels without inspecting sample input or output values.
- A page report follows authored headings, groups, forms and tables.
  It flags skipped heading levels, additional H1s and the absence of
  a visible H1. A running application can supply a generated title.
- A verified shared section contributes its headings and supported
  controls at the call site. Following a finding selects that call.
  A restricted selection may lack enough information about the helper.
  Open the full module to check it. Inspect computed layers in Python.
- A form or table entry identifies public fields and explicit placement
  keys. The **Actions and updates** group describes submission, reset,
  focus, filters, refresh, invalidation and polling where applicable.
  It reports account passing when the source projection verifies it.
  Check authorization and effects in the writer and reader themselves.

These checks use static preview metadata. They cannot verify keyboard
order in a running app, announcements, actual row access or contrast.
The [web review](checks.md) separately checks browser overflow. Try the
running app in a trusted copy with narrow windows, enlarged text, a
keyboard and a screen reader. Include failures and access denial.

## Automated checks

From the checkout root with a matching installed native pair, run

```sh
QT_QPA_PLATFORM=offscreen python -IB designer/tests/qt_native_checks.py -v
```

The offscreen tests (`7d29a570:designer/tests/qt_native_checks.py`) use disposable files
and the installed Rust editor. They exercise navigation from filtered
and collapsed trees, accessibility names and selection, stale and failed
preview handling, account-scoped shared controls, privacy of sample text
and the absence of application effects. Human interaction and desktop
assistive technology require separate verification.
