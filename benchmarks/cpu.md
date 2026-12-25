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
