# How much does the shipping load generator matter?

**Use two independent client processes for the next shipping trials.**
At 12,000 requests/s, scheduled p99 was 0.256 and 0.274 ms with two
clients. With one client it varied from 0.533 to 75.434 ms. The slow
run had 74.101 ms of dispatch delay at p99. Both orders completed, with
all 2,880,000 measured quotes and 480,000 warmup quotes correct.

The [original JSON ramp](capacity.md) crossed 2 ms at 13,000 requests/s.
At that rate, even post-dispatch p99 moved from 1.633 ms to 0.243 ms
in the first pair. A client has to process the response before its
clock stops. This experiment cannot establish server latency or
maximum capacity. The second pair exposed a client dispatch failure.

## Matched trials

Each row uses one new worker and 16 total client tasks with up to 16
load connections. Each run warms for 10 seconds at the stated rate,
then measures for 60 seconds. All times are milliseconds. Scheduled
p99 includes dispatch delay. Elapsed p99 begins immediately before
the HTTP call. All percentiles use correct replies only. Unsent work
remains in the offered count.

| Offered/s | Pair | Processes | Correct | Unsent | Scheduled p99 | Dispatch p99 | Elapsed p99 | Correct/s | Worker µs/correct |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 13,000 | 1 | 1 | 780,000 | 0 | 177.973 | 176.743 | 1.633 | 12,999.99 | 16.72 |
| 13,000 | 1 | 2 | 780,000 | 0 | 0.251 | 0.012 | 0.243 | 12,999.96 | 16.76 |
| 13,000 | 2 | 2 | 779,975 | 25 | 0.166 | 0.013 | 0.158 | 12,996.49 | 16.56 |
| 12,000 | 1 | 1 | 720,000 | 0 | 0.533 | 0.066 | 0.501 | 12,000.00 | 15.64 |
| 12,000 | 1 | 2 | 720,000 | 0 | 0.256 | 0.010 | 0.248 | 11,999.79 | 17.14 |
| 12,000 | 2 | 2 | 720,000 | 0 | 0.274 | 0.011 | 0.265 | 11,999.79 | 17.62 |
| 12,000 | 2 | 1 | 720,000 | 0 | 75.434 | 74.101 | 1.710 | 12,000.00 | 16.83 |

At 13,000/s the single process was already late at dispatch for 67,333
of its 69,421 late replies. For 65,307 of those 67,333 requests all 16
client tasks were handling other calls when the 2 ms budget expired.
This counts intervals from each call's dispatch through response
validation, including replies the client may already have received
but not processed. Splitting the load changed available client CPU,
connection scheduling and the actual arrival pattern at the worker.
In the first pair the load generators collectively consumed about
75 and 151 µs of CPU per correct reply respectively. The driver yields
in a loop near deadlines, so this CPU time includes active waiting.

### Why the second pair stopped

The 13,000/s reverse pair stopped with exit 1. Client two never issued its
last 25 tickets (zero-based 779951 through 779999, odd only). Its previous
ticket started 3.916 ms before cutoff and finished 14.277 ms afterward.
That ticket returned 45. It was the only call still active on that
client at the first missed deadline. Seven slots were free. The other
client dispatched 24 more requests during those final 3.769 ms and
completed them all before cutoff.

These were missed client dispatches. No rejection or incorrect reply
was observed. The timestamps cannot distinguish a client event-loop
pause from OS scheduling or another interruption. Dispatch for ticket
`i` is `i * 10**9 // rate + delay_ns` relative to the common start.
Add elapsed time to get completion. For a given client, count active
calls at time `t` using `dispatch <= t < completion`. A null entry
has no dispatch interval. The second single-client run at 13,000/s
did not start. We repeated the sequence at 12,000/s on the same
host later that day, keeping both sets of results separate.

## Method and limits

[Driver](multi_client.py) and [compact evidence](results/linux-multi-client-c36c5871/)
use the [same worker, HTTP checks and shipping fixture](capacity.md)
on the same shared Linux host with the frozen c36c5871 wheel,
CPython 3.12.16, aiohttp 3.14.5 and psutil 7.2.2. Worker CPUs were
5 and 21. The first client used 4 and 20, the second 6 and 22. Each
mask contains both SMT siblings on one physical core. The coordinator
shared the first client's mask, waiting on pipes during load. Other
host work was uncontrolled.

Both clients acknowledge readiness before the coordinator sends a common
monotonic start 200 ms ahead. Each uses an independent event loop and
connection pool. In a split run one client takes even tickets and the
other takes odd tickets, each with half the tasks and half the rate.
The same processes and sessions perform both phases. The coordinator
checks a fresh domestic quote after load and collects raw samples only
after both clients have finished. Each report includes the warm phase,
recovery, CPU and resident memory observations. Top-level phase CPU and
memory refer to the worker, nested figures to each client. CPU counters
cover the phase boundaries including synchronization. Correct replies/s
uses the later client finish including outstanding requests. Percentiles
rank the interleaved tickets together.

## Protocol 26 repeat

The [desktop44 report](results/linux-multi-client-desktop44.json) uses
the release-mode Hug 3.0.0a2 protocol 26 wheel with SHA-256
`a1718cd99e2b5e85004cbbe0d03888b1594522d10b91b5a40c3dd82b83d59a6a`.
The desktop44 label identifies the build. The workload is still
shipping JSON. We installed the wheel into a separate environment and
repeated the 12,000/s command below with `--pairs 1` and a fresh output
directory. The fixture and driver hashes, package versions, CPU masks,
rate and connection budget matched the earlier trials.

| Offered/s | Pair | Processes | Correct | Unsent | Scheduled p99 | Dispatch p99 | Elapsed p99 | Correct/s | Worker µs/correct |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 12,000 | 1 | 1 | 720,000 | 0 | 1.478 | 0.195 | 0.860 | 12,000.00 | 16.53 |
| 12,000 | 1 | 2 | 720,000 | 0 | 0.144 | 0.009 | 0.136 | 11,999.79 | 16.36 |

Every warmup and measured request received the correct quote, including
360,000 measured replies per client in the split run. Both recovery
checks returned 12.5. The single process recorded 5,781 replies over
2 ms, the two clients together 576. This repeats the earlier delivery
and correctness result at 12,000/s. One pair on a shared host cannot
establish a speed change between builds.

## Repeat and audit

From an activated environment with the installed wheel, aiohttp and
psutil, use fresh output directories. Change the three disjoint masks
to match the machine. The two commands are independent. Any unsent
ticket, failed request or incorrect recovery stops that sequence after
saving its report. A higher p99 alone does not stop a matched pair.

```sh
taskset -c 4,20 python -IB benchmarks/multi_client.py target/multi-13000 \
  --worker-cpus 5 21 --client-cpus 4 20 --second-cpus 6 22 --rate 13000
taskset -c 4,20 python -IB benchmarks/multi_client.py target/multi-12000 \
  --worker-cpus 5 21 --client-cpus 4 20 --second-cpus 6 22 --rate 12000
```

For a smoke run add `--warmup 1 --seconds 3 --pairs 1`. The checkout
retains summaries and SHA-256 digests. Each local run also writes
`PAIR-PROCESSES.json.gz` files with the same raw ticket format as the
single-client ramp. Supply any output directory to verify digests,
recompute each client and combined percentile and reconcile counts.
Without it, tests check the archived summaries and simulated schedules.

```sh
HUG_MULTI_CLIENT_RESULTS=target/multi-13000 \
  python -IB -m unittest discover -s benchmarks -p test_multi_client.py
```
