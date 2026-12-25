# Should a busy worker wait for capacity?

A worker with 16 running callbacks can absorb a short burst by allowing
eight requests to wait up to 5 ms. A full waiting area gets an immediate
503. An expired waiter also receives 503 and never starts. The client may
observe a longer wait due to scheduling, transport and response handling.

## Result

Six paired Linux x86-64 runs of the [driver](bursts.py) used CPython
3.12 on an AMD Ryzen AI Max+ 395. The baseline was 19b927b3, with
immediate refusal. The candidate added bounded admission and queue
profiling counters. Both ran with profiling off. Each cell includes
600 measured bursts of 24 requests. Time covers the first send through
the last body read for the entire burst, including refusals.

| Simulated wait | Admission | Correct results | Refused | Median burst | p99 burst |
| --- | --- | ---: | ---: | ---: | ---: |
| 2 ms | Immediate | 9,600 | 4,800 | 2.911 ms | 3.986 ms |
| 2 ms | Bounded | 14,400 | 0 | 4.613 ms | 5.149 ms |
| 10 ms | Immediate | 9,600 | 4,800 | 11.218 ms | 12.324 ms |
| 10 ms | Bounded | 9,600 | 4,800 | 11.369 ms | 12.575 ms |

At 2 ms the extra work completed within a second wave of callbacks.
At 10 ms waiting bought no extra completions. Keep the short queue
for bursts and account for its cost under sustained saturation. This
experiment cannot establish a universal optimum. Sleep releases the
interpreter lock. CPU-bound work, connection churn, load from many
clients and competition between routes need separate trials.

## Repeat

Build each release-mode wheel in its own checkout and install each into
a separate empty venv. Run the same driver with each environment's Python
from the candidate checkout. Alternate baseline first and candidate first
for six pairs. Use a distinct output file for every process.

```sh
python -I benchmarks/bursts.py > run.json
```

Each process starts one fresh development server on loopback. For each
delay in order it runs ten warmup bursts then 100 measured bursts over
24 persistent HTTP connections. A single client issues all requests
sequentially before collecting responses in send order, verifying each
ticket or explicit capacity refusal. The next burst begins after the
last read. This is closed-loop. Pool each delay and policy separately
and use nearest-rank percentiles. The [compressed JSON](results/admission.json.gz)
contains all measured bursts, send durations, platform, hashes and a
separate saturation run. The first pair ran the baseline first.

## When all slots stay occupied

Run the [overload driver](overload.md) with the queued wheel.

```sh
python -I benchmarks/overload.py --rounds 5 --seconds 10 --warmup 5 --recovery 2 > saturated.json
```

Across five rounds all 1,665 stylesheet probes succeeded. All 3,335
excess callback requests were refused, including 1,665 writes. Each
audit observed exactly the intended writes. Median refusal latency for
writes ranged from 6.49 to 6.58 ms across rounds. First successful
recovery quotes took 0.535 to 1.081 ms. Worker RSS rose from 18,992 to
19,324 KiB after rounds one and five. The app keeps the write history.
Separate its growth from framework retention in longer runs.
