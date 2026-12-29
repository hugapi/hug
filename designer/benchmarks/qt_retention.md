> Historical Qt procedure at `7d29a570`. For current desktop builds see the [Flutter editor guide](../flutter/README.md).

# Native startup and periodic editing

Use Linux with readable `/proc/self/smaps_rollup`, the [matching installed
wheels](../docs/runtime.md) and [native dependencies](../docs/native.md).
Activate that environment and run the driver (`7d29a570:designer/benchmarks/qt_retention.py`) from the
checkout root. It needs no display, network service or browser. The example
keeps the JSON Lines output in a private temporary directory.

```sh
RUN=$(mktemp -d) || exit 1
python -IB designer/benchmarks/qt_retention.py > "$RUN/smoke.jsonl"
```

The default is three cycles of two seconds each with 200 fields. Use
`--fields 2 --cycles 0` to measure just startup and the first memory
sample on the original [shipping form](../../examples/shipping/file.py).
For two hours of periodic editing and a matched idle control, run the
following commands **sequentially** on the same reserved machine. Keep
the Python environment, wheels, CPU affinity and Qt settings fixed.

```sh
python -IB designer/benchmarks/qt_retention.py --fields 200 --cycles 120 --interval 60 > "$RUN/edit.jsonl"
python -IB designer/benchmarks/qt_retention.py --fields 200 --cycles 120 --interval 60 --idle-only > "$RUN/idle.jsonl"
```

## One editor session

A supervisor creates a private copy of shipping, inserts any extra text
fields between Weight and International and adds a marker that would
appear on import. It starts a fresh isolated Python interpreter with
Qt's offscreen platform. The worker calls the installed `hug_studio`
entry point in native mode. A subclass of the installed window drives
Qt input and counts requests. The normal editor, pipe, Rust backend and
source watcher remain active. The supervisor imports no Qt code.

`launch_ns` starts immediately before spawning the interpreter and ends
when Weight is selected consistently in Layers, the editable inspector
and the disabled preview. The checked handle must have the right
accessible name and be hittable inside the viewport. The driver waits
for pending requests and the preview timer to clear. This includes
interpreter startup, instrumentation, imports, the launcher's protocol
check and opening the form. It excludes project preparation, the outer
`hug design` CLI and later environment reporting. A fresh process can
still benefit from the filesystem cache.

Each cycle uses QTest to replace the Weight label with a distinct value,
then triggers Undo, Redo, Undo and Reload. The driver verifies selection
and the expected label after each action. It waits for the next deadline
using a Qt timer, leaving the event loop free to process background work.
`--idle-only` retains the same checks, samples and watcher without edits
or reloads. Neither mode saves or runs the application. See the
[short Qt benchmark](qt_studio.md) for review, save and reopen.

At every snapshot the driver requires the original field order, disabled
preview inputs and button, one visible top-level window, a clean draft,
empty history and an unchanged project fingerprint. A normal cycle adds
four previews and one open. Only the initial project request, the initial
open and status polls are allowed otherwise.

## Reading the report

* The first two records contain the workload, wheel hashes where the
  installer recorded them, environment, source hashes and launch time.
  `start` is the baseline after setup. All timings use `perf_counter_ns`.
* Each numbered record includes `actions_ns`, an `active` sample after
  returning to the original state, an `idle` sample at the deadline,
  cumulative request counts and `elapsed_ns` since the baseline.
  `idle_budget_ns` is the time left after work and active measurement.
  A negative budget means an overrun. Treat such cycles as continuous
  load even though they still contain two samples.
* The [Linux sampler](pss.py) reads the Qt interpreter and Rust backend
  separately. The driver checks ownership, parent, start time and
  executable identity before sampling and rechecks process identity
  after each read. `pss_kib` includes a proportional share of shared
  mappings. Compare `anonymous_kib` and `file_kib` as well. `private_kib`
  sums private clean and dirty pages. Adding `rss_kib` across processes
  can double-count pages. Divide KiB by 1,024 to obtain MiB.
* The driver also counts Qt widgets and open descriptors. Samples are
  sequential and may miss transient peaks. The Qt figures include the
  worker's automation and measurement costs. No collection is forced.
  Compare repeated idle samples after warm-up with the idle-only control.
  Other processes sharing mapped files can affect PSS in either run.
* Require exit status zero, the requested number of cycles and a final
  `"complete": true` record. `total_ns` covers process startup through
  shutdown and the final project check. Completion requires the window
  to close and the Rust process to exit successfully. A failed Qt check
  reports the phase, cycle and exception type. An expected state has
  a 20-second polling deadline. The supervisor allows 90 seconds plus
  the requested intervals and 30 seconds extra per cycle.

The [browser trial](retention.md) uses a different workload and process
model. Neither offscreen driver measures human response or display latency.

## Short verification on 25 December 2026

Four independent launches passed on shared Fedora 45 x86-64, CPython
3.15.2, Qt and PySide6 6.11.2, Fusion, 1180 × 760, pixel ratio 1.
Affinity was `0,1,16,17` on an AMD Ryzen AI Max+ 395. One-minute load
ranged from 1.00 to 2.67 at run boundaries. The installed pair used
protocol 26. Launch is one observation per run. Edit is the median time
from focusing the label through verified preview, including debounce.

| Fields | Cycles × seconds | Launch ms | Edit ms | Widgets | Qt / Rust descriptors |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 3 × 1 | 159.1 | 107.1 | 104 | 8 / 9 |
| 200 | 5 × 1 | 301.9 | 108.7 | 1,094 | 12 / 9 |
| 200 idle | 5 × 1 | 306.3 | — | 1,094 | 12 / 9 |
| 1,000 | 3 × 2 | 953.5 | 164.1 | 5,094 | 12 / 9 |

Widget and descriptor counts held steady within each run across all
36 snapshots. No cycle overran. Memory below is MiB from baseline to
the final idle sample.

| Fields | Qt PSS | Qt anonymous PSS | Rust PSS | Rust anonymous PSS |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 55.65 → 55.72 | 48.77 → 48.81 | 3.97 → 4.13 | 0.59 → 0.63 |
| 200 | 82.67 → 83.17 | 66.17 → 66.61 | 8.31 → 8.60 | 1.77 → 1.81 |
| 200 idle | 82.56 → 73.15 | 66.15 → 66.19 | 8.37 → 5.11 | 1.77 → 1.77 |
| 1,000 | 152.10 → 153.96 | 135.61 → 137.51 | 11.75 → 12.53 | 4.98 → 5.52 |

The idle control's total PSS moved substantially while anonymous PSS
barely changed. The short trials cannot establish long-term stability.
A separate probe appended a comment in its temporary project after
the baseline. The driver failed at the first idle check with exit
status 1 and `complete` false. A zero-interval edit yielded a negative
idle budget as expected.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `a2cf83e9b31c50d49034edef9245b4c8263ae427b0a4ae473d5ae8e8c2c47369` |
| hug-studio 0.1.0a1 | `c3ba08150a364679aead5dbf449d2c0462abc9ef927cec535292817430ab839c` |

## Two-hour edit session on 25 December 2026

The 200-field edit command above completed all 120 cycles in 7,200.37 s
with the same wheels, offscreen environment and affinity as the short
checks. Other work shared those cores, including the [web run](retention.md).
These are observations from one machine. The first idle-only run ended
after cycle 71 without a completion marker and is excluded.

| Idle snapshot | Baseline | 60 minutes | 120 minutes |
| --- | ---: | ---: | ---: |
| Qt PSS, MiB | 73.06 | 84.03 | 84.00 |
| Qt anonymous PSS, MiB | 66.14 | 66.68 | 66.68 |
| Rust PSS, MiB | 5.34 | 8.90 | 8.90 |
| Rust anonymous PSS, MiB | 1.77 | 1.80 | 1.80 |
| Qt descriptors | 12 | 8 | 8 |
| Rust descriptors | 9 | 9 | 9 |

All 121 idle observations had 1,094 widgets. The edit took 108.0 ms
at the median and 111.6 ms at the nearest-rank 95th percentile.
The smallest remaining cycle budget was 59.79 s. Changes in shared
file mappings can affect PSS. A single session cannot establish a
long-term memory bound.

## Two-hour idle control on 25 December 2026

The repeat idle-only run with the same protocol 26 wheels completed
120 one-minute cycles in 7,200.39 s. The benchmark recorded a completion
marker, 6,545 status checks and no edits. The process shared the host
with other work. The smallest remaining cycle budget was 59.99 s.

| Idle snapshot | Baseline | 60 minutes | 120 minutes |
| --- | ---: | ---: | ---: |
| Qt PSS, MiB | 82.67 | 82.69 | 82.75 |
| Qt anonymous PSS, MiB | 66.18 | 66.27 | 66.27 |
| Rust PSS, MiB | 8.46 | 8.46 | 8.02 |
| Rust anonymous PSS, MiB | 1.77 | 1.77 | 1.77 |
| Qt descriptors | 12 | 8 | 8 |
| Rust descriptors | 9 | 9 | 9 |

All 121 observations had 1,094 widgets. Qt anonymous PSS grew by 92 KiB
during the first hour and held steady between the two hourly snapshots.
The baseline shared mappings differed from the edit run. These are two
single sessions on the older pair. They do not establish a memory bound
for the current build.
