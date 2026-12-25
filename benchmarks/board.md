# Paginated SQLite reads on the message board

How quickly can a client get the next 20 public posts from the same board?
This covers the paginated SQLite **read** case in HOPE 315. It compares
JSON delivery through Hug and FastAPI on Uvicorn. Both servers call
`recent_posts` from [the board example](../examples/board/board.py)
and use the same Hug SQLite collection. Page rendering, polling,
authenticated access and concurrent writes are outside this measurement.

## Reproduce on Linux

Use a fresh Python 3.12 environment, a release wheel and the
[pinned HTTP comparison dependencies](http.md#reproduce-on-linux).
Run from the repository root. The first command checks the responses
without collecting performance numbers. The second also tests the
response checker against intentionally incorrect results.

```sh
python -IB benchmarks/board.py --check-only > board-check.json
HUG_TEST_BOARD_BENCHMARK=1 python -IB -m unittest discover -s tests -p test_board_benchmark.py
```

On an idle host, run five alternating pairs at a fixed offered rate.

```sh
python -IB benchmarks/board.py --rate 200 > board-200.json
```

Each pair takes a little over 140 seconds. Repeat at different rates,
keeping the same hardware, CPU limits and worker settings. If the machine
has enough cores, pin the client with `taskset` and pass non-overlapping
Linux CPU IDs after `--server-cpus`. Record your checkout revision and
wheel digest with the reports. A one-second smoke run can check the
driver with `--repeat 2 --warmup 1 --seconds 1 --rate 55 --connections 3`.
Use full runs for comparisons.

## What counts as correct

The driver copies the example to a disposable directory. It seeds an empty
SQLite database once through `posts.add` with 203 synthetic records. Each
has a private email, distinct UTC timestamp and multiline Unicode text.
An independent calculation uses consecutive insertion IDs to predict
newest-first pages, exact field values and every continuation.

Each server must reject `GET /posts?limit=bad` with one JSON field error.
Hug must return 400 with `invalid_integer` for `limit`. FastAPI must return
422 with `int_parsing` at `["query", "limit"]`. The probe checks the error
location and code. It does not instrument handler calls. Both servers
must also return the expected row and continuation for `?limit=1` and pass
a full 11-page walk before measurement. The default fetch returns IDs 203 through
184. The next query uses `?cursor=184`. The last uses `?cursor=4` and must
return three rows and a null continuation. IDs describe insertion order
and stay out of the row objects.

During warmup and measurement the client cycles through those 11 requests
in scheduled ticket order. Cursors are known in advance so concurrent requests
do not depend on earlier responses. Every success requires HTTP 200,
JSON content type, exactly `items` and `next_cursor`, and only `text` and
`created` in each item. The checker accepts both `Z` and `+00:00` for UTC.
Extra fields, wrong order, leaked fixture email, changed text, wrong
timestamps and stale cursors count as failures. The database digest
must match after every server exits.

## Read the measurements

`page_bytes` lists the 11 preflight body lengths in page order, excluding
the separate limit probe. Timestamps ending in `Z` use five fewer bytes
per row than those ending in `+00:00`. Compare actual sizes even when the
decoded rows agree. All sizes count bytes returned by the client's body
reader, excluding headers and transport overhead.

For each phase, match the two arrays by zero-based ticket index. Ticket
`i` requests page `(i % 11) + 1`.

| Report field | Meaning |
| --- | --- |
| `samples[i]` | Dispatch delay in ns, dispatch through verification in ns, outcome. A dropped ticket is null. |
| `body_samples[i]` | Scheduled time through the completed body read in ns, then body length in bytes. Null if no complete response was recorded. Even an invalid response can have a body sample. |
| `body_total` | Percentiles in ms through the completed body read, including dispatch delay. |
| `total` | Percentiles in ms through verification, including dispatch delay. |
| `successful_body_bytes` | Sum of body lengths across verified successes in the phase. |

Only successes contribute to percentiles. Both clocks include client
scheduling and contention. Checking a previous response can delay the
next request even when its own verification is excluded. To estimate
time spent after reading the body, subtract within each matched sample
before computing percentiles.

## Work and limits

- `hug dev app.py` runs one Python worker and a reload supervisor.
  The FastAPI adapter runs one Uvicorn worker with asyncio and httptools.
  Each registers the same synchronous Python function at `GET /posts`.
  Both exercise ordinary query conversion, a SQLite connection per read,
  schema checks, keyset pagination, record decoding and JSON serialization.
  Hug projects public fields automatically. FastAPI uses a Pydantic
  response model that lists the same fields. This is a public read.
  The invalid limit probe checks one rejection, without establishing
  identical behavior for every malformed query.
- Both use HTTP/1.1 on loopback, identity encoding, keep-alive, a three-second
  client timeout and eight client slots by default. Each candidate starts
  fresh for each pair. Startup and seeding are excluded. Filesystem caches
  are warm and the small database can fit in memory. CPU and RSS include
  the entire serving process tree, including Hug's watcher. Uvicorn runs
  without a watcher. Thread pools and serialization differ. Results
  describe these server configurations with the same storage layer.
- Each run records a 10-second `warm` phase, a 60-second `fixed` phase
  and a final first-page `recovery` check. Inspect `outcomes` and recovery
  before comparing latency. The [HTTP scheduler](http.md#interpret-the-report)
  keeps dropped tickets and failures in the raw samples.
  `rss_sampled_peak` is the largest summed process RSS
  in bytes seen at phase boundaries or during roughly 100 ms sampling.
  It can miss short peaks and double-count shared memory.
- Results include command templates, versions, CPU and memory limits when
  available, executable and package hashes, driver and adapter hashes,
  and a wheel digest when the installer retained it. The driver verifies
  build and source fingerprints again before emitting JSON. The Python
  client shares the host and validates every row. Verify client headroom
  before attributing a throughput limit to either server.

## Check the transport before comparing results

Use reports whose `environment.commands.uvicorn` includes
`--host 127.0.0.1 --port 0`. Uvicorn binds its own IPv4 TCP socket. Before
measurement the driver uses psutil to find the single loopback listener
owned by that child. The kernel chooses the port without a reservation gap.

Discard comparisons generated by the earlier board driver with `--fd`.
Uvicorn 0.58.0 wrapped the inherited TCP socket as `AF_UNIX`. In a local
reproduction on Linux with CPython 3.12.16, asyncio left `TCP_NODELAY`
off on accepted sockets with that family. A normal TCP listener enabled
it. The old configuration produced roughly 44 ms median elapsed time per
dispatched Uvicorn request. At eight concurrent requests that consumed
the client slots faster than they became available at 200 requests per
second. The driver counted 7,102 undispatched tickets out of 60,000 in
the original five fixed phases. These were client scheduling misses.

A short transport check repeated both server orders with a one-second
warmup and three seconds of measurement per server. The client used CPUs
8–11 and the servers used CPU 12. Dependency versions, fixture, helpers,
adapters, installed Hug digests and database contents matched across
trials. Of 1,200 fixed tickets per server, the old driver missed 121 for
Uvicorn and zero for Hug. With normal TCP launch it missed zero for
Uvicorn and three for Hug. Every recovery check passed. This short check
on a shared machine diagnoses the driver issue. Use fresh full runs for
performance comparisons. The separate [shipping benchmark](http.md)
already launched Uvicorn with an explicit TCP host and port.

## Paired TCP run on 25 December 2026

The [complete report](results/linux-board-16b6b45a.json.gz) uses the
corrected driver from `19a8c99f` and the same Linux protocol 12 wheel
from `16b6b45a` as the discarded run. The decompressed JSON SHA-256 is
`197afa394d27699da0340e4325254ab48eb7fbcb01c8eeb260eb9bc1799686e8`.
The report includes source, distribution, adapter and database digests.

The shared Ryzen AI Max+ 395 workstation ran CPython 3.12.16 with
SQLite 3.54.1. The client used CPUs 6 and 7, both server trees used
CPU 4 in turn and development work continued on other cores. We offered
200 requests per second over eight connections. Each server had a
10-second warmup and a 60-second measurement per pair. The first of five
pairs started with Hug. Server order alternated thereafter.

| Fixed phases | Hug | FastAPI on Uvicorn |
| --- | ---: | ---: |
| Verified responses out of 60,000 | 59,999 | 60,000 |
| Client tickets dropped before dispatch | 1 | 0 |
| Median body latency, ms | 0.871 | 1.217 |
| p95 body latency, ms | 8.092 | 9.077 |
| p99 body latency, ms | 12.498 | 13.788 |
| p99 client dispatch delay, ms | 10.815 | 11.252 |
| Server CPU ms per success | 0.635 | 0.906 |
| Peak sampled server tree RSS, MiB | 26.20 | 49.59 |

Counts are sums. The other entries are medians of the five run-level
statistics. Individual p50 values ranged from 0.815 to 0.937 ms for Hug
and 1.113 to 1.233 ms for Uvicorn. All dispatched requests verified,
including warmups. One additional Hug ticket was missed in warmup.
All recovery probes passed. The first page took 2,031 body bytes for
Hug and 1,931 for Uvicorn due to timestamp spelling.

Client dispatch delay is substantial in the tail. Percentiles cannot
be subtracted to infer server time. Both stacks delivered about 200
successful reads per second. This offered rate does not measure capacity.
Repeat with isolated client resources and current release artifacts
before making broader latency or throughput claims.
