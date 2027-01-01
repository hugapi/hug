# When every callback slot is busy

Can a client fetch a stylesheet while Python is busy? Does a refused
write ever run? How soon can another client get a correct result after
the slow work ends? The [driver](overload.py) answers these questions
for one installed Hug development worker on loopback.

## Reproduce

Use POSIX, Python 3.11 or newer, and a directory containing one matching
release wheel. The driver needs Hug and the standard library. Run from
the repository root so the companion benchmark files are available.

```sh
python3.12 -m venv /tmp/hug-overload
/tmp/hug-overload/bin/python -m pip install --no-index wheelhouse/hug*-3*.whl
/tmp/hug-overload/bin/python -I benchmarks/overload.py --rounds 1 --warmup 1 --seconds 1 --recovery 1 > smoke.json
/tmp/hug-overload/bin/python -I benchmarks/overload.py > overload.json
gzip -n -c overload.json > overload.json.gz
```

The default run takes about 5 minutes and 20 seconds. It launches
`hug dev app.py` once in a temporary project, with profiling off. One
worker serves all five rounds so retained memory carries over. The
driver checks the installed package, binary, extension, driver, helpers
and generated application hashes before and after the run. Wheel identity
comes from installation metadata when available.

## Workload

The client schedules 100 requests per second by default. Change
`--rate` to vary the combined rate across routes. The 16 slow writes
and audit reads are separate from this scheduled traffic.

1. **Warm up.** Alternate a typed shipping quote and a CSS asset for
   10 seconds. Expect JSON `45.0` for
   `GET /quote?weight=10&international=true` and exactly
   `body { color: navy }` for `GET /assets/site.css`. Check status, media
   type and body.
2. **Fill the worker.** Submit 16 `POST /write` requests with distinct
   nonnegative tickets. Each synchronous handler acknowledges entry
   over a separate loopback socket and waits for a release byte with a
   180-second safety timeout. The client waits for all acknowledgments.
   These callbacks occupy slots while yielding the GIL during I/O.
3. **Hold for 60 seconds.** Cycle through quote, asset and additional
   write requests. Each additional write has a unique negative ticket
   and would commit immediately if admitted. Expect both Python routes
   to return 503 with a JSON error saying the call did not start. The
   asset should still return 200 with the same CSS. Finish collecting
   all scheduled outcomes before releasing any callback.
4. **Release and measure recovery.** Start the recovery timer immediately
   before sending the first release byte. After sending all 16, alternate
   quotes and assets for two seconds. Record the first correct quote
   completion relative to release, including time to signal all handlers.
   Every scheduled recovery request should succeed. Any initial 503 stays
   in the results and counts as an error even if later requests succeed.
5. **Audit.** Check the response for every held ticket. Verify the worker
   identity and the complete sorted lists of started and committed tickets
   since startup. Both must contain each held ticket exactly once, with
   no additional writes. Repeat steps 2–5 four more times.

No request is retried. Each uses a fresh HTTP/1.1 connection. The writes
are in-memory audit entries, with no persistence or external side effects.
The first successful quote measures visible service returning. The audit
and next round's admission of all 16 handlers check further progress.

## Read the output

- `warmup` and each round's `overload` and `recovery` include the offered
  count, per-route outcomes and individual samples in schedule order.
  Each row contains the route, outcome, dispatch lag in nanoseconds and
  elapsed nanoseconds from the intended send time through the last byte
  or failure. Both times use `perf_counter_ns`. They include scheduling
  delays. Elapsed time also includes connection setup.
- A phase with 6,000 offered probes, 4,000 refusals and 2,000 correct
  assets has zero unexpected errors. Only one third of its scheduled
  requests produced the requested result. Keep all 6,000 in the denominator.
  The `latency_ns` figures cover the expected outcome per route and
  phase. During overload that measures **time to refusal** for Python.
  Percentiles use nearest rank with at least 2, 20 and 100 observations
  for p50, p95 and p99 respectively.
- Up to eight client threads dispatch scheduled probes. If all are busy,
  `client_drop` records the missed request with null timings. A socket
  operation times out after three seconds. Check both dispatch lag and
  client drops before interpreting any timing. The driver exits nonzero
  for unexpected outcomes or an audit mismatch. Broken setup, gate,
  held-response and audit transport checks abort the run.
- On Linux, `worker_kib` samples the application worker's resident
  memory (`VmRSS`) and process high water mark (`VmHWM`) via procfs at
  the start of each scheduled second. `after_kib` follows the audit.
  Missing measurements are null. These approximate counters exclude
  the supervisor and load generator. The fixture retains two small
  ticket lists for auditing.

The experiment deliberately fills a known number of slots. It does
not estimate sustainable throughput, isolate CPU costs or establish a
memory bound. The client shares the worker's host, and OS scheduling
and connection setup affect the measurements. Compare equivalent
applications and sweep offered rates independently before drawing
capacity or server comparisons. See the [HTTP comparison](http.md)
for a separate shipping workload.

## Shared workstation sample

Linux x86-64, AMD Ryzen AI Max+ 395, CPython 3.12.16, Hug 3.0.0a2,
protocol 8. One worker, default settings, shared CPU with the load
generator and other development work. The wheel SHA-256 was
`53f6dbe27d2c47d1782c12a90f4e0a4f10efad2ae01b77f4668441a294a9e0e5`.

Of 30,000 probes during saturation, 10,000 returned the expected CSS
and 20,000 returned verified refusals, equally split between GET and
POST. No scheduled probe was dropped. All 80 held writes started and
committed exactly once. The audit found no other writes. All 1,000
warm-up probes and 1,000 recovery probes succeeded.

| Round | Quote refusal p99 (ms) | Write refusal p99 (ms) | CSS p99 (ms) | First correct quote after release (ms) | Worker RSS after audit (KiB) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0.972 | 0.915 | 1.037 | 0.848 | 18,848 |
| 2 | 1.183 | 1.256 | 1.322 | 0.703 | 19,040 |
| 3 | 0.942 | 1.035 | 1.039 | 0.678 | 19,100 |
| 4 | 0.848 | 1.022 | 0.957 | 0.959 | 19,176 |
| 5 | 1.551 | 1.464 | 1.612 | 0.830 | 19,220 |

Each p99 covers 2,000 observations per route in that round. The slowest
refusal took 40.096 ms. The longest client dispatch delay was 30.139 ms.
Both occurred in round four. The final warm-up RSS sample was 17,492 KiB.
Resident memory continued to rise across the five rounds, by 372 KiB
between the first and last audit. Investigating retention would require
a longer run and separating fixture allocations from worker allocations.
