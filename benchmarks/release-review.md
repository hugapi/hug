# Performance review of 4aed4f11

**Keep the local startup results. Hold release-wide speed and capacity
claims.** This [HOPE 315](https://github.com/hugapi/HOPE/blob/74fd4541ac1914c38a2d1edd415e8ce2ed7aad39/all/HOPE-315--Performance.md)
review found all nine local stretch targets met on one shared Linux
workstation. Every edit also produced at least one unavailable response.
The sustained tests covered one fixed rate on one worker. Repeat on a
dedicated host before making release claims.

[Ordered samples, environment and driver hashes](results/linux-release-review-4aed4f11.json.gz)
cover the CPython 3.12.16 installation of the Linux x86-64 release-mode
wheel from `4aed4f11`, SHA-256
`dab3b2340252ab6314d5edea8bc4e7ed1491c2caeedee21087a6eef339c33544`.
These measurements precede any later reload changes.

## How soon can someone use a tool?

The [new trial](empty_project.py) starts in an empty directory. It creates
a fresh `.venv`, installs the wheel without an index or compiler, copies the
[three-line Python function](../examples/shipping/file.py) and runs
`hug ui --no-open calculate_shipping` by name. A real loopback client
checks the form fields and uses the returned session cookie and CSRF token
to submit 10 kg internationally. All 100 launches returned the expected
HTML result of 45.0. No submission was retried.

| Measured interval, ms | p50 | p95 | p99 |
| --- | ---: | ---: | ---: |
| Create environment without pip | 0.66 | 0.82 | 0.88 |
| Install wheel using the driver's pip | 359.64 | 445.10 | 451.51 |
| Copy function | 0.25 | 0.38 | 0.40 |
| Launch through checked form | 26.24 | 32.26 | 32.57 |
| Same launch through checked answer | 26.61 | 32.79 | 33.15 |
| Empty directory through checked answer | 388.34 | 477.74 | 486.61 |

The median share of elapsed time spent installing was 92.9%. The last
three rows overlap. Each total comes from a single monotonic interval.
A local interpreter, external pip 26.1.2 and the exact wheel were already
available. The harness uses pip's `--python` option with a new unseeded
environment. It omits interpreter installation, network downloads, browser
launch and the time to write or understand the code. The
[matched packaging trials](../packaging/install-cost.md) used different
wheels and pip resolution flags. Keep those timings separate.

## Installed commands and the next change

Each row uses 100 fresh launches or 100 atomic saves. The
[startup harness](startup.py) runs in a prepared environment. It polls
for a URL every 10 ms, while the empty-project harness polls every 1 ms.
The [million-line case](discovery.md) uses a separate generated tree with
a namesake and import-free correctness probe before timing. Nearest-rank
percentiles include process creation and exit for one-shot commands.

| Task, ms | p50 | p95 | p99 | HOPE p95 target |
| --- | ---: | ---: | ---: | ---: |
| Native help | 0.96 | 1.48 | 1.65 | 5 |
| Inspect in 100 files of 100 lines | 2.68 | 3.34 | 3.65 | 25 |
| Inspect in 10,000 files of 100 lines | 182.65 | 188.07 | 190.21 | 500 |
| CLI result | 30.66 | 33.91 | 34.96 | 75 |
| Launch through first form | 31.49 | 32.04 | 32.10 | 150 |
| Same launch through correct POST | 31.93 | 32.73 | 32.78 | 200 |
| Atomic edit through first new answer | 48.30 | 54.50 | 58.77 | 250 |

For [reload](reload.md), the harness preserved mtime and alternated two
observable defaults. The first reply proving the new default ended each
trial. Between attempts it waited 5 ms. Across all saves it observed 278
previous answers, 643 HTTP 503s, zero refused connections, zero resets,
zero unexpected results and 100 correct new answers. This measures gaps
under frequent polling. It cannot estimate the fraction of real users
who would hit a gap. Only this side-effect-free calculation was safe to
probe repeatedly.

[Keyboard checks](keyboard.md) used Playwright 1.66.1 and one running
headless Chromium 161.0.8219.4 with JavaScript disabled. A fresh browser
context preceded every launch. Over 100 launches the cumulative p95 was
66.53 ms through visible form, 68.32 ms through focused Weight after Tab,
70.62 ms through entered weight and 114.12 ms through the visible answer.
These checks include automation overhead. The [owner walkthrough](../research/usability/owner.md)
is still needed for unaided task time and review effort.

## Can one worker serve 1,000 quotes per second?

[JSON samples](results/linux-release-json-4aed4f11.json.gz) and
[HTML samples](results/linux-release-form-4aed4f11.json.gz) use the same
wheel and unmodified shipping function as the launch tests. The
[driver](warm_release.py) starts one fresh worker per trial. It alternates
JSON first on odd pairs with HTML first on even pairs. Each worker warms
for 10 seconds at the target rate before a 60-second measurement at the
same rate. A separate domestic request checks the answer after each trial.

The [scheduler](http.py) assigns one ticket every millisecond to eight
client tasks using HTTP/1.1 keep-alive, identity encoding, loopback and
three-second timeouts. Each sample records nanoseconds from scheduled
time to dispatch, nanoseconds from dispatch through body validation,
and outcome. An unsent ticket is null and counted as dropped. Timing
percentiles below include dispatch delays on successful calls. Throughput
divides verified successes by actual elapsed seconds, including any
overrun. No submission is retried.

- JSON posts to `/calculate-shipping` with weight 10 and international
  true. Every check requires HTTP 200, JSON and the number 45.
- HTML submits the [form](form.py) with the real session, CSRF token and
  Origin. Each worker first rejects a missing token and returns 12.5 on
  a domestic submission. The timed checks require HTTP 200, HTML and
  one rendered result of 45.0. One session per run leaves independent
  users, browser layout and network variation unmeasured.

| Run | Correct | p50 ms | p95 ms | p99 ms | Dispatch p99 ms | Correct/s | CPU µs/success | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| json 1 | 60,000 | 0.100 | 0.177 | 0.275 | 0.0042 | 999.995 | 30.00 | 17.23 |
| json 2 | 60,000 | 0.098 | 0.169 | 0.218 | 0.0045 | 999.996 | 25.50 | 17.23 |
| json 3 | 60,000 | 0.101 | 0.182 | 0.254 | 0.0046 | 999.996 | 29.17 | 17.01 |
| json 4 | 60,000 | 0.097 | 0.151 | 0.204 | 0.0041 | 999.996 | 24.50 | 17.04 |
| json 5 | 60,000 | 0.088 | 0.127 | 0.162 | 0.0035 | 999.996 | 20.50 | 16.95 |
| form 1 | 60,000 | 0.117 | 0.194 | 0.270 | 0.0040 | 999.994 | 31.50 | 17.25 |
| form 2 | 60,000 | 0.122 | 0.226 | 0.312 | 0.0048 | 999.995 | 34.00 | 17.09 |
| form 3 | 60,000 | 0.116 | 0.190 | 0.252 | 0.0041 | 999.996 | 30.67 | 16.97 |
| form 4 | 60,000 | 0.109 | 0.162 | 0.234 | 0.0039 | 999.996 | 24.83 | 17.04 |
| form 5 | 60,000 | 0.109 | 0.161 | 0.203 | 0.0035 | 999.996 | 25.50 | 17.01 |

All 600,000 measured quotes, 100,000 warmup quotes and ten recovery
checks returned the expected answer. No scheduled work was dropped.
Median trial p99 was **0.218 ms** for JSON (range 0.162–0.275, target ≤2)
and **0.252 ms** for HTML (range 0.203–0.312, target ≤5). The largest trial
dispatch p99 was 4.8 µs. Host one-minute load averages at the start of
the trials ranged from 3.7 to 9.8.

The generator used logical CPUs 4 and 20 and the worker used 5 and 21.
Each pair shares one physical core. The harness checked every visible
worker thread's CPU mask and the absence of child processes before and
after load. Linux `VmHWM` gives the worker's approximate high-water RSS
through the final check. CPU is worker user plus system time during the
measured minute per successful quote. The asynchronous client and server
still share machine resources. The warm trials ran separately from the
launch trials. Neither the offered load nor one-session reuse establishes
the highest sustainable rate.

### Repeat the sustained measurements

Use a clean environment with the frozen Hug wheel, aiohttp 3.14.5 and
psutil 7.2.2. The archives contain the full versions and driver hashes.
Use different, available CPU sets for the generator and worker. The driver
requires a new output directory. Each compressed file contains one round
of one interface. The archived files group those JSON objects by interface
in round order.

```sh
taskset -c 4,20 python -IB benchmarks/warm_release.py warm-results --worker-cpus 5 21
python -IB -m unittest discover -s benchmarks -p test_warm_release.py
```


## Release decision and remaining work

1. Repeat [JSON](http.md) and [form](form.md) at 1,000 submissions/s
   on a dedicated host before measuring higher rates. The prior [HTTP comparison](../BENCHMARKS.md#sustained-shipping-with-separate-cpu-masks)
   and [form runs](../BENCHMARKS.md#sustained-form-submissions-at-779cda0a)
   used older builds. A passing fixed point cannot establish maximum
   capacity. Warm for 10 seconds, measure for 60 and step up until p99
   exceeds 2 ms for JSON or 5 ms for HTML. Narrow the interval. Keep
   dispatch delay, failures and unsent work in the record. A Granian run
   with client dispatch p99 of 150.546 ms cannot support a server-speed
   conclusion.
2. Compare only matched interfaces and versions in five or more alternating
   trials. Keep [Typer and script controls](README.md), [CPU cases](cpu.md),
   [SQLite writes](board_overlap.md) and [overload recovery](sustained.md)
   distinct. The [10 ms burst](bursts.py) sleeps in a synchronous callback.
   It leaves the async wait plus unrelated cheap calls unmeasured.
   The [stream trial](streams.md) uses fast readers. Measure memory under
   slow readers and disconnects. Include peak process-tree memory and CPU
   time per correct reply alongside the latency budget.
3. Use a dedicated reference runner and a fixed client budget. Require a
   repeatable change beyond measured noise before investigating a slowdown
   over 5%. This checkout used a different CPU set and filesystem from the
   historical discovery trial. A comparison of those percentiles cannot
   isolate a regression. Preserve comparable hardware, workload and raw
   samples for future releases.

## Repeat on Linux

Use a trusted wheel in `wheelhouse` and an existing Python driver with pip.
The first run uses only that driver. Prepare a separate environment with
only the frozen Hug wheel for startup, reload and discovery. Add Playwright
and its local Chromium build in a second copy for keyboard testing.
Run the following from this checkout with no competing applications where
possible. Adapt the CPU set to the host.

```sh
mkdir -p target/review-tmp
export TMPDIR="$PWD/target/review-tmp"
taskset -c 4,5,20,21 python -IB benchmarks/empty_project.py wheelhouse/hug-*.whl --samples 100 > empty-project.json
taskset -c 4,5,20,21 clean/bin/python -IB benchmarks/startup.py --samples 100 > startup.json
taskset -c 4,5,20,21 clean/bin/python -IB benchmarks/reload.py --samples 100 --poll-ms 5 > reload.json
taskset -c 4,5,20,21 clean/bin/python -IB benchmarks/discovery.py --files 10000 --samples 100 > discovery.json
taskset -c 4,5,20,21 browser/bin/python -IB benchmarks/keyboard.py --samples 100 > keyboard.json
python -IB -m unittest discover -s benchmarks -p test_empty_project.py
```

The archive stores each JSON report under its filename stem. The
workstation used an AMD Ryzen AI Max+ 395, glibc 2.44, Btrfs temporary
storage and four logical CPUs shared with other work. Cgroup v2 reported
no direct CPU or memory cap. Tests used warm filesystem conditions,
one worker at a time within the trial, loopback HTTP, no profiler and
no persistent discovery index. Other tests ran concurrently elsewhere
on the host. Cold storage and platform variation remain unmeasured.
