# Measuring Hug 3

Follow [HOPE 315](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-315--Performance.md).
Measure installed release artifacts. Separate fresh process launch on a
warm filesystem from cold filesystem and warm request samples. Include
worker startup. Fail a run on an incorrect answer. Record hardware, Python,
build, command, worker count and raw samples. Do not infer throughput from
a microbenchmark. No comparative claims until equivalent workloads pass.

## Linux release-mode review

The [library command benchmark](research/library-performance.md) measures
fresh processes on a warm filesystem. In a package with 1,024 re-exports,
asking for one named function with `--only` reduced median time from 11.559
to 2.649 ms and output from 474,673 to 1,051 bytes. A launch review still
needs the full catalog.

The [session comparison](benchmarks/page_sessions.md) follows 512 visits
with and without cookies. Display and table pages now admit the next
visitor without a session. The [form capacity test](research/session-limit.md)
checks the refusal and recovery path for pages that accept submissions.

The [reload retention study](benchmarks/reload_retention.md) follows
worker processes, memory and replacement delays over repeated saves.

The [page decoder comparison](benchmarks/store_decode.md) measures storage
reads and public projection with one JSON decoder per page. The
[protected board follow-up](benchmarks/store_http.md) found no reliable
end-to-end latency improvement.

[Irregular saves](benchmarks/reload_edits.md) show the time to a new answer
and the 503 responses observed during worker replacement on two projects.

The [invalid weight trial](benchmarks/invalid_weight.md) counts handler entries
independently for rejected and accepted JSON bodies at a fixed arrival rate.

The [empty project trial](benchmarks/empty_project.md) at `af06f3cd`
measured 100 fresh environments for each interface. With warm filesystem
caches and offline wheels, the p95 through a checked international quote
was 1,001.81 ms for default offscreen Qt and 392.03 ms for web HTML.
Neither time includes writing code or human interaction.

The [profile comparison](benchmarks/profile.md) includes a web worker
without reload. Local profiling added 6.425 microseconds to the paired
median p50 across twelve blocks. Reporting positions took longer.
The trial cannot establish the cost under saturation.

The [frozen review](benchmarks/release-review.md) covers nine local targets
on revision `4aed4f11`. At 1,000 requests per second on one worker the median
trial p99 was 0.218 ms for JSON and 0.252 ms for forms. This fixed rate does
not establish capacity. [Reload observations](research/reload-availability.md)
include the temporary 503s between workers. Repeat on the release candidate
and a dedicated host before making broader claims.

The separate [native startup trial](benchmarks/native_startup.md)
measured 106.153 ms p95 from launching the installed CLI through enabled
shipping controls on an offscreen Qt platform. It excludes display painting.

The [protocol 26 smoke check](benchmarks/native_default.md) alternated
the default launch and explicit `--native`. All 40 shipping results were
correct, with ready p95 of 155.0 and 155.2 ms respectively on CPython
3.13.18. This shared host trial cannot establish a speed difference.

The [one-minute mixed trials](benchmarks/mixed.md#one-minute-trials)
on `c36c5871` scheduled 750 immediate quotes and 250 async waits per
second. All 710,000 POSTs passed, including warmup and recovery. Median
trial p99 for immediate quotes was 0.184 ms without slow streams and
0.173 ms with two readers. The direction varied across the five pairs.
Four quotes fell outside the overlap check after late client dispatch.

The [fixed-rate shipping trials](benchmarks/capacity.md) checked
2,820,000 replies. Scheduled p99 crossed 2 ms between 12,000 and
13,000 requests per second. At 13,000/s the client dispatched 83% of
late requests after the deadline. In [matched trials](benchmarks/multi_client.md)
at 12,000/s, splitting the same 16 connections across two clients brought
scheduled p99 below 0.28 ms in both orders. A single client varied from
0.53 to 75.43 ms. At 13,000/s one split trial missed 25 sends. Count
unsent requests and measure dispatch delay before drawing conclusions
about the server.

## Initial shipping run

Run `python benchmarks/startup.py > startup.json` with the release wheel
installed into the active virtual environment. The harness times fresh
processes, reads stdout and checks the selected identity and actual result.
Each UI pair uses one new worker, a real loopback session, GET and POST.
The browser process is excluded. Process exit is included for help, inspection
and run. Inspection uses 100 Python files, each 100 lines. The other commands
run beside the single shipping file.

[First local samples](benchmarks/results/linux-shipping-alpha1.json) on
AMD Ryzen AI Max+ 395, Fedora Linux x86_64, CPython 3.12.16 and Rust 1.100.0.
Release wheel SHA-256 `6da6ebce17976b7f75a38b13a782a7ad7875a87fb39e39dee822518cca069b15`.

| Task | p95 over 100 launches |
| --- | ---: |
| Native help | 1.62 ms |
| Inspect | 8.69 ms |
| CLI quote | 29.19 ms |
| First form | 25.63 ms |
| Launch through first quote | 26.08 ms |

This is one workstation run with warm filesystem caches. There was no CPU
isolation or peer comparison. It cannot establish production performance.

## Fresh command comparison

[Method and results](benchmarks/README.md) · [Raw launches](benchmarks/results/linux-cli-alpha1.json)
with the local environment path replaced by `<venv>`. The 500 launches
per tool measure a single international shipping quote including process
startup. They do not measure server throughput or developer productivity.

## Local HTTP shipping comparison

[Harness and protocol](benchmarks/http.md) · [Raw measurements, gzip](benchmarks/results/linux-http-alpha1.json.gz)

| Single worker on loopback | First correct POST p50 | Scheduled p99 at 1,000/s | Closed-loop burst, correct/s |
| --- | ---: | ---: | ---: |
| Hug 3.0.0a1 | 32.09 ms | 0.231 ms | 17,543 |
| FastAPI 0.168.4 + Uvicorn 0.58.0 | 184.77 ms | 0.838 ms | 5,413 |
| FastAPI 0.168.4 + Granian 2.8.10 | 245.16 ms | 0.758 ms | 5,858 |

Run `python -I benchmarks/http.py --launches 20 --repeat 5 --warmup 3 --seconds 10 --burst 5000`
after the setup in the protocol. The last two columns are medians over five
runs. All 270,000 requests across warmup, fixed load and burst returned the
expected JSON. All 15 post-burst checks succeeded. There were no drops.
The three stacks use the same Python function. The ASGI stacks also call a
synchronous endpoint wrapper with a strict Pydantic model.

This short test used CPython 3.12.16 on a shared Ryzen AI Max+ 395 Linux
workstation. Eight clients and the server shared the machine. System load
over one minute ranged from 1.69 at start to 2.34 at finish. This tests one
small response, with shorter windows than the full HOPE 315 protocol.
The burst includes client overhead. Sustained capacity remains unmeasured.

Wheel SHA-256 `7b2806b193a68cc10e3d53ea1a9e30140f835171fdd1e4696da16ddb4afbc691`.
This build includes the provider changes from 7c847e62 before final lint
edits. The uncompressed report SHA-256 is
`ef4528a886b58ade7a990b30aec68c3fb3a73ca5809fe5e4cc1b308370f6817f`.

## Packaging comparison

[Method and Linux results](benchmarks/packaging.md) · [Raw observations](benchmarks/results/linux-packaging-alpha1.json)

The two layouts contained identical native payloads. All six single-wheel
uninstalls removed the executable. All six split installs required a
second uninstall to do that. Keep the combined distribution.

## Shipping, reload and keyboard evidence at 779cda0a

The release wheel SHA-256 was
`d292111220a4b8af0d68d5384edbfdebca7373a8461f65c67889006bdb80386d`.
Same workstation and Python as the first run, warm filesystem, no CPU
isolation. Run the startup command above, the [reload benchmark](benchmarks/reload.md)
and the [Chromium keyboard benchmark](benchmarks/keyboard.md) sequentially.
Each recorded 100 trials. Times are cumulative from launch or atomic save.

| Workload | p95 |
| --- | ---: |
| [Help, 100-file inspection, CLI](benchmarks/results/linux-startup-779cda0a.json) | 1.87, 9.68, 37.26 ms |
| First usable form and first correct submitted answer over HTTP | 33.65, 34.13 ms |
| [Save through first correct reply](benchmarks/results/linux-reload-779cda0a.json) | 59.14 ms |
| [Chromium visible form, Tab focus, entered weight](benchmarks/results/linux-keyboard-779cda0a.json) | 68.94, 71.93, 74.93 ms |
| Keyboard result with JavaScript disabled, excluding browser startup | 113.44 ms |

All 100 edits eventually returned the new default. During replacement,
probes also saw 258 previous answers, 757 refused connections and one
reset. These retries are safe only for the calculation under test.
Hug must never retry a write automatically. Check availability separately
from the edit-to-answer interval. CLI and UI launches were slower than the
first local sample. Repeat and profile import costs before attributing the
difference to a particular change.

## Sustained form submissions at 779cda0a

The [form workload](benchmarks/form.md) used the same Linux release wheel
as the keyboard trial above. Each of five workers ran separately with one
real session, CSRF token, eight client tasks and JavaScript-free HTML.
For each run, warm up for 10 seconds at 1,000 requests per second, measure
60 seconds at that rate, then send a 10,000-request burst and verify a
domestic quote. All 400,000 scheduled and burst submissions returned
the expected international result. All five recovery checks passed.

| Run | Scheduled p99 including client delay | Correct during measured minute |
| --- | ---: | ---: |
| 1 | 0.520 ms | 60,000 |
| 2 | 0.278 ms | 60,000 |
| 3 | 0.281 ms | 60,000 |
| 4 | 0.366 ms | 60,000 |
| 5 | 0.583 ms | 60,000 |

[Raw samples and environment](benchmarks/results/linux-form-779cda0a.json.gz)
include dispatch delays and before/after process-tree RSS. The workstation
also ran builds and tests during this experiment. This verifies one load
point under shared conditions. Peak memory, capacity limits, independent
sessions and comparative form performance remain unmeasured.

## Listener handoff on Linux

Repeat the [reload trial](benchmarks/reload.md) on the same shared workstation.
Each row covers 100 saves and 100 correct replies. Probe counts include
multiple attempts per save, separated by at least 5 ms. The previous
answer can still arrive between a save and the next source check.

| Reload strategy | p95 ms | Previous | 503 | Refused | Reset |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Rebind](benchmarks/results/linux-reload-779cda0a.json) | 59.14 | 258 | 0 | 757 | 1 |
| [Handoff with polling restarted on readiness](benchmarks/results/linux-reload-intermediate.json) | 87.07 | 760 | 786 | 0 | 0 |
| [Handoff preserving polling deadline](benchmarks/results/linux-reload-handoff.json) | 53.67 | 270 | 650 | 0 | 0 |

The last build also checked draining workers every 2 ms instead of 10 ms.
Its wheel SHA-256 was `bc0dec4c9404bdebaefe43dceaae36824e8fca13e3dbe52e62c735437aab01c8`.
The intermediate experiment overlapped other work, including the form trial.
These samples show that downtime was visible to the client. They cannot
establish a speed improvement or imply uninterrupted service.

## Finding a function in one million lines

[Procedure](benchmarks/discovery.md) · [All 1,000 launches](benchmarks/results/linux-discovery-5da79b96.json.gz)

On a shared Fedora workstation (Ryzen AI Max+ 395, 32 logical CPUs,
Linux x86_64, CPython 3.12.16 driver), we alternated the order of two
release binaries over five pairs of runs. Each run started 100 processes
on a warm tmpfs tree of 10,000 files containing 999,998 public functions.
Every process returned the expected shipping description. Each table
entry is the median of five run statistics.

| Native lookup | Wall p50 | Wall p95 | Peak RSS p95 | CPU p50 |
| --- | ---: | ---: | ---: | ---: |
| Retain all descriptions | 596.55 ms | 623.77 ms | 403,964 KiB | 593.03 ms |
| Select matches in parallel | 56.48 ms | 68.14 ms | 18,312 KiB | 465.21 ms |

The change in 5da79b96 parses files on up to twelve threads and keeps
only matching descriptions. CPU time includes all threads. This tests
both changes together. It does not isolate the benefit of either one.
The archive identifies development binaries by executable hash and
includes harness and tree hashes. The machine also ran builds and tests.
The new p95 range of 67.49–73.19 ms clears the 500 ms stretch target
here. Cold storage, a pinned reference host, constrained CPU quotas and
less densely populated Python projects still need measurement.

## Incremental NDJSON delivery

[Procedure](benchmarks/streams.md) · [Five paired trials](benchmarks/results/linux-streams-alpha1.json)

A single CPython 3.12.16 client read loopback responses on a shared Fedora
x86-64 workstation (Ryzen AI Max+ 395). The development wheel includes
the nonblocking send path in af5ff799. The report identifies the actual
installed files and harness by hash. All 20 responses matched byte for
byte, including order. Medians include connection setup and client checks.

| Rows | Generator | First complete row | Full body |
| --- | --- | ---: | ---: |
| 10,000 integers | sync | 0.247 ms | 27.319 ms |
| 10,000 integers | async | 0.845 ms | 27.236 ms |
| 1,000 padded strings | sync | 0.596 ms | 12.301 ms |
| 1,000 padded strings | async | 0.659 ms | 11.837 ms |

There is no simulated application I/O. This checks incremental delivery
and complete draining. It cannot establish capacity under concurrent load.

## What local profiling costs

[Driver and method](benchmarks/profile.md) · [Original counters](benchmarks/results/linux-profile-ab111304.json.gz) · [Added capacity and cancellation counters](benchmarks/results/linux-profile-metrics.json.gz)

Each run paired 12 development and profiling servers on the same shared
Linux workstation. Each server handled 1,024 warm-ups and 5,000 timed JSON
requests. All responses and aggregate counts matched. Warm median latency
rose in six pairs and fell in six in both runs. The median paired change
was −0.186 µs before adding capacity counters and −0.306 µs afterward.
With the additional counters, median paired p95 rose by 5.330 µs and
p99 by 7.700 µs. The earlier run had decreases at both percentiles.
Repeat on an isolated host before drawing a conclusion about tail cost.
These runs include the dev file watcher and exclude any external exporter.

## Sustained shipping comparison

[Method](benchmarks/http.md) · [Raw requests and environment](benchmarks/results/linux-http-e87ea490.json.gz)

On a shared Fedora x86-64 workstation (Ryzen AI Max+ 395, 32 logical CPUs,
CPython 3.12.16), each stack ran five one-worker trials with eight loopback
connections. Each received ten seconds of warm-up and 60 seconds at
1,000 quotes per second followed by a 10,000-quote burst. All 1,200,000
scheduled and burst requests returned the correct quote. All recovery
probes passed. Startup uses 100 fresh processes per stack. The Hug wheel
at e87ea490 predates the PyO3 upgrade and is historical evidence only.

| Server | Median launch to first quote | Median run scheduled p99 | Range of scheduled p99 | Median burst quotes/s |
| --- | ---: | ---: | ---: | ---: |
| Hug 3.0.0a1 | 29.32 ms | 0.371 ms | 0.273–2.856 ms | 16,644 |
| FastAPI 0.168.4 + Uvicorn 0.58.0 | 194.82 ms | 0.851 ms | 0.787–1.591 ms | 4,961 |
| FastAPI 0.168.4 + Granian 2.8.10 | 261.94 ms | 1.226 ms | 0.764–128.871 ms | 4,862 |

Hug missed the 2 ms scheduled p99 target once. During that trial the
client's dispatch delay alone reached 1.622 ms at p99. The two highest
Granian trials had dispatch p99s above 118 ms. Percentiles are independent
and cannot be subtracted. Builds and other tests overlapped this run on
an unpinned host. The large scheduling delays prevent attributing the
observed differences to the servers. Bursts include client overhead.

### Idle development watcher

In a five-second Linux tmpfs sample, the supervisor used 0.4% of one CPU
at 40 imports and 3.2% at 400 imports with 39 KB padding each. That larger
graph still cost 14.88 MiB/s in logical reads for content verification.
See [the watcher experiment](benchmarks/watch.md) for the script, over-limit
behavior and limits of this short measurement.

### Sustained shipping with separate CPU masks

[Raw timings](benchmarks/results/linux-http-a2-pinned.json.gz) use the
[same driver](benchmarks/http.md), client CPUs 1–2 and requested server
CPUs 4–7. The Hug 3.0.0a2 build at 74e96ed2 predates the new page and
inspection changes. All 1,200,000 requests across the three stacks and
all recovery checks passed. Each stack had 100 fresh launches including
the taskset wrapper and five runs at 1,000 requests/s with eight clients.

| Server | Median launch to first quote | Median scheduled p99 | Scheduled p99 range | Median burst quotes/s |
| --- | ---: | ---: | ---: | ---: |
| Hug 3.0.0a2 | 34.29 ms | 0.398 ms | 0.249–0.789 ms | 18,325 |
| FastAPI 0.168.4 + Uvicorn 0.58.0 | 238.48 ms | 0.904 ms | 0.716–1.566 ms | 5,104 |
| FastAPI 0.168.4 + Granian 2.8.10 | 313.07 ms | 1.968 ms | 0.880–158.327 ms | 4,853 |

Hug and Uvicorn each met the 2 ms target in all five trials. Client
dispatch p99 stayed below 0.007 ms on both. Granian trials three and
four had dispatch p99 of 2.295 and 150.546 ms. These include waiting
for an available client slot. The generator and server ran on a shared
workstation with overlapping builds. Affinity reserved no CPU time.
Changes to the Hug build and machine load prevent isolating the effect
of CPU placement. This workload cannot establish general server capacity.

### Profiling with route timing

[Paired samples](benchmarks/results/linux-profile-routing.json.gz) from a
separate run after the sustained test include the routing stage. Ran
`taskset --cpu-list 1-7` with the [profile driver](benchmarks/profile.md)
on the same shared host, without other concurrent project builds. All
120,000 timed responses, 24,576 warm-ups and stage counts passed. Median
latency increased in 10 of 12 pairs. Median paired changes were +0.935 µs
at p50 (+1.74%), +3.205 µs at p95 (+4.07%) and +2.625 µs at p99 (+1.90%).
The driver compares two commands with different file watching behavior.
It measures the observed cost to a user of local profiling, including
routing and reporting. External export costs remain unmeasured.

### Refusing excess work and recovering

[Mixed-load driver and results](benchmarks/overload.md) · [Raw samples](benchmarks/results/linux-overload.json.gz)

With all 16 slots occupied, five one-minute rounds at 100 probes/s
served 10,000 stylesheets and refused 20,000 callback probes. Every
admitted write ran once. No refused write reached application code.
The first successful shipping quote arrived within 0.678–0.959 ms
of releasing each round's held callbacks. Worker resident memory rose
372 KiB from the first to last audit. A longer run is needed to tell
whether it levels off. This is one shared Linux host with I/O waits.

## Bounded admission

[Six paired burst trials](benchmarks/bursts.md) compare immediate refusal
with eight waiting places and a 5 ms deadline. They include full-burst
latency and refusals at two callback durations, plus a separate saturation
audit covering assets, refused writes and recovery.

[Memory retention](benchmarks/retention.md) tracks 30 overload cycles
per worker, with and without a growing application history. Both returned
to 12 file descriptors on every drain. Two further pairs reversed the order and
disconnected half the clients during 60 cycles per worker. The fixture
recorded all 3,840 accepted writes once, including 1,920 without a client
reply. RSS still increased with bounded history. No long-term bound follows. [Local profiling](benchmarks/profile.md) includes a
24-block comparison with optional export and separate CPU sets.

[Sustained saturation](benchmarks/sustained.md) reconciled 72,000 explicit
refusals, 36,000 correct assets and 192 completed writes with the local
profile export. Six one-minute windows per worker left idle RSS 292 KiB
higher with bounded history and 328 KiB higher with growing history.
The [supervisor control](benchmarks/sustained.md#development-supervisor-control)
checks child processes through cooldown. The [SQLite control](benchmarks/sustained.md#file-backed-control)
verified all 96 stored writes after shutdown. Draining 16 writes and
checking the next quote took 1.063–1.266 seconds on local Btrfs.

## Existing applications and editor feedback

The [SQLite board experiment](benchmarks/board.md) includes the corrected
TCP launch and raw samples for five pairs at 200 reads per second.
Discard the earlier inherited-descriptor comparison. This workload reads
twenty posts at a time. It does not measure writes or saturated capacity.

The [editor exercise](benchmarks/editor.md) measures stale, syntactically
broken and repaired unsaved buffers. It verifies hover, completion and
navigation on the same inputs. These timings exclude editor UI work.

## Protected HTML board

[Procedure and all five pairs](benchmarks/board_html.md#full-page-results) · [Raw full-page samples, gzip](benchmarks/results/linux-html-full-530264b7.json.gz)

| Full page at 50 GETs/s | p50 | p95 | p99 | Mean body bytes |
| --- | ---: | ---: | ---: | ---: |
| Hug 3.0.0a2 | 2.340 ms | 2.899 ms | 3.070 ms | 22,481 |
| FastAPI + Uvicorn + Jinja2 | 2.282 ms | 3.339 ms | 3.642 ms | 22,369 |

These are medians of five run percentiles from scheduled send to the last
body byte on a shared Linux workstation. Each server completed 15,000
verified reads without drops. Hug had lower p95 in all five pairs, lower
p99 in four and lower p50 only in the first two pairs.
This measures one fixed load with a local development
worker. Browser rendering, capacity, independent table updates and writes
are outside this result.

[Table refreshes](benchmarks/board_html.md#table-refresh-results) on the
same frozen build used a separate series of five pairs at 50 GETs/s.

| Table fragment | p50 | p95 | p99 | Mean body bytes |
| --- | ---: | ---: | ---: | ---: |
| Hug 3.0.0a2 | 2.187 ms | 2.622 ms | 3.359 ms | 2,902 |
| FastAPI + Uvicorn + Jinja2 | 2.850 ms | 3.427 ms | 3.613 ms | 2,877 |

Both servers completed all 15,000 measured refreshes each. Hug had
lower p95 in all five pairs. These authorized reads predate reader
filters. The comparison excludes browser work and uses a single host.

[Write and confirmation](benchmarks/board_html.md#write-and-confirmation-results)
used the same build and host. One ticket included the POST and its
redirected GET. Each database contained all 15,000 measured writes exactly
once. All five pairs showed lower p95 for Hug. The longest single ticket
including verification was on Hug. At this rate, no writes overlapped.

| Confirmed write at 50 tickets/s | p50 | p95 | p99 | Mean body bytes |
| --- | ---: | ---: | ---: | ---: |
| Hug 3.0.0a2 | 2.108 ms | 3.668 ms | 4.006 ms | 22,270 |
| FastAPI + Uvicorn + Jinja2 | 3.390 ms | 5.714 ms | 6.285 ms | 22,195 |

## Direct Python workers and open editor buffers

The [fixed-rate CPU trial](benchmarks/cpu.md) verified 360,000 measured
requests at 400/s. Median round p99 was 4.380, 3.774 and 3.780 ms across
one, two and four directly addressed workers respectively. The short-call
control verified 72,000 measured requests with higher dispatch jitter.
This trial says little about a proxy distributing traffic or saturation.

The [open-buffer trial](benchmarks/editor_siblings.md) verified diagnostics
and navigation for 900 changes. At 32 dependent forms, rename through
all diagnostics took 1.254 ms at p95. The driver excludes editor rendering.

## Concurrent persistent board writes

In the [overlap experiment](benchmarks/board_overlap.md), all 7,055
dispatched writes were acknowledged and found exactly once on reopening
SQLite. The disk-backed portion missed all three offered rates. Even at
50 scheduled writes/s, 59 of 300 tickets could not be sent by the eight
busy sessions. Never use the memory-backed result as a disk capacity
estimate. Separate queueing, writer locks, transaction exit and connection
close in the next control.

### Waiting for a durable write

[Commit and lock timings](benchmarks/storage_commit.md) separate 2,304
verified writes from the network. [Admission controls](benchmarks/storage_admission.md)
verified 6,443 commits and 469 refusals across 54 runs. A bounded FIFO
reduced the longest eight-client default-journal wait from 3.56 seconds
to 332 milliseconds. With a fixed 120 arrivals per second it refused
223 of 384 submissions in that configuration. Per-call WAL p95 increased
with the queue. Keep defaults unchanged and test draft recovery over HTTP.

The [HTTP follow-up](benchmarks/board_admission.md) confirmed 2,096
writes and 208 refused submissions with both draft fields preserved.
A refusal can still block while rendering the page's table. Evaluate
temporary form feedback without a dependent read before exposing any
framework admission policy.

### SQLite writer coordination decision

The [per-store lock trial](benchmarks/storage_lock.md) shortened bursts
but an unrestricted mutex doubled a blocked caller's timeout. A
[250 ms advisory lock](benchmarks/storage_advisory.md) preserved native
SQLite busy errors. In the [installed mixed HTTP trial](benchmarks/storage_http.md),
the median 16-write drain improved from 1,047 to 507 ms while read p95
rose from 19 to 230 ms. **Keep direct SQLite writes and the existing
callback pool.** This workload gives no reason to add a writer queue.
Leave retry and durability decisions explicit in the application. Never
automatically replay a write after an uncertain outcome.
