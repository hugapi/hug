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
  and browser scheduling. The form change updates its button caption.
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

## Installed board trial on 25 December 2026

The 18:07:00–18:13:22 UTC batch completed 100 measured trials per size.
All 400 measured editor processes passed their checks. A warmup at each
size and separate harness checks were excluded. During development the
first 20-node smoke attempt waited for the wrong inspector section on
the root column. After checking the actual insertion controls instead,
20, 200 and 1,000 nodes passed. No trial in the full batch timed out.

The driver came from `32463f28` with helpers and board source staged at
`e0dcdaff`. The editor used the protocol 16 build on hug `659740ae`
immediately before `4702b7a2` changed file handling. On this build the
form caption appeared in an `h2`. Use the archived driver for that
rendering. The current driver follows the separate submit caption.
The trial used private Linux wheels and local projects on Btrfs.
The shared Fedora 45 x86-64 host had a Ryzen AI Max+ 395 with 32 logical
CPUs, the powersave governor and no local cgroup CPU quota. The driver,
editor and browser ran on threads 4, 5, 20 and 21 of two physical cores.
It used CPython 3.12.16, Playwright 1.66.1 and headless Chromium
161.0.8219.4 at 1440 × 940. Timings use `time.perf_counter_ns()`.

| Artifact | SHA-256 |
| --- | --- |
| hug | `5c491f3af57414ffbc924875eccab70a636b12f6b2869b4672b4e0fcf07979c5` |
| hug designer | `4dc0154264b0838847e75b99a123134b7a5e4a9f5262b9bb4bb0fe4edd5cf67b` |
| pages.py | `5b66d98821fd13dbaced620b3b9d190b836731a0bce38e8b617f95c4ad7039d4` |
| Private JSON report | `8b31798d847c3633e468984ae00794c3fcc1292d8eb170c659926fd4568797a8` |

The table gives nearest-rank p50 / p95 / p99 milliseconds. All sixteen
intervals retained all observed samples.

| Operation | 200 components | 1,000 components |
| --- | ---: | ---: |
| `launch` | 125.4 / 148.1 / 163.4 | 187.0 / 231.8 / 246.1 |
| `enable` | 70.5 / 81.2 / 84.0 | 133.8 / 153.1 / 193.8 |
| `select_title` | 37.4 / 43.9 / 44.6 | 54.4 / 74.8 / 88.5 |
| `edit_title` | 125.1 / 139.8 / 142.0 | 210.5 / 240.8 / 246.4 |
| `select_button` | 41.1 / 42.8 / 44.0 | 67.2 / 79.1 / 85.4 |
| `edit_button` | 125.0 / 127.4 / 142.2 | 196.8 / 218.8 / 224.5 |
| `select_group` | 40.7 / 42.8 / 44.0 | 60.5 / 74.7 / 82.8 |
| `edit_group` | 125.9 / 129.7 / 141.0 | 192.3 / 211.9 / 218.6 |
| `select_last` | 40.4 / 42.6 / 43.0 | 61.0 / 74.0 / 81.0 |
| `edit_last` | 126.4 / 130.2 / 139.8 | 192.3 / 214.6 / 229.2 |
| `drag` | 133.3 / 148.4 / 150.5 | 213.2 / 259.8 / 267.7 |
| `undo` | 50.0 / 60.4 / 66.4 | 126.9 / 146.0 / 155.3 |
| `redo` | 50.5 / 55.9 / 64.1 | 122.8 / 145.7 / 151.0 |
| `review` | 28.4 / 31.3 / 31.7 | 51.0 / 62.5 / 67.3 |
| `save` | 80.7 / 97.7 / 116.2 | 168.5 / 197.4 / 208.3 |
| `reopen` | 129.5 / 148.9 / 169.8 | 189.2 / 230.7 / 245.0 |

The one-minute load average rose from 4.37 to 10.12. Other development
and browser work continued on separate CPUs. An independent proportional
memory sampler used the trial's CPU affinity briefly once per minute.
At 1,000 nodes, the first and second halves had drag medians of 205.3
and 218.1 ms and save medians of 162.6 and 176.7 ms. The shared host
and single batch limit conclusions about changes at this scale. Repeat
on a dedicated runner before setting budgets.

The following values are the median and highest observed sample in MiB.

| Components | Observation | Editor RSS | Chromium RSS | Renderer heap |
| ---: | --- | ---: | ---: | ---: |
| 200 | launch | 11.4 / 12.0 | 534.3 / 553.9 | 2.7 / 2.7 |
| 200 | saved | 12.0 / 13.3 | 636.0 / 641.6 | 9.6 / 10.1 |
| 200 | reopen | 11.5 / 11.9 | 534.6 / 543.2 | 2.7 / 2.7 |
| 1,000 | launch | 16.8 / 17.3 | 555.7 / 569.3 | 3.6 / 3.7 |
| 1,000 | saved | 18.8 / 25.2 | 708.6 / 738.9 | 13.1 / 14.9 |
| 1,000 | reopen | 16.8 / 17.4 | 556.1 / 569.1 | 3.6 / 3.6 |

The 1,000-node launch and reopen snapshots each had 8,196 connected
editor elements and 1,024 in the frame. After saving there were 8,213
and 1,024. These samples show a larger memory footprint after editing.
The [retention exercise](retention.md) follows a single editor process
for longer on a different workload.
