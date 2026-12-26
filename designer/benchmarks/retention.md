# Periodic editing and idle retention

Use the [installed pair](../tools/README.md) with the [Chromium setup](browser.md)
on Linux with readable procfs. This complements the [sustained workload](session.md).
It keeps one editor server and one browser context with its main tab alive
while a second tab repeatedly opens and closes. The fixture contains 100
Python modules, a shipping form and a second function with one parameter.
The import markers and deliberately failing shipping handler guard against
accidental execution. Nothing is saved or run.

```sh
python -IB designer/benchmarks/retention.py > smoke.jsonl
python -IB designer/benchmarks/retention.py --fields 200 --cycles 120 --interval 60 --collect 5 > retention.jsonl
```

Each cycle edits the Weight label, moves focus with Tab, uses Undo, Redo
and Undo to return to the initial state, then navigates to the short form
and back. It opens the same project in a second tab, selects shipping
there, closes that tab and returns focus to the first. The driver checks
the visible inspector, Layers and selected preview after each history
change and checks every field after navigation. Only one tab can remain.
A script error, nonlocal request, unexpected open or preview count, or
changed project fingerprint fails the run.

The first memory sample requests renderer garbage collection. Each cycle
samples again after closing the extra tab and after waiting out the rest
of the interval. The latter requests garbage collection every fifth cycle
and on the final cycle. A negative `idle_budget_ns` signals an overrun.
The interval includes automation, verification and active editing, so the
actual idle time is shorter. Observe the same document state at fixed
checkpoints. A single transient high value cannot diagnose retention.
Linux RSS sums can count shared pages several times. The JavaScript heap,
listener and document counts refer to the primary renderer.

Use a private local output directory and preserve the complete JSON Lines
stream. Its first two records capture the installation, driver and initial
state. The following records report cycle timing, cumulative operation
counts and memory. A final `{"complete": true}` is required before treating
the intended duration as observed. A short smoke check or interrupted run
cannot establish multi-hour stability.

## Observing shared memory

On Linux, a second process can measure proportional set size (PSS)
during idle periods without changing the editor or driving the browser.
Run both commands in the same checkout, using the same Python executable.
Use a private working directory for reports and choose CPU affinity for
each process before starting it. Run this example in place of the second
command above.

```sh
python -IB designer/benchmarks/retention.py --fields 200 --cycles 120 --interval 60 --collect 5 > "$RUN/retention.jsonl" &
trial=$!
sleep 30
python -IB designer/benchmarks/pss.py "$trial" --samples 119 --interval 60 > "$RUN/pss.jsonl"
wait "$trial"
```

[The sampler](pss.py) accepts the PID of this checkout's retention driver
and checks its owner, interpreter, command and start time before and after
each sample. It follows the driver's child processes, checking ownership
and parentage, and groups the editor and Chromium executables separately.
The Python and Playwright drivers are excluded. Each line contains only
metadata or aggregate counts and sizes. The elapsed seconds refer to the
start of the driver process, including startup time.

Add `--roles` to the sampler command to break down Chromium memory by
process role. The sampler reads the role flag only for verified Chromium
descendants, including when Chromium has packed its arguments into one
string. It reports a fixed label for the browser, renderer, GPU, utility
or zygote group and uses `other` for unrecognized roles. No arguments,
paths or process IDs appear in the report. Check that the groups sum to
the aggregate on each sample. Keep a late-starting observation separate
from the earlier record. A role label cannot explain an allocation's cause.

Linux `smaps_rollup` reports each process's resident memory and its
proportional share of shared mappings. The anonymous and file columns
break down PSS. Other mappings such as shared memory contribute to the
total. Private memory sums clean and dirty private pages. Convert KiB to
MiB by dividing by 1,024. The kernel reads are sequential, so short-lived
processes and allocations can be missed. Other users of the same mapped
files can affect PSS. Treat skipped processes or missing editor and
browser counts as incomplete observations. Check both completion records
and sample counts independently. Keep kernel access controls in place.

The [renderer controls](renderer.md) separately compare local parsing,
loopback requests, iframe replacement, collection, an extra observer and
a standalone browser without a debugging connection. Their accelerated
replay excludes the editor UI. Treat it as an instrumentation check.

## Two-hour run on 25 December 2026

We launched the installed [Layers comparison pair](scale.md) at 17:22:21
UTC on shared Fedora 45 x86-64. The driver wrote its completion record
at 19:22:22 UTC. We used an AMD Ryzen AI Max+ 395, Btrfs temporary storage
and affinity to logical CPUs 3 and 19.
CPython 3.12.16 drove headless Chromium 161.0.8219.4 with Playwright 1.66.1
at 1440 × 940. The editor predated the lowercase name and the later
protocol guard. Other development and independent measurements continued
on this host. These observations characterize one session on this build.

All 120 one-minute cycles completed in 7,200.04 seconds. The remaining
idle budget after each cycle's active work was at least 58.42 seconds
and summed to 7,092.33 seconds. The driver observed 480 draft previews,
361 opens, 121 project listings, 121 history queries and 4,950 status
checks. It verified
an unchanged project fingerprint and a single remaining tab every cycle.
No save or Run action occurred.

### Memory at the same visible state

This table gives MiB after requested renderer collection. The editor
and Chromium columns are sums of Linux resident pages. The heap column
covers JavaScript in the main renderer. A request for collection does
not return all process memory to the operating system.

| Minute | Editor RSS | Chromium RSS | JavaScript heap | Documents | Nodes | Listeners |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 11.07 | 529.59 | 2.857 | 2 | 4,589 | 1,675 |
| 5 | 12.61 | 550.64 | 3.225 | 2 | 4,592 | 1,675 |
| 30 | 12.57 | 572.24 | 3.325 | 2 | 4,592 | 1,675 |
| 60 | 12.77 | 595.71 | 3.361 | 2 | 4,592 | 1,675 |
| 90 | 12.77 | 619.04 | 3.399 | 2 | 4,592 | 1,675 |
| 120 | 12.76 | 643.41 | 3.412 | 2 | 4,592 | 1,675 |

Across all 241 samples, including those taken without forcing collection,
the independent peaks were 12.78 MiB editor RSS, 737.42 MiB
Chromium RSS and 8.18 MiB heap. There were at most 17 documents,
23,037 nodes and 5,637 listeners. Every sample saw 1,869 connected
elements in the shell and 817 in its preview. After minute five,
requested collection consistently returned to two documents, 4,592 nodes
and 1,675 listeners.

### Proportional memory observations

A separate sampler observed one editor and six Chromium processes at
84 idle checkpoints from 35 min 30 s to 118 min 30 s after launch. It started
on CPUs 4, 5, 20 and 21 and moved to CPUs 2 and 18 after sample 36 to
leave the other pair of cores free. The trial's own affinity stayed
unchanged. The first and last medians each cover ten samples. Values
are MiB. Changes in other processes sharing these mappings can affect
proportional memory.

| Process group and metric | First ten median | Minimum | Maximum | Last ten median |
| --- | ---: | ---: | ---: | ---: |
| Editor, PSS | 10.13 | 7.01 | 10.30 | 10.29 |
| Editor, anonymous PSS | 3.48 | 3.29 | 3.66 | 3.64 |
| Editor, private pages | 10.11 | 3.72 | 10.29 | 10.28 |
| Chromium, PSS | 300.46 | 212.72 | 371.14 | 359.15 |
| Chromium, anonymous PSS | 151.24 | 140.67 | 213.77 | 207.39 |
| Chromium, private pages | 185.76 | 137.64 | 256.07 | 244.27 |

Another sampler on CPUs 2 and 18 broke Chromium down by role over
41 idle checkpoints from 78 min 15 s to 118 min 15 s after launch. Each checkpoint
had one browser, one renderer, one GPU process, one utility process
and two zygotes. The summed role metrics matched the aggregate in the
same sample. Neither observer skipped a process. These figures describe
only the later interval and use anonymous proportional memory in MiB.

| Chromium role | First ten median | Last ten median |
| --- | ---: | ---: |
| Browser | 14.61 | 14.60 |
| Renderer | 134.11 | 158.75 |
| GPU | 15.47 | 15.53 |
| Utility | 10.64 | 10.65 |
| Zygotes | 8.28 | 8.28 |

The renderer accounted for most of the later increase. The independent
[controller comparison](renderer.md) found that observing a replay with
Playwright changed the amount of renderer memory retained. The present
trial still includes the full observed increase. Subtracting an estimate
from a different workload would obscure what this session actually used.
These data cannot isolate a product leak or rule one out in an ordinary
browser session.

### Interaction checks

All values are milliseconds, nearest-rank percentiles over 120 correlated
observations per action. Each includes browser automation and visible
checks. Navigation covers selecting the short form and returning.
The extra tab includes opening, selecting, closing and checking the
original tab. This was a periodic workload, so these values cannot
establish throughput or human task time.

| Action | p50 | p95 | p99 | Highest |
| --- | ---: | ---: | ---: | ---: |
| Edit | 120.67 | 154.52 | 162.22 | 165.31 |
| Undo | 49.64 | 84.75 | 126.38 | 129.88 |
| Redo | 51.03 | 78.97 | 111.22 | 114.35 |
| Undo again | 48.30 | 83.84 | 128.40 | 129.01 |
| Navigate back and forth | 288.35 | 424.81 | 511.69 | 537.87 |
| Extra tab | 274.80 | 417.02 | 493.13 | 553.13 |

### Reproduction and provenance

Use the earlier [installed pair](scale.md) with the 120-cycle command
above. The driver was from `f38b94f3` with `browser.py`, `session.py`,
`startup.py` and `test_runtime.py` from `407e6044`. The separate samplers
matched `e0dcdaff` and `18e85470` respectively. To reproduce their timing,
start the aggregate sampler 2,130 seconds after launching the driver with
`--samples 84 --interval 60`. Start the role sampler 4,695 seconds after
launch with `--samples 41 --interval 60 --roles`. Both observe the same
driver PID and must finish before the driver exits. Keep all three
private JSON Lines streams separate.

| Artifact | SHA-256 |
| --- | --- |
| hug `8fea26e4` | `521f23fea8e80aaaf664294feeaf2ba6581c635157328d044bc9e5e36ab65833` |
| hug studio `f5d80027` | `7268e7ca6d228c49b7c1dc43fdc516dc6ddcbab1338a05b0c4bcb4c9546ec22b` |
| Driver | `c192695bf03d82bf23fd8366edd1d36926ffa785737faf0ffe52ee6e3bfaabbe` |
| Main report | `c726016f5d4518e9732ac2e1ec6eefbc7b640c54d69d23dd6a7d1ac686cc4555` |
| Aggregate observer | `0d82312cba116755f6f9f2c8731619227cf832bf05b8834e7528f783b79b5c46` |
| Role observer | `0cb183bd9755f29eb87ee9179e7a9315bc5cf1a1feed86a5eedf0ede0003a177` |

## Protocol 26 repeat on 25 December 2026

The 200-field command above completed all 120 cycles on shared Linux
x86-64, CPython 3.12.16, Playwright 1.66.1 and Chromium 161.0.8219.4.
The wheels were hug `d6255f74` and hug studio `c3ba0815`. Affinity
was 0, 1, 16 and 17, overlapping the [native session](qt_retention.md)
and local builds. The runs use different drivers and core builds.
Do not infer relative renderer performance from these samples.

| After forced collection | Baseline | 60 minutes | 120 minutes |
| --- | ---: | ---: | ---: |
| Chromium summed RSS, MiB | 529.64 | 597.78 | 645.70 |
| Editor RSS, MiB | 11.30 | 11.65 | 11.32 |
| JavaScript heap, MiB | 2.92 | 3.42 | 3.44 |
| Nodes | 4,615 | 4,618 | 4,618 |

All 25 collected snapshots reported 3 documents and 1,677 listeners.
Editing took 115.5 ms at the median and 127.9 ms at the nearest-rank
95th percentile. No cycle overran. Chromium summed RSS grew by about
116 MiB despite little second-hour heap growth. Summing RSS counts
shared pages repeatedly. The source of the growth remains unresolved.
