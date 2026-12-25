# CPU-bound Python on one, two and four workers

[HOPE 315](https://github.com/hugapi/HOPE/blob/a9cc4c7/all/HOPE-315--Performance.md)
asks how much Python work a server can sustain within a latency budget.
The [driver](cpu.py) starts independent `hug serve sum_squares` processes
on different loopback ports. The client assigns work to the ports directly.
This measures application process scaling. There is no shared listening
socket, reverse proxy, supervisor or production load balancer in the path.

## Check correctness first

Use an installed release wheel in a Linux virtual environment. The script
needs readable procfs for its own children. No additional Python dependencies
are required. Run these commands from the matching checkout.

```sh
python -IB benchmarks/cpu.py
HUG_TEST_CPU=1 python -IB -m unittest discover -s tests -p test_cpu_benchmark.py
```

The default checks each worker once and collects no timings. Each process
loads the same ordinary Python function. It loops from 1 through `terms`,
adding each square. A successful POST to `/sum-squares` must return HTTP
200 and JSON containing exactly three integers. The driver checks the
process ID against the child it launched, the ticket against the scheduled
request, and the result against `n * (n + 1) * (2 * n + 1) // 6`. Each
phase starts with ticket 0. Ticket `i` requests `--terms + i % 17` iterations.

The opt-in test offers eight requests per second for one second of warmup
and one measured second at each width with a tiny input. On Linux with
CPython 3.12.16 and Hug 3.0.0a2 protocol 16 all 48 scheduled requests
and seven recovery checks passed. This checks routing and accounting.
Eight requests per phase cannot establish tail latency or capacity.

## Collect a scaling curve

Use a quiet host, set a p99 budget for this computation before running,
and give the client separate CPUs. Keep the same server CPU and memory
limits for every width. Adjust these CPU IDs to match the machine. The
example uses Linux `taskset` and rotates the first worker count each round.

```sh
for rate in 100 200 400
do
    taskset -c 0,1 python -IB benchmarks/cpu.py --measure \
        --server-cpus 2 3 4 5 --workers 1 2 4 --connections 16 \
        --terms 50000 --rate "$rate" --warmup 10 --seconds 60 --repeat 6 \
        > "cpu-$rate.json"
done
```

Each width starts fresh processes, verifies them, then uses those processes
for warmup and measurement. A separate request on a fresh connection checks
each worker after the scheduled load drains. The driver records the actual
CPU masks. Omitting `--server-cpus` lets workers inherit the client mask.
CPU affinity does not reserve machine time. Archive all reports alongside
the checkout revision, wheel hash and host settings. The original wheel
hash may be missing from local installation metadata.

The rate and connection count apply across **all** workers. Connections
are divided evenly. Ticket `i` goes to worker `i % workers`. A busy port
never transfers a ticket to another port. Client threads reuse HTTP/1.1
connections with identity encoding and a three-second socket timeout.
A ticket with no free connection on its assigned worker counts as
`client_drop`. Late dispatch can catch up within the schedule. Undispatched
tickets at the end of the schedule count as `client_late`. No request is
retried. Total outstanding calls cannot exceed `--connections`.

## Read the report

- `runs` preserves trial order. Read `warmup` and `fixed` separately.
  `samples` lists dispatch delay, time from scheduled send through response
  validation, both in nanoseconds, and outcome for each ticket in order.
  Unsent tickets have null times. Check `outcomes` and `per_worker` against
  `offered`. Only an explicit JSON 503 saying the call did not start counts
  as `refused`. Refusals stay in the denominator and have separate timings.
- `scheduled_to_verified_ns` includes client scheduling and validation.
  `dispatch_to_verified_ns` removes the delay from each success before
  calculating percentiles. Both include HTTP and client work. Nearest-rank
  p50, p95 and p99 require at least 2, 20 and 100 samples respectively.
  `successes_per_second` uses the full window including any overrun to
  drain the clients.
- `before` and `after` list each process's cumulative CPU ticks, resident
  memory and lifetime high-water mark in KiB for memory. Peaks can occur
  at different times. Adding them does not give a simultaneous peak.
  `cpu_ms_per_success` divides the workers' total CPU delta by confirmed
  successes. A short trial can be below clock-tick resolution.
- `valid` in measurement mode requires every scheduled ticket, including
  warmup, and every recovery probe to pass. Failed measurements produce
  a report and a nonzero exit status. Setup failures abort the run.
  Validity alone does not establish compliance with a latency budget.

Step the rate up until the budget or correctness checks fail. Narrow the
interval and repeat. Report the highest sustained correct rate within
budget at each width, including all failed loads. Watch `dispatch_lag_ns`
and `client_cpu_ns / duration_ns`. Rerun at the same rate with `--terms 1`
to check whether the client and HTTP path can keep up with little Python
work. Repeat with more client capacity if needed. Neither client drops nor
a saturated client establish the server's capacity. This experiment cannot
attribute time to the interpreter lock or isolate framework cost by itself.

## One Linux run at 400 requests per second

[Raw CPU samples, gzip](results/linux-cpu-400.json.gz) · [Short-work control, gzip](results/linux-cpu-control-400.json.gz)

The [driver at 6365b91f](https://github.com/hugapi/hug/tree/6365b91f/benchmarks)
ran against the [659740ae development snapshot](https://github.com/hugapi/hug/tree/659740ae)
of Hug 3.0.0a2, protocol 16. The release-mode wheel's SHA-256 was
`1f3b1ea5f067d43e34283d8f285351737ed2213ac30ac54c4bb16e1e04d317b4`.
Both runs used CPython 3.12.16 on a shared Linux 7.3.8 x86-64 Ryzen AI
Max+ 395 machine. Client CPUs 8–11 and server CPUs 12–15 were disjoint.
The driver could not read CPU or memory quota values. No exclusive cores
or fixed performance budget were assigned.

```sh
taskset -c 8-11 python -IB benchmarks/cpu.py --measure \
    --server-cpus 12 13 14 15 --workers 1 2 4 --connections 16 \
    --terms 50000 --rate 400 --warmup 10 --seconds 60 --repeat 5 > cpu-400.json
taskset -c 8-11 python -IB benchmarks/cpu.py --measure \
    --server-cpus 12 13 14 15 --workers 1 2 4 --connections 16 \
    --terms 1 --rate 400 --warmup 10 --seconds 60 --repeat 1 > control-400.json
```

Each worker count completed 20,000 warmup and 120,000 measured requests
without drops, refusals or errors. All 35 recovery checks passed. Cells
show p50 / p95 / p99 in milliseconds from scheduled send through validation.

| Round | Order | One worker | Two workers | Four workers |
| --- | --- | ---: | ---: | ---: |
| 1 | 1, 2, 4 | 2.546 / 3.635 / 4.436 | 2.319 / 3.211 / 3.730 | 2.658 / 3.265 / 3.780 |
| 2 | 2, 4, 1 | 2.516 / 3.604 / 4.380 | 2.369 / 3.204 / 3.707 | 2.240 / 3.203 / 3.698 |
| 3 | 4, 1, 2 | 2.599 / 3.653 / 4.376 | 2.536 / 3.259 / 3.774 | 2.178 / 3.174 / 3.656 |
| 4 | 1, 2, 4 | 2.740 / 3.897 / 5.586 | 2.519 / 3.274 / 3.813 | 2.656 / 3.310 / 3.821 |
| 5 | 2, 4, 1 | 2.876 / 3.639 / 4.331 | 2.665 / 3.319 / 3.807 | 2.703 / 3.274 / 3.828 |
| Median | | 2.599 / 3.639 / 4.380 | 2.519 / 3.259 / 3.774 | 2.656 / 3.265 / 3.780 |

Two workers reduced p99 relative to one in all five rounds. Four workers
had lower p99 than two in two rounds. Median throughput stayed within
0.004 requests/s of 400 at every width. The table below uses medians
across the five measurements. RSS sums the workers at the end of each
phase and can count shared pages multiple times.

| Workers | CPU ms per success | Ending RSS (KiB) | Dispatch p99 (ms) | Dispatch to verification p99 (ms) |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 2.077 | 18,088 | 0.324 | 4.236 |
| 2 | 2.108 | 35,312 | 0.328 | 3.585 |
| 4 | 2.163 | 69,964 | 0.325 | 3.571 |

Across the 360,000 measured tickets, 148 began more than one 2.5 ms
interval late. The largest delay was 21.106 ms. The slowest request
overall took 73.182 ms with one worker and only 0.092 ms of dispatch
delay. These timings cannot identify the cause of that long request.

The short-work control followed the five rounds and used 1–17 iterations
per call. Across all workers it verified 12,000 warmup requests, 72,000
measured requests and seven recovery probes. The one-, two- and four-worker
p99 values were 1.873, 1.891 and 1.904 ms. Dispatch p99 was higher in this
control at 0.837, 0.812 and 0.820 ms respectively. The client sustained the
offered rate in both runs. The difference in scheduling delay and the
single control round limit how precisely we can attribute elapsed time
to Python. No higher rates were tested.

SHA-256 digests of the uncompressed reports follow.

| Report | SHA-256 |
| --- | --- |
| `cpu-400.json` | `aa7c38415c5e3b2b741495e05b58073434b9d573e0be9c8cdcc66f76404b40e1` |
| `control-400.json` | `d88c12bbf0bccd363db76acc62717c9099ce92a92ede97973f21084a7844997f` |
