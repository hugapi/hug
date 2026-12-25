# Native function discovery in a million lines

The [HOPE 315](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-315--Performance.md)
large project case asks how long a fresh Hug process takes to find one
function by name and print its description. The stretch target is p95 at
or below 500 ms for 10,000 files of 100 lines on a pinned reference machine.

## Run on Linux

Use CPython 3.11 or newer as the driver and an installed release build of
Hug. From the repository root, with its virtual environment active, run a
short setup check followed by a full set of launches.

```sh
python -I -B benchmarks/discovery.py --binary "$(command -v hug)" --files 10000 --samples 3 > smoke.json
python -I -B benchmarks/discovery.py --binary "$(command -v hug)" --files 10000 --samples 100 > discovery.json
```

Omitting `--binary` selects the Hug executable in the driver's scripts
directory. The driver uses only the Python standard library. Keep the
binary and checkout unchanged until the run finishes. Record the wheel
digest, revision, CPU model, quota, temporary filesystem and machine load
alongside the report. Repeat at least five times and alternate builds
before making comparisons.

## What the driver checks

A separate tiny project has package initializers and a shipping module
that would create a marker if imported. The harness verifies all of these
conditions before generating the measured tree.

- A bare name resolves to the nested shipping module.
- Adding a namesake gives an ambiguity error with both candidates in path order.
- Replacing the namesake with invalid syntax fails a bare-name scan and
  identifies the damaged file and line. An explicit file selection still works.
- No import marker appears.

The driver directly spawns the specified executable. Each child receives
only `PATH=/dev/null` and `HUG_PYTHON=/dev/null/python`. This exercises the
native command with normal interpreter lookup disabled. It does not trace
system calls or detect every possible hard-coded interpreter path.

## Timed project

Each top-level package holds up to 1,000 files, with groups of up to 100
files in nested packages. Each `__init__.py` counts as one file. Every file
has exactly 100 newline-terminated lines. Each line defines a uniquely
named public function except for the three lines of the unmodified
[shipping function](../examples/shipping/file.py) in a module near the
middle of the tree.

The default corpus contains **999,998 public functions**. This deliberately
dense input makes retaining every function description expensive. It is a
stress test. Typical projects can have very different symbol counts.
`tree_sha256` covers each relative path and its contents in generation
order, with a zero byte after each path and each file.

## Read the results

One complete untimed launch warms the filesystem and supplies a reference
report. Each timed launch runs `hug inspect calculate_shipping --json` in
the same temporary tree. The driver checks the target, public visibility,
source evidence, names, types, controls, requiredness and boolean default.
Every report must also match the warm-up output byte for byte. An unexpected
exit, stderr output or incorrect report aborts the experiment.

- `wall_ms` gives nearest-rank p50, p95 and p99 from immediately before
  `posix_spawn` until `wait4` reports exit. The interval includes process
  creation, the native scan and writing the report to a temporary file.
  Driver-side parsing and validation happen afterward.
- `peak_rss_kib` summarizes Linux's per-child maximum resident set in KiB.
  The high-water mark includes initialization. It is not a heap profile.
- `samples` contains each launch in order with wall nanoseconds, peak RSS
  in KiB and combined user and system CPU milliseconds. Parallel work can
  consume more CPU time than elapsed wall time.

Fewer than 100 launches sets `smoke` to true. Treat those runs as harness
checks only. The warm-tree results do not measure cold storage or an
in-process index lookup.
