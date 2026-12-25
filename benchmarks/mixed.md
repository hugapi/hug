# Can shipping requests finish during a wait?

Yes on this Linux workstation. Across the six short measurement windows,
**all 67,500 immediate quotes started and finished while the client was
waiting for another successful response**. The workload included 22,500
requests whose Python handler awaited 10 ms. Adding two slow stream
readers left the immediate quote p99 ranges overlapping. This establishes
client-observed progress at one offered load. It cannot establish simultaneous
Python execution, the cost of async versus sync, or a throughput ceiling.

## Short trials

The [driver](mixed.py) ran three pairs on the
[frozen protocol 25 wheel](../research/release-evidence.md) at `c36c5871`.
Every trial started a fresh `hug dev` supervisor and worker on loopback.
The order was zero then two readers, two then zero, zero then two.
After three seconds of warmup without readers, each fixed phase ran
for 15 seconds. A further second checked recovery after disconnect.
All 114,000 scheduled POSTs across the three phases returned correct
answers, with no timeouts, errors, retries or unsent tickets.

Each second the client scheduled 750 international quotes returning 45
and 250 domestic quotes returning 12.5 after the wait. The [shipping
function](../examples/shipping/file.py) was identical in both handlers.
Each fourth ticket starting at zero took the delayed route. A successful
wait observed in under 9 ms failed the check. The 16 client connections
shared the two routes. Stream readers used a separate session.

| Slow readers | Immediate quote p50 | Immediate quote p99 (range) | Delayed p50 | Delayed p99 (range) |
| --- | ---: | ---: | ---: | ---: |
| 0 | 0.086 ms | 0.158 ms (0.152–0.175) | 10.212 ms | 11.246 ms (11.230–11.272) |
| 2 | 0.085 ms | 0.152 ms (0.149–0.168) | 10.211 ms | 11.242 ms (11.216–11.274) |

Values are medians of three per-run nearest-rank percentiles. Each sample
measures from intended send time through response validation, including
dispatch delay. The fixed phase delivered 999.55–999.58 correct answers/s
including completion of the final outstanding requests. Both conditions
included waits. A quote-only control would be needed to isolate their cost.

Each stream delivered 61 checked NDJSON records to its reader. The driver
read the first before starting the timed phase, then checked the reader
ID, sequence and 8 KiB payload about four times per second. It closed the
clients with the streams still open. Each generator's finally block left
a marker. The client observed all six markers 5.453–5.519 ms after it began
closing connections. Polling every 5 ms limits timing precision.

| Slow readers | Largest sampled process-tree RSS per run | RSS after recovery | Server CPU per successful POST |
| --- | ---: | ---: | ---: |
| 0 | 30.91–31.32 MiB | 30.90–31.30 MiB | 37.3–40.7 µs |
| 2 | 31.94–32.17 MiB | 31.81–31.84 MiB | 38.7–46.7 µs |

RSS sums the supervisor and worker and may count shared pages twice.
Quarter-second samples can miss transient peaks. CPU includes stream
work in the two-reader condition. The post-recovery snapshot cannot
establish long-term retention or a hard memory bound.

## Why the first pilot was excluded

The original monitor recursively enumerated processes on the same event
loop that dispatched requests, about every 250 ms. Across six local pilot
runs, immediate quote p99 **dispatch delay** ranged from 5.307 to 6.566 ms.
Scheduled p99 ranged from 5.680 to 7.143 ms. Timing only from dispatch
would have hidden much of that delay.

The revised monitor records the process set before measurement, samples
RSS for those processes, then checks membership again after recovery.
With the same wheel, CPU masks and workload, p99 dispatch delay ranged
from 0.003 to 0.052 ms. The before and after trials ran sequentially on a
shared workstation. The difference shows sensitivity to the client
measurement method. Keep the original `target/mixed-full25` pilot local
and exclude it from the [archived short trials](results/linux-mixed-c36c5871/).

## One-minute trials

The longer protocol uses five alternating pairs, ten seconds of warmup
and 60 seconds of scheduled requests per condition. Audit the ten reports
independently. Keep these samples separate from the short trials. Treat
this as a fixed-load check. [HOPE 315](https://github.com/hugapi/HOPE/blob/f488691924e21f4afa7265550ded2b1d96ee46e2/all/HOPE-315--Performance.md)
also calls for stepping up the offered rate, checking client capacity and
narrowing the first interval where latency exceeds the budget.

## Reproduce and audit

Use Linux, a trusted local wheel installed by path, aiohttp 3.14.5,
psutil 7.2.2 and an empty output location. The trial used CPython 3.12.16,
glibc 2.44 and an AMD Ryzen AI Max+ 395 with other work on the host.
Adjust the disjoint CPU masks for the machine. The wheel SHA-256 was
`04df2dd4abf6f52b911f4b22c7c1095388c0092145f3e4e4e122e03d069b1f33`.

```sh
taskset -c 4,20 python -IB benchmarks/mixed.py target/mixed-short --worker-cpus 5 21 --warmup 3 --seconds 15 --pairs 3
taskset -c 4,20 python -IB benchmarks/mixed.py target/mixed-minute --worker-cpus 5 21 --warmup 10 --seconds 60 --pairs 5
python -IB -m unittest discover -s benchmarks -p test_mixed.py -v
HUG_MIXED_RESULTS=target/mixed-minute python -IB -m unittest discover -s benchmarks -p test_mixed.py -v
```

The [offline tests](test_mixed.py) default to the archived short trials.
Each compressed filename identifies the pair and reader count. The
reports retain settings, order, host and software metadata, source hashes,
memory samples and one entry per scheduled ticket. For overlap, reconstruct
dispatch as the ticket's deadline plus its measured delay and add elapsed
time to obtain completion. Sort by actual dispatch time. Count a quote
once if it began strictly after a successful wait started and finished
strictly before that wait completed. No server clock synchronization is needed.
