# Does page-local JSON decoding change protected board latency?

The [storage trial](store_decode.md) saved about 22 µs on a 20-row SQLite read
with CPython 3.12. We tested whether a user making an authenticated HTML request
would see a comparable change at the HTTP boundary.

**Keep the storage improvement without promising faster HTTP responses.**
Both builds passed the authorization and restart checks. All 3,000 measured
reads and 600 warmup reads passed. The databases, normalized pages and
fragments matched. Median latency fell in five pairs, but the size of the
change depended on the pair and the slower responses showed no clear benefit.

| Scheduled arrival to full body | Before (ms) | After (ms) | Paired change (µs) | Range of changes (µs) | Faster pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| p50 | 1.304 | 1.244 | −26 | −97 to +4 | 5/6 |
| p95 | 2.165 | 2.205 | +31 | −207 to +192 | 3/6 |
| p99 | 2.566 | 2.564 | +79 | −326 to +467 | 2/6 |

Before and after show medians of six run percentiles per build. Paired change
is the median of the six within-pair differences, calculated before rounding.
Only three responses per run are at or above the p99 rank. Client scheduling
also contributed about 1 ms at its own p95. As a sensitivity check, subtracting
each ticket's dispatch delay before recomputing the p50 yielded a paired
change of −24 µs, faster in only three pairs. This still includes loopback
and client work. Baseline p50 fell from 1.527 to 1.190 ms between the first
and last runs, much more than the typical paired difference.

## Method

[The driver](store_http.py) runs two independently installed wheels against
the [protected board harness](board_html.md). Both have the same Python worker
extension. Only `hug/store.py`, the launcher and wheel RECORD differ. Intervening
Rust changes include docs and static inspection, so this compares complete
builds. Both use `hug dev` and include its watcher.

| Build | Wheel SHA-256 |
| --- | --- |
| 70157f9e | `910554c0791b786bc174dcb5aaf59ddfccee082511a89a6a8dceccc4ea10291d` |
| desktop70 with 217a944d | `2f7fb237922eb9edbf8ff67f780e7641af6939191a9ab6e2a64e4d6a2b2cb113` |

On the first run of each build, preflight uses a separate database to check
pagination, two sessions, anonymous and revoked access, a foreign origin, stale
submissions, validation, a successful write and restart. Each timed run starts
a fresh server and a fresh 203-post database. We check byte-identical database
seeds and compare all 11 documents and 11 table fragments, including CSP and
cookie presence. We mask the form token and the corresponding per-document
style and script nonce after checking the nonce against the policy. No credentials
or response text are stored.

Six pairs reverse order on each pair. A single client on CPUs 4 and 20 uses
four session slots across two accounts against loopback on CPUs 5 and 21.
Each run schedules 50 GETs/s for one second of warmup and five measured seconds,
cycling through ten full 20-post pages and a three-post final page. Time runs
from scheduled arrival through reading the full body, including client delay.
After each read the client checks the status, content, session and expected
rows. A missed ticket or verification failure aborts the run. The database
must stay unchanged. This shared Linux host had no machine-wide isolation.
The short, low-load runs cannot establish capacity or browser rendering time.

## Reproduction

Use two CPython 3.12.16 environments with aiohttp 3.14.5 and psutil 7.2.2.
Install the corresponding Hug wheel offline in each, then run on Linux with
the indicated CPU affinity available. Add `--smoke` for one short pair.

```sh
taskset -c 4,20 python3 -IB benchmarks/store_http.py before after report.json.gz
python3 -IB -m unittest discover -s benchmarks -p test_store_http.py
```

[Raw timings](results/linux-store-http-desktop70.json.gz) include each
ticket's dispatch delay and time through verification in nanoseconds under
`samples`, with scheduled-to-body nanoseconds and bytes in `body_samples`.
The offline test checks trial order, complete delivery, timing boundaries,
and nearest-rank percentiles from the archived observations.
