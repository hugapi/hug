# Shipping JSON at rising request rates

**The 2 ms [JSON p99 target](release-review.md) held at 12,000/s and
failed at 13,000/s in this setup.** At 13,000/s, 10,912 of 13,177
late tickets had already missed 2 ms before dispatch. Only 132 replies
took over 2 ms from dispatch through validation. The 13,000/s trial ran
last to narrow the initial interval. Each row represents one minute
at a single rate. All 2,820,000 measured replies were correct, every
warmup ticket at these sustained rates succeeded and all recovery
quotes matched.

| Offered/s | Correct | Scheduled p50 ms | p95 ms | p99 ms | Dispatch p99 ms | Elapsed p99 ms | Over 2 ms | Correct/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8,000 | 480,000 | 0.104 | 0.139 | 0.343 | 0.033 | 0.310 | 815 | 7,999.86 |
| 12,000 | 720,000 | 0.175 | 0.361 | 1.829 | 0.613 | 0.821 | 7,054 | 12,000.00 |
| 13,000 | 780,000 | 0.300 | 0.561 | 6.031 | 4.835 | 1.135 | 13,177 | 13,000.00 |
| 14,000 | 840,000 | 0.439 | 8.693 | 35.717 | 34.609 | 1.338 | 58,121 | 13,999.98 |

Even at 12,000/s the full minute cleared the target by just 146
tickets (7,054 late, 7,200 allowed). A client task can wait because
all slots are awaiting replies or because the event loop is busy.
The observations cannot isolate those causes or establish the server's
limit. A [follow-up with two independent clients](multi_client.md)
measured the same offered load with the same total connection budget.
It also identified a trial where one client missed its last 25 sends.

## Measurement

The [ramp](capacity.py) uses the existing [warm trial](warm_release.py)
and [HTTP client](http.py). Every rate starts a fresh local
`hug serve calculate_shipping` process. The client schedules fixed
intervals with 16 concurrent tasks and up to 16 persistent connections.
Each POST sends weight 10 and international true to
`/calculate-shipping`. A correct reply requires status 200, a JSON
content type and the number 45. After load a domestic quote must return
12.5. Each sustained trial warms for 10 seconds and measures for 60.

Scheduled latency starts when the ticket is due and ends after checking
the reply. Dispatch delay covers the wait for a free task and client
event loop. Elapsed time starts just before calling the HTTP client and
includes connection handling, loopback, server work and client processing.
Each percentile ranks successful tickets independently. Adding the two
component p99s would give a misleading result. Unsent tickets at the end
of a phase count as drops. Correct replies/s includes time draining
outstanding work. An incorrect, unsent or failed request in either phase
or failed recovery stops the ramp with exit code 1. A measured p99 over
2 ms stops the ramp after recording that rate.

This shared Linux host used an AMD Ryzen AI Max+ 395, CPython 3.12.16,
aiohttp 3.14.5 and the installed c36c5871 release-mode wheel. The client
and single worker each had both SMT threads of a different physical core.
Other host work was uncontrolled. The [reports](results/linux-capacity-c36c5871/)
include build and driver digests, versions, CPU assignments, load averages,
worker CPU and peak RSS, outcomes and the counts over 2 ms. These local
observations do not establish a production capacity or a ranking.

## Repeat and audit

Use the checkout, an activated environment with the installed wheel,
aiohttp and psutil, and fresh output directories. Adjust both CPU masks
for the local topology. The short calibration used one second of warmup
and three seconds of measurement. At 16,000/s one warmup ticket was
unsent, so the calibration exited 1. The measured interval delivered
48,000 correct replies with scheduled p99 5.633 ms and dispatch p99
4.727 ms. This motivated concentrating the longer trials near that rate.

```sh
taskset -c 4,20 python -IB benchmarks/capacity.py target/ramp-calibration25 \
    --worker-cpus 5 21 --rates 2000 4000 8000 12000 16000 --warmup 1 --seconds 3
taskset -c 4,20 python -IB benchmarks/capacity.py target/ramp-minute25 \
    --worker-cpus 5 21 --rates 8000 12000 14000 16000
taskset -c 4,20 python -IB benchmarks/capacity.py target/ramp-narrow25 \
    --worker-cpus 5 21 --rates 13000
```

The repository retains compact summary files. Each run also writes
`RATE.json.gz` locally with one entry per scheduled ticket for both
phases, either null for an unsent ticket or an array of dispatch delay
in ns, elapsed time in ns and outcome. The summary records the SHA-256
of each uncompressed JSON file. Run the offline test with each output
directory to verify the digest and recompute outcomes, nearest-rank
percentiles and late counts from all tickets. Without an output directory
the test checks the archived summaries and synthetic boundary cases only.

```sh
HUG_CAPACITY_RESULTS=target/ramp-minute25 \
    python -IB -m unittest discover -s benchmarks -p test_capacity.py
```
