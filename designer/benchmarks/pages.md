# Editing a mixed board page

[The Linux driver](pages.py) measures an installed editor before and after
saving a page containing rows, columns, headings, text, a form, and a
linked table. It uses the real [board](../../examples/board/board.py)
plus a synthetic community directory with 19 or 99 groups of ten nodes.
This gives 200 or 1,000 addressable page components. Each group has a
heading, description, a row of three details, and three short paragraphs.
The original Python business logic, SQLite collection, validation, focus,
reset, success refresh, and periodic refresh stay in the file. The editor
must handle the application without importing it or loading any live rows.

## Repeat the trial

Use the same Linux [wheel installation](../tools/README.md), headless
[Chromium](browser.md) and local filesystem for both sizes. Use a fresh
private `TMPDIR`, save reports outside the checkout and choose idle CPU
threads. The editor and browser inherit the driver's affinity.

```sh
python -IB designer/benchmarks/pages.py --nodes 20 200 1000 > "$RUN/page-smoke.json"
taskset -c "$CPUS" python -IB designer/benchmarks/pages.py --samples 100 --nodes 200 1000 > "$RUN/pages.json"
```

Each trial starts in a new directory. The first launch uses
`hug design board.py:home --no-open`. The driver explicitly enables
layout editing. It selects a heading and a form near the top, then a
heading and a paragraph in the final group. It changes the property in
each selection. It drags the final paragraph above its previous sibling
in Layers, undoes the move, redoes it, reviews the changes, saves once,
stops the editor and reopens the file in a second editor process.

The driver checks the active property, selected Layers row and selected
visible canvas node after each selection and edit. At launch, after
redo, after saving and after reopening, it checks all layer addresses in
document order and the changed content at both ends of the page. It
rejects active forms, scripts, enabled buttons or links. The review
must show all four changed values while the source still matches the
original bytes. The saved source must match an independently constructed
byte sequence, including the new paragraph order, indentation and unchanged
behavior. A top-level marker, extra project file, script error or nonlocal
request fails the trial.

Each trial must make seven layout previews at edit depths 1, 2, 3, 4, 5,
4 and 5, followed by review and save at depth 5. The two launches each
require one history lookup, one project lookup and one open. Status
polls depend on elapsed time and are excluded from that check.

## What each interval means

- Launch and reopen include the CLI, loopback, assets and first selected
  root with the expected heading in a rendered frame. Enabling layout
  editing separately measures the click through the insertion controls.
- Selection starts before a Layers click. Editing starts before filling a
  property. Both include automation, scrolling, waiting for matching UI
  and browser scheduling. The form change updates its button caption. On
  this build the synthetic preview displays that caption as a heading.
- The drag interval includes Playwright's gesture and the updated
  selection in all three surfaces. Undo and redo measure the keyboard
  shortcuts through the matching old or new position.
- Review starts before Ctrl+S and ends when the dialog includes the
  expected edits. Save starts before clicking Save changes and ends
  after the dialog closes, the editor reports Saved and the frame
  selects its root. Full-tree, byte and memory checks are outside
  those intervals.

The Python monotonic clock measures elapsed time. These intervals do
not identify CPU cost or the instant of display refresh. One headless
browser stays alive for the batch. Each launch uses a new context, page
and editor process. Multi-sample batches exclude one warmup per size and
alternate size order each round. Retain all measured observations.
A batch with fewer than 100 samples per size reports only p50.

Sampling uses the [session method](session.md) at launch, after save and
on reopening. The renderer heap includes uncollected objects. Neither
forced collection nor a peak-memory monitor is used. Browser RSS sums
can count shared mappings more than once. Reopening creates a new
editor, so these three snapshots cannot establish long-term retention.
