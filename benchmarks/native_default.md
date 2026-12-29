> Historical measurements. The widget drivers were retired after `7d29a570`. Use that revision to reproduce the old procedure.

# Protocol 26 desktop default on Linux

## Upgrade and rollback

The offline [upgrade check](../tools/check_upgrade.py) passed on CPython
3.13.18 with SQLite 3.54.1 and pip 26.3.1. We used a project-local copy
of the interpreter from a cached manylinux image with host SQLite on
Linux x86-64. Both wheels were frozen `3.0.0a2` builds for
`cp311-abi3-linux_x86_64`. The local protocol 25 baseline was
`f36dd98f`. The [CI workflow](../.github/workflows/protocol-upgrade.yml)
uses a different baseline, `fbe5a2c1`, whose wheel was unavailable locally.

| Source | Protocol | SHA-256 of wheel |
| --- | ---: | --- |
| `f36dd98f` | 25 | `a6eeb20472e2f42f000b462d48edb2412c6e748a2992f3e4637e30b518cf6d18` |
| `a9ac8a21` | 26 | `d6255f74b53e1d2331bfe5ff63a629a94848001b584e0264b9784ba0e0d4e91b` |

The driver installed protocol 25 into an empty environment, replaced it
with 26 and restored 25. Both mismatched CLI and worker combinations
refused execution before importing the project. The installed CLI read
the original SQLite rate and returned 45.0 at all three stages.
Protocol 26 inspected the function without importing it. Uninstall
restored the initial file inventory.

```sh
python3.13 -IB tools/check_upgrade.py --protocol-upgrade \
    target/trial-f36dd98f/dist/*.whl target/trial-a9ac8a21/dist/*.whl
```

## Desktop startup

Both `hug ui calculate_shipping` and `hug ui --native calculate_shipping`
opened an offscreen Qt window with usable controls and returned a visible
45.0 for an international 10 kg package. Separate smoke checks passed
on CPython 3.12.16 and 3.13.18 with PySide6 Essentials and shiboken6
6.12.1 from local wheels. Each environment installed the exact protocol
26 wheel above.

A third isolated environment on 3.13.18 installed only the core wheel.
`hug run calculate_shipping 10` returned 12.5. Both desktop invocations
exited 2 with guidance to install `hug[native]` or explicitly use
`hug ui --web FILE.py:FUNCTION`.

### Method

Use native_startup.py (`7d29a570:benchmarks/native_startup.py`) at `a9ac8a21`. Its
`project(root, False)` copies [shipping](../examples/shipping/file.py)
unchanged into a temporary package. The package initializer starts
QApplication and installs a timer to find the visible window. Use
`sample(root, env, False)` as written for the explicit command. For
the default command, omit only `"--native",` in the subprocess argument
list. Use the same temporary package and environment from `main` for
each pair. Alternate which command runs first. Set `HUG_PYTHON` to the
installed interpreter, `QT_QPA_PLATFORM=offscreen` and `PATH` to the
empty string. Clear display variables and other Hug, Python and Qt
overrides as in the driver.

### Timing smoke check

On CPython 3.13.18, 20 alternating pairs gave 40 correct, visible
results. Each row uses 20 fresh processes with nearest-rank
percentiles in milliseconds. The same shipping project served all pairs.

| Command | Ready p50 | Ready p95 | Launch to result p50 | Launch to result p95 |
| --- | ---: | ---: | ---: | ---: |
| `hug ui calculate_shipping` | 142.283 | 155.020 | 144.922 | 157.865 |
| `hug ui --native calculate_shipping` | 146.726 | 155.201 | 149.865 | 157.629 |

The two commands shared the same interpreter, Qt 6.12.1, wheel and
CPU mask (5 and 21, SMT siblings on a Ryzen AI Max+ 395). Other host
work continued. One-minute load average rose from 11.53 to 12.53.
These short smoke timings establish that both launches work. Twenty
observations put p95 at the second-slowest sample. A speed difference
or release target would need a larger run on a quiet host.

Readiness runs from just before launching the installed CLI through
the first event-loop check of the visible, enabled input and submit
controls. Launch to result includes filling the form, clicking Submit
and observing the visible result with the button enabled again.
These fresh processes share filesystem caches. The measurements include
the probe and Qt initialization. They do not measure a cold system boot,
screen painting, assistive technology or perceived usability.

## Matched recheck at 36f9d8ac

The new protocol 26 wheel had SHA-256
`98c4716d069e692ed7a2d3db641a014134c0e8d5d37a75c2c1c19616fc49dd7f`.
All 80 fresh processes produced a visible 45.0. Startup and CPU showed
no clear regression in this small trial. **The new process held about
1 MiB more resident memory**, already apparent before its first quote.

| Build | Command | Ready p50 / p95 ms | Result p50 / p95 ms | CPU p50 / p95 ms |
| --- | --- | ---: | ---: | ---: |
| `a9ac8a21` | default | 114.49 / 119.94 | 116.53 / 122.14 | 131.00 / 138.28 |
| `36f9d8ac` | default | 112.64 / 118.21 | 114.68 / 120.25 | 129.06 / 134.29 |
| `a9ac8a21` | `--native` | 113.38 / 117.24 | 115.42 / 119.29 | 130.50 / 134.18 |
| `36f9d8ac` | `--native` | 112.92 / 116.68 | 114.98 / 118.76 | 129.51 / 134.19 |

Repeat the method above with separate virtual environments using the
same CPython 3.13.18 and PySide6 Essentials 6.12.1. Pin to CPUs 5 and 21.
Use the same temporary project for both builds. Run 20 rounds, switching
both `CLI` and `HUG_PYTHON` per build. Each round runs both commands for
each build, default first in odd rounds, explicit first in even rounds.
The first build cycles through old, new, new, old. Record the change in
`getrusage(RUSAGE_CHILDREN)` user plus system time around each sample.
CPU covers all threads through process exit including shutdown. Both
wall times begin at launch. The median paired ready differences, new
minus old, were −1.38 ms for default and +0.34 ms for explicit. The
one-minute load average moved from 2.47 to 2.94 during startup samples.
The earlier smoke check ran under higher load. Compare within this run.

### Memory between quotes

Run three fresh default processes per build in alternating build order.
In the temporary package timer, keep the international checkbox selected
and alternate weights 10 and 12. After each result check for visible
45.0 or 54.0 as appropriate and a re-enabled button before scheduling
the next input. Pause on the event loop for 250 ms at each checkpoint
before reading `/proc/self/smaps_rollup`. The Linux CLI replaces itself
with the Qt process. All six runs completed 2,000 correct results each.

| Median KiB across three processes | Before | 1 quote | 100 | 500 | 1,000 | 2,000 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier RSS | 76,512 | 76,656 | 76,688 | 76,720 | 76,732 | 76,736 |
| New RSS | 77,532 | 77,700 | 77,748 | 77,756 | 77,756 | 77,756 |
| Earlier PSS | 61,135 | 61,224 | 61,268 | 61,287 | 61,287 | 61,286 |
| New PSS | 62,039 | 62,188 | 62,228 | 62,237 | 62,249 | 62,251 |

New RSS grew 8–24 KiB per process from quote 100 to 2,000. These idle
snapshots include mapped libraries and allocator caches. PSS apportions
shared pages and can change with other processes. The samples do not
isolate the cause of the higher baseline, capture peak memory or rule
out leaks in longer sessions or other applications.

[Compact observations](results/linux-native-default-36f9d8ac.json) list
ready, result and CPU in microseconds per round. Memory rows give the
quote count and RSS/PSS in KiB. In this matched recheck p50 is the
median of the middle two samples and p95 is the 19th sorted sample.
Round only after computing the statistics.

### Recheck or repeat

The [paired driver](native_default.py) defaults to summarizing the
archived rows with the standard library alone. It validates counts,
timing order and memory checkpoints. The tests check the frozen wheel
hashes, timing summaries, paired differences and memory growth.

```sh
python -IB benchmarks/native_default.py
python -IB -m unittest discover -s benchmarks -p test_native_startup.py
```

To collect another Linux run, use two virtual environments with distinct
directory names. Install each local Hug wheel directly with pip so that
its `direct_url.json` records the digest. Use matching Python and
PySide6 Essentials versions, with readable `/proc/self/smaps_rollup`.
The first environment is the baseline. The launcher sets the offscreen
platform and selects the matching interpreter for each executable.

```sh
taskset -c 5,21 python -IB benchmarks/native_default.py \
    --run old-venv new-venv > paired.json
python -IB benchmarks/native_default.py --check paired.json
```

The original archive used a temporary wrapper around the earlier
startup harness. The tracked companion uses explicit command and
event-loop hooks in the shared harness and records both driver hashes
for new runs. The original archive records only the earlier harness
hash. Raw timing and memory rows allow arithmetic checks. Rechecking
control visibility and result content requires running the windows.
