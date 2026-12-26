# Measuring the editing loop

Use the [installed pair checks](tools/README.md) first. Capture both
revision and artifact identities. Run one timed workload at a time on
an otherwise idle host. Keep build, install and browser setup times
separate. A local warm result cannot establish a cross-platform budget.

| Question | Driver and method | Current evidence |
| --- | --- | --- |
| How fast are native label edits? | [Qt Widgets](benchmarks/qt_studio.md) uses fresh windows and verified disabled previews. | Five alternating smoke pairs on 1,000 fields reduced median edit time from 659.0 to 137.1 ms with incremental updates. The initial open still took 558.6 ms. |
| How long does a first local install take? | [Installation](benchmarks/install.md) measures empty environments, each offline pip step, first protocol open and a repeat. | In the revised 100 samples per path, installing both wheels together took 433.95 ms at p50 and 498.97 ms at p95. The first editable response took another 31.05 ms at p50. Host caches stayed warm. |
| How fast can a large Python library be browsed? | [Library service](benchmarks/library.md) with 1,000 modules and 1,000 functions in one module. | 100 launches. First parsed catalog p95 32.04 ms. Fetching the dense module p95 12.59 ms before JSON parsing. Rendering excluded. |
| How soon does the editor return a form? | [Startup](benchmarks/startup.md) launches a fresh process, fetches assets and requests a target from a 100-file project. | 100 samples per mode, browser excluded. By name, p50 30.08 ms and p95 35.72 ms. Project p50 31.66 ms and p95 36.72 ms. First label preview p95 0.61 and 0.62 ms respectively. |
| Can I refresh a large project without losing a draft? | [Discovery and refresh](benchmarks/rescan.md) checks 100 and 10,000 modules with additions, broken files, recovery and removal. | At 10,000 modules the protocol open p95 was 172.15 ms by name and 348.18 ms by project. Chromium resumed the draft through 100 measured cycles. |
| Does drag location matter? | [Five alternating pairs](benchmarks/browser.md#paired-drag-trials-on-25-december-2026), 600 measured trials. | At two fields the canvas took 33.3 ms longer at p50. At 1,000 fields the two p95 values were within 0.4 ms on this host. |
| When can a person see, edit, undo and reopen? | [Chromium](benchmarks/browser.md#300-trial-installed-batch-on-25-december-2026) checks observable outcomes for 2, 200 and 1,000 fields. | 100 trials per size. At 1,000 fields the drag p95 was 337.2 ms and reopen p95 was 300.7 ms. The earlier ten-sample medians below use a different CPU allocation. |
| How does the editor behave during repeated edits and external changes? | [Session workload](benchmarks/session.md) exercises edits, history, disk changes, conflict visibility and recovery. | In one 100-update burst per build, installed Chromium refresh p95 was 1,614 ms on a fixed interval and 167 ms with the adaptive watcher. A first change after idle can still wait for the long interval. |
| How does a single edit scale to a thousand controls? | [Paired sessions and browser diagnostics](benchmarks/scale.md) compare five alternating pairs, with repeats for CPU contention. | Reusing Layers buttons changed the original 1,000-field edit p50 from 177.5 to 151.4 ms and redo from 135.3 to 68.7 ms. Results varied on the shared host. |
| How does a large mixed page behave? | [Board layout](benchmarks/pages.md) changes headings, a form and nested text, drags a paragraph, verifies history, saves exact Python and reopens. | 100 trials per size, 200 and 1,000 components. At 1,000 the drag p95 was 259.8 ms and reopening took 230.7 ms at p95. |
| Does native editing retain widgets? | [Qt retention](benchmarks/qt_retention.md) tracked a 200-field form over two hours of periodic edits. | 1,094 widgets at every idle sample. Qt anonymous PSS rose by 0.54 MiB in this single offscreen run. |
| What stays resident between editing bursts? | [Retention](benchmarks/retention.md) returns to the same project, idles between changes and closes a second tab after each cycle. | 120 cycles in two hours. Editor RSS grew from 11.07 to 12.76 MiB. Chromium RSS grew from 529.59 to 643.41 MiB. Separate [renderer controls](benchmarks/renderer.md) showed that browser automation affected memory use. In [standalone Chrome](benchmarks/standalone.md), renderer memory fell from 101.98 to 41.37 MiB during the quiet minute after 480 actions. |
| Can a developer build and later change a board? | [Trial kit](research/trials/README.md) defines equivalent tasks, scoring and a [solo walkthrough](research/trials/owner.md). | [Maintenance rehearsal](research/layout-edits.md) is scripted. There are no human five-minute creation or fifteen-minute deployment results. |

## Installed development pair, 25 December 2026

One batch on Linux x86-64, CPython 3.12.16, with process affinity to
eight logical CPUs on a shared 32-CPU host. The one-minute load average
ranged from 5.4 to 6.1 at the boundaries. Other workers paused heavy
builds for the run. The startup fixture had 100 files of 100 lines each.
The browser workload used Playwright 1.66.1 with headless Chromium
161.0.8219.4 at 1440 × 940. Each launch includes a fresh editor process.
Browser timings include automation and waiting for the UI. They exclude
starting Chromium. All measured trials completed.

| Public fields | Launch | Select last | Drag | Edit to preview | Undo | Redo | Save | Reopen |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 95.9 | 49.8 | 111.2 | 116.9 | 33.0 | 33.2 | 66.5 | 93.6 |
| 100 | 108.1 | 49.2 | 127.0 | 116.6 | 33.3 | 33.3 | 66.5 | 107.4 |
| 1,000 | 216.4 | 52.1 | 250.8 | 197.1 | 152.6 | 165.3 | 251.9 | 217.5 |

Values are medians in milliseconds. At 1,000 fields, profile the cost of
updating the preview and rebuilding Layers during drag, undo and save.
The ten-sample browser run is a smoke measurement. Use the full driver
on a reserved host before setting latency budgets.

The harness was staged at `e5a69dc6` with hug `957a232e`. SHA-256 for
the installed executables, shared by both drivers, identifies the exact
build even when development version numbers repeat.

| Artifact | SHA-256 |
| --- | --- |
| hug | `a790e9664f016231c6283731079fa9d2a198c46d1f712797369779d993a422fb` |
| hug-studio | `d8213ecdea8d8cb03a4068151ea869f7512a312f1a1ea21daf64fa8158ac0030` |
| startup.py | `530e6db56ee504031bf559d26696c0fcc0cdce28bce47b54b7a87f36ba6009d4` |
| browser.py | `6963219ee7242871936e8c2c7b47fd6ab663f3fb28d735a63b3e303de277cadc` |

## Further measurements

Track p50, p95, spread, sample sizes and timed-out attempts. Validate
any proposed regression threshold on repeated independent runs and include
the workload with every result.
