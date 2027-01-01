# Cost of local request profiling

How much does a caller wait for a warm JSON response with the
[local recorder](../docs/profile.md) enabled? This experiment compares
`hug dev app.py` and `hug profile app.py` on a shared machine. Both serve the
same registered Python shipping function on loopback.

## Reproduce

Use a POSIX machine and an isolated environment containing one release
wheel. The [driver](profile.py) needs only Hug and the Python standard
library. These commands assume one matching wheel in `wheelhouse`.

```sh
python3.12 -m venv /tmp/hug-profile
/tmp/hug-profile/bin/python -m pip install --no-index wheelhouse/hug*-3*.whl
/tmp/hug-profile/bin/python -I benchmarks/profile.py --pairs 2 --warmup 10 --samples 20 > smoke.json
/tmp/hug-profile/bin/python -I benchmarks/profile.py > profile.json
gzip -n -c profile.json > profile.json.gz
```

The default run launches 12 pairs of fresh processes. Odd pairs start with
`dev`, even pairs with `profile`. One server runs at a time. Each gets
1,024 warm-up requests followed by 5,000 timed requests on the same open
HTTP/1.1 connection. The client alternates international package weights of
10 and 20, expecting the exact JSON bodies `45.0` and `90.0`.

Each sample spans `HTTPConnection.request` through the last response byte,
measured with `perf_counter_ns`. Process startup, connection setup, warm-up
and result comparisons fall outside the timer. Every response must have status
200, the expected JSON content type and body, and the original socket.
A failure aborts the run. The client never retries a request.

Both commands send stderr directly to a temporary file. After closing the
connection the driver sends SIGINT, waits for graceful shutdown and reads
the complete file. The driver checks that profiling was off for `dev`.
For `profile` it checks every power-of-two report and the final count,
including zero refusals and matching totals for admission, binding,
callback and serialization. Counters include warm-up. The server's last
1,024 observations are separate from the full timed client sample.

## Shared workstation sample at ab111304

On Linux x86-64, AMD Ryzen AI Max+ 395, CPython 3.12.16 and Hug 3.0.0a1
(protocol 6), all 120,000 timed responses and 24,576 warm-ups passed.
Each profiled worker emitted 14 request reports ending at 6,024 requests.
The wheel's SHA-256 was
`226d2f41fd36b22afa8021a607ac09e7e4e6ae417781481e167f6aca04af65a1`.

| Client percentile | Dev median (µs) | Profile median (µs) | Median paired change (µs) | Median paired change (%) | Profile slower |
| --- | ---: | ---: | ---: | ---: | ---: |
| p50 | 59.674 | 60.469 | −0.186 | −0.28 | 6 of 12 |
| p95 | 105.688 | 103.038 | −3.075 | −2.88 | 4 of 12 |
| p99 | 164.441 | 158.537 | −5.455 | −3.41 | 4 of 12 |

Compute nearest-rank percentiles separately within each run. For each
pair subtract the dev percentile from the profile percentile, then take
the median of these differences. For percentages divide each difference
by its paired dev value before taking the median. The two standalone
columns summarize each command separately, so subtracting them can give
a different sign.

The paired p50 change ranged from −4.921 to +4.659 µs. Six pairs went
each way. **This run could not distinguish a consistent profiling cost
from variation between runs.** The negative differences do not demonstrate
a speedup. The client shares a host with the worker and ongoing development.
CPU placement and frequency were uncontrolled. The dev supervisor watches
the file while profile runs a fixed worker. This comparison includes that
difference, Python client overhead and local transport. It cannot isolate
recorder CPU time, quantify saturated throughput, predict a slow terminal's
impact or measure external export costs.

The JSON includes the ordered client samples, request reports, starting
load averages and SHA-256 digests of the driver, generated app, CLI,
extension and installed package files excluding bytecode caches. The
package manifest digest covers the sorted JSON mapping of paths to hashes.
The driver checks these fingerprints again after measurement. Wheel
identity comes from installation metadata when available.

## Local JSONL export

Run the three modes with separate Linux CPU sets. Choose available
cores for this host. The recorded runs used the following command.

```sh
taskset -c 4 python -I benchmarks/profile.py --worker-cpus 6,7 --export --pairs 24
```

Each block uses a fresh server for development, local profiling and
profiling with export. Rotate through all six orders four times. Each
run checks 1,024 warmups and 5,000 timed quotes. Validate exported
snapshot counts against the local reports after graceful shutdown.
All 433,728 requests passed on the Linux protocol 12 development wheel.
See [raw results](results/linux-profile-export.json.gz) for hashes,
environment, load, order, stderr reports and individual timings.

| Median within-block difference | p50 | p95 | p99 |
| --- | ---: | ---: | ---: |
| Local minus dev | +2.675 µs | +4.121 µs | −11.575 µs |
| Export minus local | +1.095 µs | −0.960 µs | −21.855 µs |

The host was shared with ongoing development. Export p50 was higher
in 13 of 24 blocks. The negative tails give no basis for a speedup
claim. Export sorts and writes snapshots at powers of two, so most
requests incur no export work. The test does not measure a slow disk
or isolate reporting requests. Repeat with release artifacts.

## Component form and table on protocol 26

**This trial could not resolve a consistent latency cost.** Local profiling
was slower than development at p50 in six of twelve blocks. Export was
slower than local profiling in six. The paired p50 differences ranged
from −70.64 to +40.95 µs and −48.98 to +49.00 µs respectively. Negative
differences here do not establish a speedup.

One timed sample starts before submitting a shipping form, includes
checking the 303 redirect, and ends after reading the last byte of its
receipt. The receipt GET renders a fresh one-row rates table. The client
alternates weights and requires the matching 45.0 or 90.0 and the 4.5
international rate. The first GET obtains a cookie and form token
outside the timer. Each worker uses one HTTP/1.1 connection throughout.

| Percentile | Dev µs | Local µs | Export µs | Local − dev µs | Export − local µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| p50 | 230.09 | 219.19 | 219.18 | −0.73 | −0.73 |
| p95 | 342.71 | 341.82 | 354.54 | −9.37 | −10.62 |
| p99 | 455.63 | 430.74 | 454.06 | −18.01 | −0.37 |

The first three columns give medians of per-run nearest-rank percentiles.
The last two give medians of differences calculated **within each block**.
All six run orders occurred twice. The 36 workers completed 72,000 timed
submissions, 9,216 warm-ups and 36 initial GETs, totaling 162,468 HTTP
requests. Each profiled worker counted 2,256 POSTs with one
`form_binding` and `form_success` each and 2,257 GETs with one
`table_read`, `render` and `document` each. The driver checked all
power-of-two and final reports, matching exported stage counts to stderr
before deleting the temporary JSONL files.

The same isolated Linux x86-64 release-mode wheel served every mode
(Hug 3.0.0a2, SHA-256
`25847c6ff4292d8b300383a90578376ae96833bdadc20735697cd0e0a07de54e`).
The shared Ryzen AI Max+ 395 ran CPython 3.12.16. The client and server
each had both SMT siblings of one physical core. Block-start one-minute
load averages ranged from 4.46 to 5.90. This serial test includes the
development supervisor difference described above, local transport and
the Python client. It cannot isolate the new counters' incremental cost,
rule out overhead under saturation or predict slow export storage.
Only six timed submissions per profiled run cross a reporting threshold
(GET and POST counts 512, 1,024 and 2,048). With 2,000 samples, even
p99 can miss all six pauses.

```sh
taskset -c 4,20 python -IB benchmarks/profile.py --component --worker-cpus 5,21 \
    --export --pairs 12 --warmup 256 --samples 2000 > component.json
python -IB benchmarks/profile_check.py
```

The second command checks the [archived observations](results/linux-profile-component-25847c6f.json.gz)
offline with the standard library. It verifies run order and stage
counts and recomputes the latency differences from individual samples.
Verifying receipt contents and JSONL output requires a live run.

## Same page without a development watcher

The [second component trial](results/linux-profile-fixed-25847c6f.json.gz)
uses `hug ui --web --no-open app.py` as the unprofiled control. The browser
launcher requires a root page, so **all three modes** serve the same single
`@hug.page("/")` here. Both launch paths pass the same registration to
`_native.dev` without a watcher or browser launch. A separate preflight
compared the first GET and a 10 kg international receipt across modes.
After removing the varying CSRF token and CSP nonces, the HTML matched
byte for byte.

```sh
taskset -c 4,20 python -IB benchmarks/profile.py --component --fixed \
    --worker-cpus 5,21 --export --pairs 12 --warmup 256 --samples 2000 > fixed.json
python -IB benchmarks/profile_check.py
```

The second command checks both archived trials. The original development
comparison used the driver at `605a6ea0`. The new trial used the same
`25847c6f` wheel, hardware, CPU sets, sample counts and balanced command
orders. All 162,468 requests passed. Block-start one-minute load averages
ranged from 5.93 to 6.02. Compare modes **within each trial**. Both the
route and workstation conditions changed between trials, so subtracting
the two control columns would not measure watcher overhead.

| Per-run metric | Web µs | Local µs | Export µs | Local − web µs | Export − local µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| p50 | 174.331 | 173.316 | 181.206 | +6.425 | +0.356 |
| p95 | 240.485 | 238.485 | 252.534 | +4.375 | +11.655 |
| p99 | 297.933 | 292.939 | 316.213 | +0.410 | +23.984 |
| Median at reporting positions | 173.576 | 229.310 | 285.169 | +55.412 | +55.116 |

The first three columns summarize each mode separately. The last two
take the median of the twelve within-block differences. Local p50 was
higher than web in 10 blocks (range −13.97 to +16.41 µs). Export p50
was higher than local in six (−12.25 to +32.25 µs).

The initial GET puts GET one request ahead of POST. With 256 warm-ups,
the requests that cross 512, 1,024 and 2,048 fall at timed submissions
255, 256, 767, 768, 1,791 and 1,792, counting from one. The last row
uses the median at those six positions per worker, including the same
positions in the control. Both paired changes were positive in all
twelve blocks. Only 0.3% of submissions trigger a report, so an overall
p99 can miss those pauses. The server records its total before preparing
the report. Client latency includes report preparation and the response
journey, while a separate thread writes the queued JSONL snapshot.
These six adjacent-pair observations per worker cannot isolate a cost
per snapshot or measure disk completion.
