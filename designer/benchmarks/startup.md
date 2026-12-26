# Time a fresh hug studio session

Use the [installed wheel pair](../docs/runtime.md), its exact source
checkout and an idle machine.
The [driver](startup.py) requires Python 3.11 or newer. It always launches
the installed `hug design` command. A development binary override cannot
substitute for the optional wheel or launcher. Start in the checkout root
with the combined environment active.

```sh
python -IB designer/benchmarks/startup.py --files 3 --samples 2 > smoke.json
python -IB designer/benchmarks/startup.py --files 100 --samples 100 > startup.json
python -IB designer/benchmarks/startup.py --files 10000 --samples 100 > large.json
```

Each command generates a temporary nested Python project. Every module is
100 lines long and defines one public function, one private function and
module constants. The middle one contains the ordinary shipping example.
All the others define `quote`. Importing any module would leave a marker.
Each launch must find the right shipping module, expose only the expected
public functions, show number and checkbox controls, and render a changed
label in an inert preview. The driver checks the marker on every launch
and compares the project fingerprint before and after the batch. Any
failed check aborts the run.

The driver reads the [static directory](../static) once before starting
the clock. Project and library sessions each serve a different document
at `/`. One untimed library launch verifies its HTML. Each timed project
launch requests the project document at `/` and each JS and CSS file at
its relative URL, including modules imported by other scripts. An empty,
missing or byte-different asset fails the run. The report includes each
URL, byte count and SHA-256 in `environment.assets`. Compare that map
across runs to distinguish a payload change from a timing change. This
measures the full local distribution, including assets a browser might
load lazily. Use the [browser driver](browser.md) to measure actual UI work.

## Interpret the data

Run `hug design calculate_shipping --no-open` and `hug design . --no-open`
once each to warm the filesystem, then alternate their order every round.
The driver does this automatically. Every sample uses a fresh process.
The project case chooses the shipping function from the returned list.

| JSON key | Externally timed interval |
| --- | --- |
| `url` | Immediately before starting the process to reading its loopback address |
| `project` | Same start through loading the all local assets and the decoded project listing |
| `open` | Same start through selecting shipping and decoding its editable field data and inert HTML |
| `preview_request` | A separate round trip for the first label change, including response decoding |

These timings include the interpreter probes, process handoff, local HTTP
and client work. The client requests assets sequentially, using separate
connections. It never logs private session URLs. The driver excludes
browser startup, JavaScript execution, painting, keyboard interaction,
saving and shutdown. Measure browser interaction and human performance
separately. A fast protocol result alone does not prove the UI feels fast.

The JSON includes both sets of raw samples in nanoseconds and nearest-rank
percentiles in milliseconds. Fewer than 100 launches per case sets
`smoke` to true and reports only the median. The report also includes
binary and harness hashes, platform, Python and distribution versions,
and CPU affinity and load when available. Archive the report alongside
the source revision, wheel hashes, compiler, CPU model, quotas and temporary
filesystem. Keep shared-host data separate from a dedicated reference run.

Follow [HOPE 315](https://github.com/hugapi/HOPE/blob/04c5137174a2a4afa5461b415a9c76f57b759d62/all/HOPE-315--Performance.md).
Do at least five alternating runs of equivalent builds on a controlled
runner before comparing them. Investigate a repeatable regression over
5% that exceeds measured noise. hug's UI and source-inspection targets
apply to different operations. This workload makes no claim about their
results, peak memory, sustained capacity or an editor launch budget.

## First installed pair

The original driver fetched the shell, stylesheet and one script. Later
builds split JavaScript into modules. Compare timing only after measuring
both builds with the same driver and matching source for each build.

On 25 December 2026 the [raw report](startup-linux-9419e295.json) recorded
one warm batch on a shared Fedora x86-64 workstation with AMD Ryzen AI Max+
395, Python 3.12.16 and a tmpfs project directory. Driver and child affinity
covered logical CPUs 16–19. Those CPUs were not reserved. The one-minute
host load rose from 6.41 to 6.92. No CPU quota was recorded. A three-file,
two-sample smoke run preceded the batch.

```sh
taskset -c 16-19 python -IB designer/benchmarks/startup.py --files 100 --samples 100 > startup.json
```

All 100 fresh launches per mode passed the correctness checks. Times in
milliseconds include one complete shell, stylesheet and script transfer per
launch. The last row in each group measures only the first label preview.

| Entry | Milestone | p50 | p95 | p99 |
| --- | --- | ---: | ---: | ---: |
| Function | URL | 32.53 | 45.50 | 53.71 |
| Function | Listing | 34.50 | 49.36 | 57.29 |
| Function | Open | 35.35 | 50.40 | 58.93 |
| Function | Label preview | 0.49 | 1.08 | 2.61 |
| Project | URL | 33.71 | 50.38 | 64.64 |
| Project | Listing | 35.39 | 52.88 | 67.56 |
| Project | Open | 36.00 | 53.62 | 68.70 |
| Project | Label preview | 0.48 | 1.11 | 3.00 |

hug revision `9419e2951258e14a337d6235cbc308096b336948` was integrated in
`cf4603eac06f24baaee75b4156e72a77955f4819`. hug studio contained additional
uncommitted changes when built. Use the artifact hashes to identify the
actual release-mode builds in this preliminary run.

| Wheel | rustc | SHA-256 |
| --- | --- | --- |
| hug 3.0.0a2 | 1.100.0 | `335133a37e415dd0ea2a899401e492f8c0415369f274f8cb4063ad3aa360c42a` |
| hug-studio 0.1.0a1 | 1.100.1 | `5d30d0428221ae4b70cdf740a94de8e358c6222029960a139703ca0dadf27449` |

The raw report includes hashes of both installed executables and both
driver files. This single batch establishes a local observation only. It
cannot establish a reference budget or a comparison between products.
