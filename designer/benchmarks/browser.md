# Time editing in Chromium

Run the [driver](browser.py) from the repository root in the environment
with [both installed wheels](../docs/runtime.md), Python 3.11 or newer,
Playwright and its matching Chromium headless shell. Install those before
disconnecting from the network. The workload uses only loopback.

```sh
python -m pip install playwright==1.66.1
python -m playwright install chromium --only-shell
python -IB designer/benchmarks/browser.py > browser-smoke.json
```

The default smoke check runs one trial each for 2, 100 and 1,000 fields.
Use `--fields 2 100` to select sizes. On a reserved runner, collect a full
batch with the following command.

```sh
python -IB designer/benchmarks/browser.py --samples 100 > browser.json
```

The driver starts one headless Chromium process per batch. Every trial
creates a fresh project, starts `hug design calculate_shipping --no-open`,
edits the form and saves once. It then stops the editor and reopens the
same files in another fresh process. Both launches use new browser contexts
and empty tabs at 1440 × 940. Multi-sample batches run one unreported
warm-up per size and reverse the order of sizes each round.

The [shipping fixture](../tests/test_runtime.py) has a number, a checkbox,
a private input and markers for accidental import and invocation. The
larger cases insert public text inputs between the first and last fields
in the same signature. This stresses a wide form. See the [startup
benchmark](startup.md) for many source files.

## What the clock includes

Each interval uses Python's external monotonic clock. Browser startup,
context creation, fixture creation and shutdown are outside the intervals.
Launch includes command dispatch, loopback navigation, asset loading,
JavaScript execution and layout. Every action includes Playwright
dispatch and waiting for observable state, including scroll and click
readiness. The driver checks the DOM on animation frames. These numbers
cannot isolate application CPU time or establish when pixels reached a
display.

| Key | Start to verified result |
| --- | --- |
| `launch` | Before spawning the command through an editable Weight property, matching selection in Layers and matching label visible inside the preview frame |
| `first_tab` | Press Tab through focus landing on the skip link |
| `select_last`, `select_first` | Click the endpoint in Layers through matching inspector, selection and visible preview label |
| `drag`, `undo_drag` | Drag Weight below the next field, then undo with Ctrl+Z, each through the expected order in the preview |
| `edit_preview` | Fill the label with `Weight (kg)` through the changed preview, including the editor's debounce |
| `undo`, `redo` | Press Ctrl+Z or Ctrl+Shift+Z through the expected inspector and preview label |
| `review` | Press Ctrl+S through a visible review dialog containing the exact label assignment |
| `save` | Click Save changes through a closed dialog and Saved status |
| `reopen` | Same boundaries as launch, requiring the persisted label |

After launch, drag, save and reopen, the driver checks every public input
in order and rejects a form or enabled submit button in the preview. The
review must leave disk untouched. After each process exits, the Python
file must match byte for byte and the only new file must parse as exactly
one label override. An unexpected request outside the local editor,
uncaught browser error or incorrect state fails the batch.

## Regression checks

Run the single-sample command on each wheel pair. Besides the behavior
checks, a complete trial must make two history lookups (one per launch),
two project requests, two opens, five
draft previews, one review and one save. This catches extra round trips,
even on a noisy machine. Periodic disk status checks depend on elapsed
time and are excluded. If an optimization changes expected work, verify
the changed request sequence before revising these counts.

Use [HOPE 315](https://github.com/hugapi/HOPE/blob/c4e2656c4eead57498eeb45c6279a0d5a858b627/all/HOPE-315--Performance.md)
for controlled comparisons. Keep identical harness, browser, viewport,
machine, CPU allocation and filesystem. Alternate baseline and candidate
for at least five batches each. Record build revisions, release wheel
hashes, compiler, hardware, quotas and every raw report. Compare each
size and operation separately. Estimate noise by repeating the baseline
under the same conditions. Investigate repeatable increases over 5%
that exceed this variation. Profile the affected operation before
changing the implementation.

Reports include installed executable and driver hashes, versions, load
and affinity where available, raw nanoseconds and nearest-rank
percentiles in milliseconds. Fewer than 100 samples per size marks the
run as a smoke check and reports only p50. A single smoke run establishes
neither a latency budget nor a relative performance claim.

## Smoke verification on 25 December 2026

One run on shared Fedora x86-64 with Python 3.12.16, Playwright 1.66.1
and Chromium 161.0.8219.4 passed all three sizes and all twelve intervals.
hug 3.0.0a2 and hug-designer 0.1.0a1 were installed. Their executable
SHA-256 digests were `09d7557870e39649d40104c604fb39b36d712d0a909a2f4715669c4997091dcf`
and `9aaa5ce092df42669ab183434752ea165f84f6f37d4005a6972db5a8cb07b1ab`.

## 300-trial installed batch on 25 December 2026

All 100 trials at each size completed, including a second launch to
reopen each saved form. One warmup per size and an earlier three-size
smoke check were excluded. The timed batch ran from 17:23:00 to
17:29:46 UTC on the same shared machine and optimized installation as
the [Layers comparison](scale.md#reusing-layers-buttons). This run
restricted the browser and editor to logical CPUs 2 and 18, two threads
of one physical core. The one-minute load average started at 10.00 and
ended at 7.48. Another compiler used CPU 2 until about 17:23:03 during
startup and warmup. Other work continued on separate CPUs.

```sh
taskset -c 2,18 python -IB designer/benchmarks/browser.py --samples 100 --fields 2 200 1000 > browser.json
```

The driver came from `407e6044` with SHA-256
`6963219ee7242871936e8c2c7b47fd6ab663f3fb28d735a63b3e303de277cadc`.
hug `8fea26e4` and editor `f5d80027` had executable SHA-256 values
`e6d73eb365892c5b627c8de55198dc8fcf05c6efc8dbb86eb35408aab3789702` and
`e1edc78d4ba52dd9860def3c286d85c204cbd66c34ce2e13da1ccd7451be2643`.
Values below are nearest-rank p50 / p95 / p99 in milliseconds.

| Measured action | 2 fields | 200 fields | 1,000 fields |
| --- | ---: | ---: | ---: |
| `launch` | 144.1 / 167.2 / 177.8 | 167.2 / 200.8 / 208.2 | 252.2 / 301.2 / 448.9 |
| `first_tab` | 6.0 / 11.1 / 12.3 | 13.0 / 19.8 / 20.9 | 38.5 / 44.9 / 56.2 |
| `select_last` | 49.9 / 59.4 / 62.3 | 49.1 / 64.6 / 83.8 | 56.8 / 84.4 / 112.4 |
| `select_first` | 31.1 / 32.3 / 33.2 | 36.1 / 47.4 / 50.9 | 56.7 / 84.2 / 120.8 |
| `drag` | 111.7 / 128.5 / 145.5 | 148.4 / 173.0 / 203.7 | 269.5 / 337.2 / 478.8 |
| `undo_drag` | 32.0 / 47.3 / 48.7 | 52.9 / 63.7 / 65.2 | 156.7 / 196.6 / 281.6 |
| `edit_preview` | 116.8 / 118.9 / 120.2 | 119.4 / 132.2 / 146.1 | 179.3 / 201.1 / 272.9 |
| `undo` | 33.8 / 50.1 / 63.9 | 48.3 / 54.7 / 76.0 | 108.0 / 145.0 / 150.2 |
| `redo` | 34.2 / 49.5 / 64.4 | 45.9 / 58.7 / 71.0 | 102.8 / 134.3 / 175.6 |
| `review` | 33.1 / 36.2 / 37.0 | 28.3 / 35.7 / 39.1 | 57.5 / 74.9 / 98.9 |
| `save` | 66.2 / 69.6 / 77.7 | 84.2 / 103.1 / 109.1 | 255.6 / 286.3 / 419.2 |
| `reopen` | 140.4 / 169.4 / 190.1 | 167.6 / 198.0 / 210.1 | 252.2 / 300.7 / 425.4 |

Drag and its undo change field order and still rebuild Layers. At 1,000
fields the slowest measured phases by p95 were drag, launch, reopen and
save. Investigate those paths separately from typing. With 100 samples,
only two observations determine the upper end from p99 to maximum. Use
this single batch to identify follow-up work. CPU allocation and editor
version differ from the ten-sample smoke check in the overview.

## Choose the drag surface

By default the driver moves the first field onto its neighbor in Layers.
Add `--drag-from canvas` to drag between the same fields in the preview
frame. The report records `environment.drag_from`. Both variants check
the selected field, every visible field in order, undo, the number of
preview calls and the saved TOML after a separate label change. Each
timing covers Playwright interaction and visible completion. These
measurements cannot isolate the event handler or predict touch latency.

## Paired drag trials on 25 December 2026

For a small form, dragging a field in the preview took about two more
60 Hz frames than moving it in Layers. At 1,000 fields the difference
varied in direction. Both surfaces took roughly 295 ms at p95.

| Fields | Layers p50 / p95 / maximum (ms) | Canvas p50 / p95 / maximum (ms) | Range of paired p50 differences, canvas minus Layers (ms) |
| --- | --- | --- | --- |
| 2 | 111.3 / 112.3 / 128.1 | 144.6 / 145.5 / 161.9 | +18.7 to +33.7 |
| 200 | 141.1 / 143.7 / 146.1 | 159.4 / 161.0 / 177.5 | +17.1 to +29.1 |
| 1,000 | 248.4 / 294.5 / 323.3 | 267.5 / 294.9 / 340.2 | −2.0 to +21.0 |

Run `benchmarks/browser.py --fields 2 200 1000 --samples 20 --drag-from layers`
and repeat with `canvas`. Run five pairs, reversing the starting surface
each pair. Each invocation excludes one warmup per size. Pool the raw
`samples_ns` by size and surface and take nearest ranks 50 and 95 of
100. The final column uses rank 10 within each 20-sample batch. All
600 measured trials passed. Five pairs give a descriptive range only.
The browser driver, frame boundaries and display checks are in the timing.
The next optimization target at scale is rebuilding the ordered list.

Linux x86-64, CPython 3.12.16, Playwright 1.66.1, Chromium 161.0.8219.4,
1440 × 940, CPUs 4, 5, 20, 21 on a shared 32-logical-CPU host. Other
builds and measurements continued on separate CPUs. Driver revision
`24fdd454`, editor revision `6121c27b`, protocol 16. The installed
executable digests were identical across all ten reports.

- hug `e588ce5b515947a149b6a7c0a52b8a156ed81b57a39fb84b637da22e20725dcb`
- hug designer `586c2e54e3db6b0718851b1fa62a9b212cac07938195c1d4857d546f6236d836`
