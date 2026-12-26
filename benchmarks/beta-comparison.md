# Fresh CLI shipping quotes on protocol 28

[HOPE 315](https://github.com/hugapi/HOPE/blob/aca0939db4749d6d6b4dcbba3293431a2f2a147f/all/HOPE-315--Performance.md)
asks how long a developer waits for one correct CLI result. The [earlier
Typer comparison](README.md) measured a different development wheel.
This check uses the same driver, Python version and pinned dependencies
with the Linux x86-64 wheel built from `f3749662`. It measures a fresh
command on a warm filesystem. Other tasks such as editing the function,
reading help or processing many quotes in one process need separate trials.

## Reproduce

Use a clean CPython 3.12.16 virtual environment and the [pinned dependency
list](README.md#reproduce). The trial installed only those packages and
the frozen wheel into a venv created without pip. The build environment's
pip performed the installation. Run from the checkout, with `v` set to
the absolute directory of this environment and `out` a temporary directory.

```bash
"$v/bin/python" -IB tools/check_wheel.py --installed wheelhouse/hug-3*.whl
env -i HOME="$out" LANG=C.UTF-8 PATH="$v/bin:/usr/bin:/bin" \
  taskset -c 4,5,20,21 "$v/bin/python" -I benchmarks/compare.py \
  --samples 100 --repeat 5 > "$out/cli.json"
```

Each implementation runs from a separate temporary directory with the
same [shipping function](../examples/shipping/file.py). The [driver](compare.py)
sets `HUG_PYTHON` to the interpreter used for both Python controls.
Before timing, Hug and Typer must reject an invalid weight with exit 2,
name the field and leave a call marker absent. Each path must return
12.5 by default and 45.0 with the international flag. The timed commands
use `10 --international`, with empty stdin and captured pipes.

- `hug run calculate_shipping` discovers the function by name and starts
  an isolated Python worker.
- `python cli.py` with Typer 0.29.5 imports the known function, wraps
  it to print the result and runs Typer's parser.
- The plain `python cli.py` control imports the function directly and
  handles just the illustrated positional weight and flag. It lacks
  equivalent general validation.

Only one command runs at a time. Order rotates each sample and reverses
on alternate repeats. Each timer spans launch, result collection and
exit. The driver aborts unless each timed process returns zero, writes
exactly `45.0` and a newline to stdout, and writes nothing to stderr.

## Trial identity and host

- Commit `f3749662fbbd81872d239a6732c18d41730c9614`, release-mode
  `hug-3.0.0a2-cp311-abi3-linux_x86_64.whl` on CPython 3.12.16.
- Fedora Linux 7.3.8-300.fc45.x86_64, glibc 2.44, AMD Ryzen AI Max+ 395,
  32 logical CPUs. The local cgroup reported no CPU or memory cap.
- Driver and all children shared the affinity mask 4, 5, 20, 21, two
  physical cores with simultaneous multithreading. Other users of the
  machine were unrestricted. The first three-second check below 10%
  busy time on each of those CPUs triggered the run after 57 seconds
  of preflight monitoring. Busy time excludes idle and I/O wait.

| Input | SHA-256 |
| --- | --- |
| Verified wheel | `0449eea9123832b5b6b2e40c479e25d4f97d7b4905d9cafaacebec4c533df11a` |
| Installed executable | `19dd475d8bc5e704658d6a93c2d199f4ea286b9cab078cdcb47e12e5fcd15810` |
| Driver | `f8c8151c2c1868c2a2729994d67f06a2828a947a01913b74a83f338343ae63da` |
| Shipping fixture | `4e5e17002c7a4005403dff6b84b902fb7196bac528d82a38ac4b0447f3df1800` |
| Local raw launch report `cli.json` | `f3d10d33c3db54a44a75bd7d60120d2c2f990088de69343eca2a9a97118515b8` |
| Local memory probe `rss.json` | `3fd170baaa18505235dbad9bfd7b2aa61bd26dbfca39b0b0c1f41fedb5efcce1` |

The reports are retained locally in
`target/number-check/beta-comparison-f3749662/`. Raw launch commands
contain absolute paths. These hashes identify this trial only.

## Results

All 1,500 timed commands passed. Each row shows wall milliseconds at
p50 / p95 / p99 for 100 launches per command. The rightmost control is
mean nanoseconds per direct call over 10,000 iterations with typed values,
including the loop but excluding import and I/O. An independent pass over
the JSON verified the launch order and recomputed each reported percentile
from the 50th, 95th and 99th sorted observations.

| Repeat | Hug | Typer | Plain script | Direct (ns) |
| --- | --- | --- | --- | ---: |
| 1 | 37.06 / 41.99 / 44.17 | 113.41 / 125.78 / 134.25 | 8.01 / 8.84 / 9.33 | 42.3 |
| 2 | 32.88 / 37.24 / 37.54 | 98.54 / 110.74 / 114.88 | 7.05 / 8.12 / 8.51 | 44.7 |
| 3 | 34.02 / 37.48 / 38.88 | 101.14 / 112.70 / 128.86 | 7.44 / 8.30 / 8.53 | 38.5 |
| 4 | 35.15 / 38.38 / 38.96 | 105.32 / 114.68 / 120.57 | 7.45 / 8.59 / 9.01 | 43.0 |
| 5 | 29.78 / 32.66 / 34.28 | 90.19 / 98.66 / 104.97 | 6.54 / 7.51 / 7.78 | 60.9 |

The shared machine's one-minute load average fell from 9.33 to 6.12
during the 72-second trial. The four logical CPUs accumulated 82.67 busy
seconds in `/proc/stat`, including 70.71 seconds of measured child CPU
time. Setup and other work contributed to that difference. The machine
was still running other jobs.

| Path | Mean child CPU ms per quote | Serial quotes/s | Peak RSS range (KiB) |
| --- | ---: | ---: | ---: |
| Hug | 33.33 | 29.61 | 16,584–16,648 |
| Typer | 101.05 | 9.82 | 32,312–32,452 |
| Plain script | 7.03 | 136.89 | 8,636–8,700 |

CPU is child user plus system time across the 500 successful launches
per path, divided by 500. Serial rate is 500 divided by the sum of that
command's wall seconds. No concurrent capacity was measured.

The separate memory probe used the same environment and CPU mask. After
`compare.prepare`, it prefixed each driver command with
`/usr/bin/time -o "$out/rss" -f %M` (GNU Time 1.9), read the peak after
each successful quote and rotated order for five rounds. These are
per-launch high-water marks. On Linux Hug replaces the CLI process with
the Python worker. No persistent workers were involved.

## What merits another run

The median of Hug's five p95s was **37.48 ms**, below the 75 ms stretch
target on this host. The previous trial's median p95 was 30.74 ms, a
difference of about 22%. The Python controls also changed, in the other
direction. The runs had different affinity and background load. Before
attributing a regression to Hug, interleave the two exact wheels under
identical affinity and profile the time spent before calling the function
if the difference persists. These shared-host samples cannot establish
a dedicated-machine release claim or predict server performance.
