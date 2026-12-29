> Historical measurements. The widget drivers were retired after `7d29a570`. Use that revision to reproduce the old procedure.

# From an empty directory to a shipping quote

**Installing the wheels took most of the time on both paths.** Across
100 alternating pairs, the median share spent in pip was 89.7% for
desktop and 93.0% for web. All 200 fresh environments produced the
correct answer. Launching an already installed tool is a separate
question from first use.

| Interval, ms | Desktop p50 | Desktop p95 | Desktop p99 | Web p50 | Web p95 | Web p99 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Create environment | 0.71 | 0.91 | 1.18 | 0.71 | 1.01 | 1.45 |
| Install wheels | 865.27 | 900.38 | 916.41 | 347.65 | 365.20 | 389.80 |
| Prepare shipping project | 0.65 | 0.92 | 0.96 | 0.24 | 0.30 | 0.32 |
| Launch through ready form | 96.40 | 100.65 | 104.58 | 25.25 | 26.94 | 28.14 |
| Same launch through answer | 98.21 | 102.55 | 106.44 | 25.56 | 27.30 | 28.56 |
| Empty directory through answer | 965.53 | 1,001.81 | 1,021.02 | 374.19 | 392.03 | 416.85 |

The [ordered observations](results/linux-empty-project-af06f3cd.json.gz)
use nearest-rank percentiles. Each total spans one continuous interval.
The last three rows overlap. The web protocol times meet HOPE 315's
local stretch targets on this host. The desktop controls use a different
observation method, so a difference between paths cannot establish a
renderer speed advantage.

The release-mode wheel from `af06f3cd` had SHA-256
`5236e85740cdcb0b8da481fe0c7b6412b3c29f1eb738e4d67d4fe0b536b9c727`.
CPython 3.12.16 ran on Fedora Linux x86-64, glibc 2.44 and an AMD Ryzen
AI Max+ 395. The driver and its children shared logical CPUs 4, 5, 20
and 21. Other work continued on the workstation. One-minute system load
averages before each pair ranged from 1.80 to 3.51 with a median of 2.44.
Filesystem caches were warm. Repeat on a dedicated reference machine
before making release claims.

## What the clock includes

Each pair starts twice from an empty directory on Btrfs. The external
clock starts before creating a CPython virtual environment without pip.
External pip installs the local release wheel with no index, cache or
compiler. The driver copies the unchanged [shipping function](../examples/shipping/file.py)
and immediately launches the installed CLI. There is no preliminary import,
CLI quote or environment check. Timings end at the first checked 45.0
result for a 10 kg international package. The desktop path runs first
on even pairs and the web path first on odd pairs.

* **Desktop** installs `hug[native]` with PySide6 Essentials and shiboken6
  6.12.1. It runs `hug ui calculate_shipping` without a renderer flag.
  The copy interval includes creating the temporary package initializer
  that attaches the Qt probe (`7d29a570:benchmarks/native_startup.py`). It reuses the worker's
  QApplication and waits for visible, enabled weight, international and
  submit controls. It enters 10, clicks the checkbox and submits. A timer
  checks the visible result and enabled button on the event loop.
  The driver verifies the reported value after process exit. The timestamps
  come from the same system monotonic clock in both processes.
* **Web** installs the base wheel and runs
  `hug ui --no-open calculate_shipping`. The [driver](empty_project.py)
  checks for the printed loopback URL every millisecond. It validates the
  returned HTML form, obtains a session and CSRF token and checks one POST.
  No browser is launched. The [keyboard trial](keyboard.md) covers separate
  browser interaction on an earlier wheel.

The setup and launch paths provide different evidence. The Qt platform
is offscreen and the web measurement ends at HTML. Neither measures display
painting, human input speed or the time to write the application. A local
interpreter, pip, wheels and host GUI libraries are prerequisites. See
[Linux dependencies](../research/native-install.md). Download time, cold
filesystem startup and cleanup are outside this trial.

## Reproduce the paired trial

Use an existing CPython 3.12 driver with pip 26.1.2. Supply a directory
containing only the PySide6 Essentials and shiboken6 wheels. Keep the Hug
wheel separate. The driver reads wheel digests before and after sampling,
uses a new temporary home per environment and aborts on a failed check.
Omit `--native-wheelhouse` to run only the web path.

```sh
mkdir -p target/first-use-tmp
export TMPDIR="$PWD/target/first-use-tmp"
taskset -c 4,5,20,21 python -IB benchmarks/empty_project.py \
    wheelhouse/hug-*.whl --native-wheelhouse qt-wheels --samples 100 > first-use.json
python -IB -m unittest discover -s benchmarks -p test_empty_project.py
```

The top-level `samples_ns` and `percentiles_ms` describe web measurements
for compatibility with the earlier [release review](release-review.md).
The `native` object contains the same fields for desktop. Match samples
by index. `load_1m` records the system's one-minute load average before
each pair. The offline tests recompute the archived percentiles and
verify every total from its stages. Checking the application itself
requires rerunning the trial.
