# Does a rejected shipping request call the handler?

**All 70,000 invalid weights produced the expected field correction and
zero entries into the shipping function.** The positive control counted
70,000 entries for 70,000 valid requests. Those counts include warmup.
Four additional valid quotes bracketing the two workloads all succeeded.
The final counters were 2 bytes for the rejection worker and 70,002
bytes for the valid control. No tickets were dropped or retried.

The [ordered samples](results/linux-invalid-weight-af06f3cd.json.gz)
give these results for the 60-second measurement windows alone.

| Request | Correct replies | Handler entries | Scheduled p50 / p95 / p99 ms | Dispatch p99 ms | Worker µs per reply | Peak RSS KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Invalid | 60,000 | 0 | 0.070 / 0.092 / 0.125 | 0.0031 | 7.83 | 17,856 |
| Valid | 60,000 | 60,000 | 0.088 / 0.122 / 0.203 | 0.0034 | 21.33 | 17,664 |

The measured rates were 999.997 and 999.995 replies/s respectively.
Peak RSS covers the worker's lifetime through recovery. This single
fixed-rate trial checks correctness under load. It cannot establish
maximum throughput or a reproducible latency difference.

The release-mode Linux wheel from `af06f3cd` had SHA-256
`5236e85740cdcb0b8da481fe0c7b6412b3c29f1eb738e4d67d4fe0b536b9c727`.
CPython 3.12.16 ran on a shared Ryzen AI Max+ 395 workstation with
Fedora Linux and glibc 2.44. CPU affinity was 4 and 20 for the driver,
5 and 21 for the worker. Other work continued. One-minute load averages
at the start of each warmup were 2.16 and 2.25 respectively.

## What counts as correct

The [driver](invalid_weight.py) sends JSON to `POST /calculate-shipping`.
It changes one value's JSON type while keeping the same package and
international flag.

| Body | Required HTTP result | Expected handler entries |
| --- | --- | ---: |
| `{"weight":"10","international":true}` | 400 with only the correction below | 0 |
| `{"weight":10,"international":true}` | 200 and the JSON number 45 | 1 |

```json
{"errors":[{"code":"invalid_float","field":"weight","message":"weight must be a finite number."}]}
```

Both paths require `application/json`. The client parses the complete body
and checks the decoded values. Redirects, a different field or code, a
missing message and extra response fields all fail the rejection check.

For this trial the driver inserts a single unbuffered one-byte append
at the start of the [shipping function](../examples/shipping/file.py).
The driver reads file length independently of the HTTP response and
Hug's profiler. Each worker serves an international quote before warmup
and a domestic quote after measurement. The startup and recovery probes
must return 45 and 12.5 and each add one byte. Stage deltas and the file
length after worker exit must all agree. This also checks that the counter
works on each worker. The valid workload pays for the append. Its timing
is a correctness control and cannot isolate the cost of validation.

## Repeat on Linux

Use a fresh CPython 3.12 environment with the exact Hug wheel installed
by local file path, aiohttp 3.14.5 and psutil 7.2.2. Run a short check
with `--warmup 1 --seconds 1 --rate 100` before the full run.

```sh
taskset -c 4,20 python -IB benchmarks/invalid_weight.py \
    result.json.gz --worker-cpus 5 21
python -IB -m unittest discover -s benchmarks -p test_invalid_weight.py
```

The existing [fixed-rate scheduler](http.py) dispatches one ticket per
millisecond across eight clients using HTTP/1.1 keep-alive over loopback.
A single installed worker runs each workload with profiling off. The
invalid workload runs first. The valid control uses a fresh worker and
counter. Each warms for 10 seconds and measures for 60 seconds. Dispatch
delay is measured from the planned send time. Scheduled latency includes
dispatch delay, full response receipt and client validation. The archived
rows contain nanoseconds of delay, nanoseconds after dispatch and outcome
for every ticket. The offline tests recompute percentiles and counts.
The live trial is needed to recheck response bodies and handler entries.
