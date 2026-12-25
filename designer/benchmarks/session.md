# Sustained editing and external changes

The [session driver](session.py) exercises a single running editor. Use
the [paired installation](../tools/README.md), Python 3.11 or newer and
the [Chromium setup](browser.md). Use the driver interpreter
with both wheels and Playwright installed. The matching Chromium shell
can be shared. Run from the repository root.

```sh
python -IB designer/benchmarks/session.py > session-smoke.json
python -IB designer/benchmarks/session.py --files 100 --fields 100 --edits 200 --reloads 100 --every 10 > session.json
python -IB designer/benchmarks/session.py --files 10000 --fields 1000 --edits 200 --reloads 100 --every 10 > session-large.json
```

The default smoke check uses 100 files, two fields, eight edits and two
valid reloads. Use a temporary filesystem with space for the generated
tree and Chromium profile. An exhausted filesystem invalidates the sample.
The CLI prints one JSON report only after all checks succeed.

## Workload

1. Build the [nested project](startup.md) with 100 lines per Python file.
   Select shipping from a project-wide search. Additional fields are named
   optional text inputs in the shipping signature. Leave the import marker
   in place. The harness never starts the live application.
2. Replace the Weight label with numbered values and press Tab to end each
   edit. Every value must agree across Properties, Layers and the visible
   preview label. Undo the entire available history with Ctrl+Z, then redo
   it with Ctrl+Shift+Z. Check all intermediate labels and both disabled
   boundary controls. The current bound is 150 distinct property edits.
   For 200 edits the oldest available label is number 50.
3. Verify the whole generated tree is unchanged. Review the last label and
   save one setting. Parse the resulting TOML and compare it to the expected
   single override. Select International.
4. Atomically replace the module with invalid Python. Check that the
   retained inert preview is marked stale and Run is disabled. Repair
   the module with a changed International default and an extra Express
   field. Then alternate the original and repaired signatures. Each
   observed update must match the visible default in Properties and the
   field list in the actual iframe. The synthetic example in the iframe
   can use a different value than the Python default.
5. Close the browser context and editor. Check the saved bytes and project
   fingerprint after accounting for the harness's changes. A new file,
   unexpected import, browser error, nonlocal request, premature write,
   extra preview request or incorrect result fails the run.

## Reading the report

`samples_ns` contains every external monotonic measurement in order by
phase. Nearest-rank `milliseconds` include p50 for each phase and p95 and
p99 only where the phase contains at least 100 observations. An edit
includes property entry, Tab, debounce, browser automation and waiting
for the matching inspector, layer and visible preview. Undo and redo
include keyboard dispatch through the same checks. Measurements exclude
process launch, project generation, initial navigation and final shutdown.
See [browser timings](browser.md) for startup, review and save separately.

`broken`, `repair` and `reload` start immediately before atomic replacement
of a prepared module. They end when the stale notice and disabled Run, or
the expected new default, field presence and preview selection, are
observable. The baseline checked disk every 1.6 seconds in an active tab.
This serial workload makes the next change soon after the previous check,
so its results include nearly a full polling interval. It measures static
editor refresh. It cannot establish application worker availability,
HTTP reload latency or whether a request would succeed.

`elapsed_ns` includes all phases, the save, correctness checks and memory
sampling between them. `operations` counts browser POSTs, excluding the
harness's separate project verification. Timed actions exclude the memory
snapshots. Chromium's DevTools Protocol reports the renderer's document,
node and event listener counts and used JavaScript heap. `elements` counts
connected elements in the editor and preview documents, respectively.
Sample every `--every` actions and at phase boundaries. Only start and end
request forced garbage collection. Mid-session counts can include detached
documents awaiting collection. A difference across snapshots alone cannot
diagnose a leak.

Linux with readable procfs adds the editor and Chromium process trees'
resident byte sums. These exclude the driver and Playwright's controller.
Sampling can miss short-lived processes and brief peaks. RSS double counts
shared pages and does not measure private memory. The starting and ending
inspector and document states differ. For a retention investigation,
compare several sessions at the same edit and field counts, inspect
post-collection DOM counts and profile the affected process.

For comparisons follow [HOPE 315](https://github.com/hugapi/HOPE/blob/c4e2656c4eead57498eeb45c6279a0d5a858b627/all/HOPE-315--Performance.md).
Use five or more alternating baseline and candidate batches on the same
reserved runner. Keep the browser, driver, CPU allocation and filesystem
constant. Retain every raw report with source revisions, release wheel
hashes, hardware, compiler, quotas and commands. Local wheel hashes are
included when installation metadata provides them. Investigate repeatable
regressions over 5% outside baseline noise. Compare each workload and
phase independently.

## Installed Linux observations on 25 December 2026

A short correctness run was followed by one sustained session and a
separate large-project smoke check. Both used a private Btrfs temporary
directory on shared Fedora x86-64 (AMD Ryzen AI Max+ 395). The driver and
children had CPU affinity to logical CPUs 8–11 and 24–27. These CPUs were
not exclusively reserved. CPU quota was unrecorded. One-minute load
averages at the boundaries of the sustained run were 5.42 and 5.25.
CPython 3.12.16 drove Playwright 1.66.1 and headless Chromium 161.0.8219.4
at 1440 × 940. Keep the exact wheel identities because several builds
share development version numbers.

| Artifact | Compiler | SHA-256 |
| --- | --- | --- |
| hug 3.0.0a2, revision `3e292eb2` | rustc 1.100.0 | `bf97b26ed3b7075e9118d12db96b9022455026ac6e2154fc41820f38401b2fe5` |
| hug-designer 0.1.0a1 | rustc 1.100.1 | `30c3e01b61a92e6357cb641234aaad9e761ad75851a7e99470ea17669f29661e` |
| session.py | | `ae213a9ed7238fd431eb35fd2af2cae3e738a40c3311ab4889e7b281bfc9a37d` |

```sh
taskset -c 8-11,24-27 python -IB designer/benchmarks/session.py --files 100 --fields 100 --edits 200 --reloads 100 --every 10
taskset -c 8-11,24-27 python -IB designer/benchmarks/session.py --files 10000 --fields 1000 --edits 3 --reloads 1 --every 3
```

The 100-file session completed in 196.69 seconds. The browser issued
500 draft previews, one review and one save. The invalid module produced
the stale warning after 1,345 ms. Repair became visible after 1,600 ms.
The next 100 valid changes each exposed the expected default and field list.
This is one serial session with correlated observations.

| Action | Samples | p50 ms | p95 ms | p99 ms |
| --- | ---: | ---: | ---: | ---: |
| Edit | 200 | 116.58 | 118.26 | 120.13 |
| Undo | 150 | 33.30 | 38.52 | 50.53 |
| Redo | 150 | 33.26 | 49.74 | 50.89 |
| External refresh | 100 | 1,598.22 | 1,613.95 | 1,621.10 |

Across 65 snapshots, the highest observed values occurred at different
times. Both endpoints include requested garbage collection. The ending
form has one additional input.

| Metric | Start | Highest sample | End |
| --- | ---: | ---: | ---: |
| Editor tree RSS, MiB | 7.89 | 8.43 | 8.42 |
| Chromium tree RSS, MiB | 520.35 | 626.61 | 590.22 |
| JavaScript heap used, MiB | 2.78 | 8.75 | 3.15 |
| Documents | 2 | 18 | 2 |
| DOM nodes | 2,379 | 16,876 | 2,387 |
| JavaScript event listeners | 871 | 6,637 | 877 |

The 10,000-file, 1,000-field smoke check completed three edits, three
undos, three redos, review, save, invalidation, repair and another valid
change. Among its nine snapshots, the largest editor RSS was 44.05 MiB
and Chromium RSS was 758.17 MiB. This small sample checks correctness
under scale. It cannot establish sustained large-project latency,
multi-hour memory stability or a release budget.

## Adaptive watcher comparison

The [foreground watcher](../docs/watch.md) now checks again 150 ms after
a detected change and backs off during idle periods. To isolate scheduling,
the comparison used a private editor build from `4ecc1e91`. Every static
asset in that revision first matched the installed baseline. The only
source change for the comparison wheel was the watcher block of
`static/editor.js` from `b6f32efd`. The editor was compiled with the same
rustc 1.100.1. Its wheel SHA-256 was
`b0afe2036d426aac0b2923c94ed17c5888ac81d04468aa7697b00b310ab3c1da`.
The independent cache for page import candidates was outside this
ordinary-function workload.

The comparison repeated the 100-file command above. Both runs used the
same hug wheel, harness files, generated tree hash, CPU affinity, browser,
viewport, Python and filesystem. The second run's one-minute load averages
were 4.46 and 3.98. Time across all phases was 50.23 seconds. The browser
made 126 status calls, compared with 123 in the baseline. Each issued
103 opens, 500 previews, one review and one save.

| Action | Samples | Adaptive p50 ms | Adaptive p95 ms | Adaptive p99 ms |
| --- | ---: | ---: | ---: | ---: |
| Edit | 200 | 116.58 | 119.46 | 128.98 |
| Undo | 150 | 33.27 | 38.11 | 50.30 |
| Redo | 150 | 33.29 | 38.57 | 50.75 |
| External refresh | 100 | 159.83 | 166.63 | 169.03 |

For the serial burst, refresh p95 changed from 1,613.95 ms to 166.63 ms.
The first invalidation after saving took 277.34 ms and the repair took
164.40 ms. A first edit after a long idle can still wait up to a full
1.6-second interval before checking begins. The highest observed editor
and browser RSS were 10.04 and 615.74 MiB. The edit p99 increased from
120.13 to 128.98 ms. Investigate this tail and RSS on a reserved runner
before making a performance claim. One batch per build, run in fixed
order on a shared host, cannot separate scheduling effects from system
noise or establish a regression.
