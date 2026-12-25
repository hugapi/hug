# Time a fresh installation and first launch

Use a trusted [wheel pair](../tools/README.md) built from the same
source as this checkout. Keep exactly one wheel for each package in a
private directory. Use the build environment's Python, pip and packaging.
The [driver](install.py) verifies the wheel payloads before starting.
This includes RECORD, native architecture and checkout checks. Those
checks cannot authenticate a builder.

```sh
python -IB designer/benchmarks/install.py "$WHEELS" --samples 1 > smoke.json
python -IB designer/benchmarks/install.py "$WHEELS" --samples 100 > installs.json
```

Each round prepares two empty environments. It alternates which path
runs first, creates a new shipping project for each one and uses the
same interpreter for the driver and both environments.

- **Together** installs hug and hug designer with one pip invocation.
- **Separate** installs hug, verifies its dependencies and checks that
  the editor command is absent. A second invocation adds hug designer.

The driver measures creating the environment without pip separately.
It invokes the driver's pip with `--isolated`, `--no-cache-dir`,
`--python`, `--no-index`, local wheel paths and binary packages only.
The timings include each pip process. Wheel verification, generating
projects, dependency checks, counting files and cleanup are outside
these intervals. Building and downloading wheels, setting up Python,
creating accounts and deployment are outside the experiment.

Both paths start `hug design calculate_shipping --no-open` twice, in a
new process each time. Neither command has run in the fresh environment
before the first launch. Each [startup check](startup.md) fetches every
local asset, checks the shipping target and opens an inert form with
number and checkbox inputs. It requests an unsaved label change and
checks the new rendering. The project has a single 100-line module with
an import marker. A changed project or failed check stops the run.

Keep the JSON report with the wheel hashes and source revision. The
`first_open` and `repeat_open` numbers run from process start through
decoding the editable form. The separate preview requests, browser
startup, painting and shutdown are excluded from open. The report
includes raw nanoseconds, nearest-rank percentiles in milliseconds and
logical bytes. Below 100 samples per mode it reports medians only.
Installed size counts regular files in the environment excluding
symlinks. Subtracting the empty environment gives the package deltas.
These include pip metadata and bytecode and may vary with path length.
Compressed wheel size, unpacked archive size and installed size answer
different questions.

This measures first use after local installation on a running host. It
leaves the kernel cache intact. Python, pip, libraries and wheels can
already be resident. A cold disk, network install and first browser
session each require a different experiment.

## Linux x86-64 results on 25 December 2026

We used the [guarded pair](../tools/paired-upgrade.md) at `6121c27b`
with hug `f5100fe6`, CPython 3.12.16 and pip 26.1.2. The test ran on
shared Fedora 45 with an AMD Ryzen AI Max+ 395, Btrfs temporary storage
and affinity to logical CPUs 2 and 18 on one physical core. Two brief
memory samples per minute shared that core. The long browser workload
used a separate core. Other work continued on the host.

| Package | Wheel bytes | Unpacked bytes | Installed bytes |
| --- | ---: | ---: | ---: |
| hug | 5,565,426 | 14,432,411 | 14,639,731 |
| hug designer | 4,382,197 | 10,180,479 | 10,183,235 |
| Both | 9,947,623 | 24,612,890 | 24,822,966 |

All 400 installations across two batches completed and all 800 launches
passed the protocol and project checks. Every installed pair had the
same logical size. The empty environment contributed another 15,082 bytes.

### Completion timing

The first batch used the original driver `76b90eb3` and inherited the
installer's standard streams. With a timeout, this CPython's POSIX
subprocess wait doubles the polling delay up to 50 ms. The 100 pair
installs occupied just ten distinct whole-millisecond bins. To reduce
this measurement artifact, the current driver captures subprocess output
in pipes and waits for end of file, retaining the timeouts. That batch
occupied 74 bins. The ordinary installer retains its visible output.
The runs were sequential on a shared host. Differences between them
cannot establish a change in product speed.

The table gives milliseconds for 100 installations per path in each
batch. The first ran 18:47:35–18:51:25 UTC with one-minute load 8.04 to
6.33. The second ran 18:52:36–18:56:10 UTC with load 7.76 to 7.08.

| Path and operation | Original p50 | Original p95 | Pipes p50 | Pipes p95 | Pipes p99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Together, environment | 31.78 | 33.07 | 24.24 | 30.16 | 30.91 |
| Together, install both | 464.53 | 515.00 | 433.95 | 498.97 | 519.31 |
| Together, first open | 30.92 | 35.87 | 31.05 | 38.09 | 39.92 |
| Together, first label preview | 0.48 | 0.56 | 0.50 | 0.64 | 0.66 |
| Together, repeat open | 31.19 | 35.61 | 30.65 | 37.49 | 38.49 |
| Separate, environment | 31.77 | 31.94 | 25.02 | 30.19 | 30.49 |
| Separate, install hug | 414.44 | 464.74 | 390.84 | 456.04 | 482.95 |
| Separate, add editor | 364.36 | 414.62 | 351.20 | 425.44 | 447.52 |
| Separate, first open | 31.34 | 35.78 | 31.91 | 38.17 | 40.35 |
| Separate, first label preview | 0.48 | 0.57 | 0.51 | 0.60 | 0.63 |
| Separate, repeat open | 31.26 | 35.28 | 31.58 | 37.10 | 39.11 |

To repeat the experiment with the same source, use a private archive
of `6121c27b`. Copy `designer/benchmarks/install.py` and the matching
`startup.py` from `76b90eb3` for the first batch. For the second batch
use the revised `install.py` and `designer/tools/check_install.py` with
output capture. Pin the invocation with `taskset -c 2,18` on this host.
The [wheel table](../tools/paired-upgrade.md) identifies both binaries.

| Local report or driver | SHA-256 |
| --- | --- |
| Original JSON | `cc78b75ed2af31c3652584d105b0b3c9d8b57fe09f55e68467143eebcefb7a76` |
| Revised JSON | `754427cdf8e18360927e6c43615f4a722f0d437b8138b2ced81c33e91f8387de` |
| Revised install driver | `67fa6b1de92a7d7a4ec7e35f2fbed8bff6e532e94487a705b66cf4adb56b47cb` |
| Revised installation helper | `ae6e22d7b69d8d0666b366f9989128113648174520f8e02aa81a2e888253a23c` |
