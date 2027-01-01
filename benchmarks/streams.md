# Loopback NDJSON delivery

Measure the elapsed time to receive the first complete record and the full
response from a [registered stream](../docs/streams.md). Use an isolated
CPython 3.12 environment containing the release wheel. Run from the
checkout root. The driver uses the Python standard library and the same
server launcher as the installed-package tests.

```sh
python -m pip install --only-binary=:all: wheelhouse/hug*-3*.whl
python -IB benchmarks/streams.py --trials 5 > streams.json
```

Each trial launches a fresh `hug dev events.py` on loopback, warms each
route with ten records, then performs four measured GETs serially. Odd
trials run sync before async within each pair. Even trials reverse that
order. Both producers yield the same values with no simulated I/O.

| Pair | Records per request | Expected NDJSON body bytes |
| --- | ---: | ---: |
| Integers from 0 through 9,999 | 10,000 | 48,890 |
| Strings with index, colon and 8,192 ASCII x characters | 1,000 | 8,198,890 |

Each request starts a new HTTP/1.1 connection. The clock starts just before
sending the request, including connection establishment. `first_ms` stops
when the first newline-terminated record arrives. `wall_ms` measures from
that same start through the end of the response, including Python client
checks. `body_bytes` includes newlines and excludes HTTP framing. The driver
requires a 200 NDJSON response and compares every line byte for byte in
sequence. A partial, reordered, missing or extra record fails the run.

The report preserves individual requests in execution order, per-trial
wall time including startup, warmup and shutdown, and medians by route.
It records the platform, interpreter, CPU affinity when available and
SHA-256 digests of the executable, native extension, installed Hug Python
sources, fixture, driver and server helper. The manifest digest covers
the sorted JSON mapping of relative Python paths to file digests. The
driver checks these inputs again after the trials. Archive the raw report
with the wheel digest, checkout revision and host load.

This is a single fast reader on loopback. Shared host scheduling, client
validation and transport buffering all affect the observations. Test slow
readers, disconnect cleanup and failures separately with
`python -IB -m unittest discover -s tests -p test_streams.py`. This workload
does not establish peak throughput, memory limits or performance with
concurrent clients.
