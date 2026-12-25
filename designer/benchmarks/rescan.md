# Refresh a 10,000-module project

The [startup driver](startup.md) measures repeated fresh editor processes.
[The browser driver](rescan.py) measures explicit **Refresh list** during
one long-lived editing session per project size. Both use the same
generator. There are 100 lines per module, one public function per file,
repeated names, nested packages and import markers. One module contains
the ordinary shipping calculator. Projects start with 100 or 10,000
modules. These are synthetic workspaces with real Python files.

## Run the checks

Use an [installed release-mode pair](../tools/README.md), a matching
source tree, a private local filesystem for reports and temporary
projects, and the [Chromium environment](browser.md). Keep loopback
available and other jobs off the selected CPUs. Start at the repository
root with the driver's environment active.

```sh
set -eu
for n in 100 10000; do
  taskset -c "$CPUS" python -IB designer/benchmarks/startup.py --files "$n" --samples 100 > "$RUN/startup-$n.json"
done
for n in 100 10000; do
  taskset -c "$CPUS" python -IB designer/benchmarks/rescan.py --files "$n" --cycles 100 > "$RUN/rescan-$n.json"
done
```

Use two cycles for an initial check. Keep raw reports, command history,
CPU allocation, installation identities and any failed attempts. Compare
`tree_sha256` for the same size between drivers. The startup driver
requires every local static asset to match the served bytes.

## Preserve a draft through failure

The browser starts `hug design . --no-open`, checks that at most 100
rows are rendered, searches by function name and opens shipping. It
changes the Weight label to **Packed weight** and verifies one preview.
It leaves the draft unsaved for all cycles. Each cycle opens the picker
and searches for a function absent from the initial list.

1. Add a new module. Press Enter on **Refresh list** and check one new
   function and its **New** badge.
2. Change its parameter. Add a separate module with unfinished syntax
   and refresh. Require HTTP 409, the unchanged prior result and badge,
   and an error that omits the private marker in the malformed file.
3. Remove the malformed file and temporarily make shipping private.
   Refresh and require one update and one removal. The picker must say
   the draft is still available.
4. Remove the added module, restore shipping byte for byte and refresh.
   Require one addition, one removal and no remaining match for the
   extra module.
5. Find shipping again and resume the draft. Verify the expected label
   in Properties, Layers and the selected visible preview.

Every refresh must return focus to the search box with the original
query. The entire session must have exactly one open and one preview.
Each cycle, including the warmup, must make exactly four refreshes.
The initial and final catalog checks run separately, outside the browser clock. Every original entry
must retain its identifier. Repeated reappearance of the extra function
must leave just one retired identifier. The original tree fingerprint
must match after the editor stops. A script error, unexpected network
request, extra browser operation, spurious import or project change
fails the report.

## Reading the measurements

Each refresh interval begins before the key press and ends with the
expected focused search and matching result summary. It includes
scanning, parsing, loopback, serialization, rebuilding the list and
waiting for the DOM. File creation, edits by the external writer and
independent checks are outside these intervals. The search clock starts
before filling the query. Resume includes clicking the existing result
and checking the current draft. The references to **Refresh list**
distinguish these timings from [automatic disk watching](session.md).

Each multi-cycle run excludes one warmup cycle. Timings from the same
browser and project are correlated. `initial_ns` is one observed
launch through the first editable form. It includes a search and is
insufficient for estimating a startup percentile. The separate startup
measurements exclude Chromium and use fresh editor processes. The two
drivers both measure elapsed time with `time.perf_counter_ns()`.

## Installed measurements on 25 December 2026

The [board measurement](pages.md#installed-board-trial-on-25-december-2026)
describes this shared Linux x86-64 host, filesystem, governor, browser and
logical CPU allocation (4, 5, 20, 21). CPython 3.12.16 ran the drivers on
files staged from `974fe203` plus `rescan.py`. The `f09fb546` editor used
the earlier protocol 16 hug build at `659740ae`. The exact wheel hashes
below identify the private installations. Other development continued
on this host. A separate memory sampler briefly shared these CPUs once
per minute.

| Artifact | SHA-256 |
| --- | --- |
| hug | `5c491f3af57414ffbc924875eccab70a636b12f6b2869b4672b4e0fcf07979c5` |
| hug designer | `f09fb5460a18f045b79bef2ff007c548b0fc6a9297562321c3b953932ce99754` |
| startup.py | `f50a6703bec420ded14be66d7595547ff2731b786bfbee6575d3efd40e6f041a` |
| rescan.py | `17c1577d0ba14ae6a778305567823517ad5d6dc05c4a76c04fc663457a4e8828` |

### Startup

The small batch ran 18:16:00–18:16:06 UTC and the large batch
18:16:06–18:16:57. One-minute load averages were 8.94, 9.18 and 7.78
at the three boundaries. All 400 measured launches passed. Each mode
and size excluded one warmup. By-name and whole-project launches
alternated. Every launch fetched the same 17 assets (243,591 bytes)
and checked them against the staged sources. No import marker appeared
and the project fingerprint remained unchanged.

Each cell gives nearest-rank p50 / p95 / p99 milliseconds from 100
launches. URL, listing and open are cumulative from spawning the CLI.
The preview is a separate loopback request. By-name discovery returns
only the selected function. Project discovery lists all public targets.

| Entry and step | 100 modules | 10,000 modules |
| --- | ---: | ---: |
| By name · URL | 24.80 / 28.78 / 39.68 | 153.49 / 168.19 / 208.09 |
| By name · listing | 27.62 / 32.40 / 42.84 | 156.43 / 171.45 / 211.47 |
| By name · open | 28.15 / 33.03 / 43.38 | 156.92 / 172.15 / 212.08 |
| By name · preview | 0.42 / 0.56 / 0.77 | 0.43 / 0.55 / 0.63 |
| Project · URL | 25.63 / 28.63 / 31.11 | 273.13 / 292.21 / 305.88 |
| Project · listing | 29.19 / 33.78 / 37.16 | 318.96 / 345.02 / 358.51 |
| Project · open | 29.73 / 34.31 / 37.88 | 321.09 / 348.18 / 360.65 |
| Project · preview | 0.41 / 0.54 / 0.67 | 0.91 / 1.28 / 1.48 |

### Browser project refresh

The 100-file session ran 18:16:57–18:17:20 UTC and the 10,000-file
session ran 18:17:20–18:19:48. One-minute loads at the boundaries were
7.78, 7.61 and 11.17. The initial browser launches through selecting
shipping took 222 and 497 ms respectively, one observation each.
All 100 measured cycles plus one warmup at each size completed. This
includes 808 refresh requests with 202 intentional refusals on malformed
files. All other refreshes succeeded, preserving the draft each time.
The source tree digests matched the corresponding startup trials.

| Operation | 100 modules | 10,000 modules |
| --- | ---: | ---: |
| Add | 32.94 / 35.92 / 36.49 | 347.20 / 396.02 / 406.11 |
| Reject malformed file | 33.09 / 33.59 / 33.73 | 292.74 / 326.31 / 338.86 |
| Repair and hide shipping | 31.35 / 31.99 / 32.32 | 348.22 / 386.01 / 404.54 |
| Restore original sources | 31.04 / 31.73 / 31.81 | 348.19 / 381.28 / 391.39 |
| Find shipping | 5.09 / 5.84 / 6.91 | 8.10 / 12.31 / 16.16 |
| Resume draft | 33.98 / 34.88 / 35.33 | 32.30 / 40.89 / 42.17 |

The desktop browser used 1440 × 940 CSS pixels. The following memory
values in MiB are the start, highest observed and end values from
11 snapshots per size. The [session sampler](session.md) requested
renderer garbage collection on the initial draft and at the end.
Intermediate snapshots followed every ten cycles. The editor and
browser RSS totals include shared mappings. They can miss peaks and
exclude Python and Playwright's driver.

| Metric | 100 modules | 10,000 modules |
| --- | ---: | ---: |
| Editor process tree RSS | 9.8 / 10.1 / 10.1 | 47.4 / 52.5 / 52.5 |
| Chromium process tree RSS | 504.0 / 559.1 / 520.2 | 506.3 / 844.0 / 746.3 |
| Renderer heap used | 2.7 / 8.9 / 3.3 | 4.4 / 14.7 / 5.0 |

At both sizes the initial snapshot had 296 connected editor elements
and 26 iframe elements. Each later snapshot had 293 and 26. Two
documents remained after collection. Chromium's larger resident set
after refreshing 10,000 files warrants investigation. This measurement
cannot attribute the growth to the editor, browser caches or test
instrumentation. Repeat with independent browser processes and
proportional memory sampling before drawing conclusions.

The startup measurement and the scripted browser measurement
include different client work. Neither predicts human task time. One
host, one filesystem and one batch per project size provide development
observations only.

| Private JSON report | SHA-256 |
| --- | --- |
| Startup, 100 | `5c1b532c56448e0528387b4d389e61ecd3fb6ca621a60050c6869f85289140d8` |
| Startup, 10,000 | `268368c7ea4bdd401797ec013399d65f3fb09f895841058a189c6d98bc7e1c0f` |
| Refresh, 100 | `2b394da959920614e649b518bb80bcb0f16afa70f3458033d24dd8f404178214` |
| Refresh, 10,000 | `9be3c82245497764794cd6c80754d940f4417f0e70b2d842ed4ae61a573be4cd` |
