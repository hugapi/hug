> Historical Qt procedure at `7d29a570`. For current desktop builds see the [Flutter editor guide](../flutter/README.md).

# Time the native editor offscreen

Use a virtual environment with the [matching installed wheels](../docs/runtime.md)
and [native dependencies](../docs/native.md). From the checkout root with
that environment active, run the driver (`7d29a570:designer/benchmarks/qt_studio.py`).

```sh
python -IB designer/benchmarks/qt_studio.py > qt-smoke.json
```

The driver selects Qt's offscreen platform before starting the application.
One batch uses one Python interpreter and one QApplication. Each trial
opens a fresh copy of the [shipping example](../../examples/shipping/file.py),
changes one label, reviews and saves the change, closes the window and
reopens the same project. Both opens start a new installed Rust editor
over the native pipe and a new 1180 × 760 window.

The default sizes are 2, 200 and 1,000 public fields. The larger forms
insert required text inputs between Weight and International. A marker
would appear if the module were imported. The benchmark never runs the
application. Use `--fields 2 200` to choose particular sizes.

## Measurement boundaries

Each interval uses `perf_counter_ns`. The clock includes Qt input dispatch
and waiting for the required state across two event-processing passes.
A selected field must match in Layers, the editable inspector and the
canvas. The driver checks the canvas caption, checked handle and accessible
name, and verifies that the handle center can receive a click inside the
viewport. It waits for the preview timer and outstanding requests to clear.

| Interval | Start through verified result |
| --- | --- |
| `open` | Start the editor process through an editable Weight field |
| `select_last`, `select_first` | Scroll and click in Layers through selection of International, then Weight |
| `edit_preview` | Focus the label, select all and type `Weight (kg)` with QTest through the changed preview, including the 100 ms debounce |
| `undo`, `redo` | Trigger each editor action through the corresponding original or edited label |
| `review` | Trigger Review through a modal read-only diff with the expected assignment and Save enabled |
| `save` | Click Save through a clean draft with the changed label still selected |
| `reopen` | Same as open, requiring the saved label |

After open, save and reopen, the driver checks all public fields in order
and verifies that the preview inputs and submit button are disabled.
No settings file may exist before Save. After each window closes the
only files allowed are the unchanged Python source and a TOML file
that parses to exactly one label override.

Fixture preparation, protocol lookup, CLI dispatch, Python and Qt startup,
full-form verification and teardown fall outside these intervals. The
checks use the installed editor's widget index and actions. Recheck the
driver when those interfaces change. The measurements do not establish
physical display latency, desktop accessibility or human task time.
The [Chromium benchmark](browser.md) has different launch and input costs.

## Reading a report

Keep the JSON report with the wheel hashes. It records the installed
versions, executable and source hashes, Qt settings, load and CPU affinity
where available, raw nanoseconds and nearest-rank percentiles in milliseconds.
The driver polls for up to 20 seconds per expected state. A blocked event
handler can exceed that time, so set an outer timeout on unattended runs.

A failed check or timeout returns a nonzero exit status. Inspect `errors`
for field count, trial number, exception type and completed intervals.
Failed trials do not enter the timing summaries. Trial zero denotes warm-up.
Treat any errors, missing sizes or incomplete reports as a failed batch.

For a controlled comparison, use `--samples 100` on a reserved runner.
Multiple samples add one unreported warm-up per size and reverse the order
of sizes on alternate rounds. Fewer than 100 successful samples at a size
produce only p50. At 100 or more the report also includes p95 and p99.
Keep the driver, machine, filesystem, Qt settings and CPU allocation fixed.
Alternate baseline and candidate batches. Check repeated baseline variation
before investigating a change in a particular operation or size.

## Smoke check on 25 December 2026

One trial per size passed with zero errors. These are individual
observations in milliseconds, rounded to one decimal place.

| Interval | Shipping | 200 fields | 1,000 fields |
| --- | ---: | ---: | ---: |
| Open | 44.4 | 194.7 | 1,655.0 |
| Select last | 3.2 | 7.5 | 8.5 |
| Select first | 2.3 | 4.6 | 3.4 |
| Edit to preview | 315.8 | 547.8 | 1,082.2 |
| Undo | 197.4 | 474.8 | 1,119.1 |
| Redo | 458.1 | 291.0 | 883.4 |
| Review | 6.1 | 7.9 | 333.0 |
| Save | 266.2 | 584.8 | 893.4 |
| Reopen | 64.2 | 344.1 | 1,044.0 |

This shared Fedora 45 x86-64 host had an AMD Ryzen AI Max+ 395 with
32 logical CPUs. The run used `taskset --cpu-list 2,3,18,19` on two cores
with both threads per core. One-minute load went from 8.64 to 7.93.
CPython 3.15.2 used system Qt and PySide6 6.11.2, Fusion style and pixel
ratio 1. The installed pair used protocol 24.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `2d362d8d7c81ed7e86009d775a7eeb9483d7bb5aa8916ba67196b257ec6762ba` |
| hug-studio 0.1.0a1 | `69d0953303bf5b7dad0ae14b77a18c91fb640fd4edc59d4d3095b7afec1eb8c5` |

The 1,000-field edit and undo each took over a second. Profile canvas
rebuilding and queued work on a reserved host before attributing those
delays or setting a performance budget.

## Replacing changed inputs on 25 December

Studio now replaces up to 16 changed groups when the shape, order, and
surrounding form details stay the same. It reuses the other disabled
widgets and selection buttons. Changing the order still rebuilds the form.
The regression test (`7d29a570:designer/tests/qt_canvas.py`) checks focus and accessible
names across multiple labels, a hint change, reorder and reset.

On the same Linux host and CPU set, five pairs alternated which build
went first. Each command used a fresh process with the three default
sizes in order. Both builds used the same protocol 24 framework.
All 30 trials completed. Numbers below are medians in milliseconds.

| Fields | Update | Open | Edit | Undo | Redo | Review | Save | Reopen |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | Rebuild | 37.9 | 103.2 | 8.2 | 7.9 | 5.7 | 22.3 | 14.7 |
| 2 | Incremental | 36.9 | 100.5 | 5.5 | 5.4 | 5.7 | 17.3 | 13.8 |
| 200 | Rebuild | 119.5 | 198.9 | 104.8 | 103.4 | 7.0 | 118.2 | 109.2 |
| 200 | Incremental | 111.2 | 110.5 | 12.9 | 12.4 | 5.3 | 26.8 | 108.0 |
| 1,000 | Rebuild | 558.0 | 659.0 | 564.7 | 571.9 | 14.8 | 605.6 | 563.7 |
| 1,000 | Incremental | 558.6 | 137.1 | 44.5 | 44.8 | 14.5 | 48.8 | 544.0 |

The 1,000-field edit samples were 641.0, 643.8, 681.1, 659.0 and 661.7 ms
before, then 137.1, 134.0, 139.3, 141.5 and 128.4 ms after. Start loads
ranged from 2.91 to 3.83. Selection stayed near 15 ms at the last field.
The open cost remains substantial. This small shared-host comparison
provides no release percentile or human responsiveness guarantee.

An initial run stopped because International now renders its caption on
the checkbox. The driver checks that caption directly. Five preliminary
pairs then used QTest.qWait between polls and produced highly variable
results, including two-field edits from 147.6 to 1,121.8 ms. The large
edit medians were 854.7 and 220.6 ms. The table uses a separate repeat
with a one-millisecond Python sleep between checks, giving the Python
worker a chance to run. The shared load also changed between runs, so
the wait strategy alone cannot explain the difference.

| Wheel | SHA-256 |
| --- | --- |
| hug | `3607d0b39c26c56136e6ff926de9c9dbd356a0f90e320e99b0d8ede2e04ae6bb` |
| Rebuild | `7178a1ff307d004baa3b4d86c5e26ad9fd33865cf146ba3b77c066299187a882` |
| Incremental | `fb39a49dedbb9ed1b3a1d26557f1e91635b7ccd030697943e5244075b04ba090` |
