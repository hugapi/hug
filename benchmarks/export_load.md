# What happens to writes when clients leave a full worker?

In the [protocol 28 smoke trial](results/linux-export-load-28.json.gz),
each worker admitted 16 writes. Eight clients disconnected before release.
All 16 writes committed exactly once in the application audit. For both
workers, the profile showed eight abandoned requests and eight unknown
writes. These count the same events. **An unknown write can have succeeded.**
A client should check application state before retrying.

## Matched workload

The [sustained trial](sustained.md) compared different supervisor arrangements
and durations. The [profile benchmark](profile.md) measures requests without
deliberately filling every slot. The [new driver](export_load.py) runs
two fresh fixed workers, one using `hug profile app.py`, one also using
`--export samples.jsonl`. Both write terminal diagnostics to a regular file.
The change under test is the additional local export.

- Reuse the [bounded retention fixture](retention.py) and the same gate,
  scheduler, fresh connections and exact ticket audit. Wait for all 16
  callbacks to signal entry, then close eight client sockets. No retries.
- While all slots remain occupied, offer 30 requests per second. Alternate
  one quote, one stylesheet and one fresh write. Verify the CSS body and
  both explicit 503 refusals. Release the gates only after all probes finish.
- Read the remaining eight write replies, check a successful quote and
  compare the full list of started and committed tickets. The audit clears
  the application lists each round. Check for late work after a second
  idle and require clean worker exit.
- Reconcile stage counts and final queue state with client outcomes
  and commits. Every export snapshot must match the corresponding terminal
  counters and stage counts. Other routes can log in a different order.
  A disconnected client might escape detection if the server has already
  finished its response. Treat observed abandonments as a subset of lost
  client confirmations.

## Measurements

Linux x86-64, CPython 3.12.16, desktop107 wheel SHA-256
`6042757d1fafb760c6ec1cd9ffc54a37735b0b937aa200ae551e24144aba7152`.
The driver and workers shared CPUs 6 and 7 on a busy workstation. The
one-minute host load average was 10.11 at both endpoints. Terminal-only
ran first. Each worker ran a single one-second probe schedule.

| Measurement | Terminal | Terminal with JSONL |
| --- | ---: | ---: |
| Successful CSS reads | 10/10 | 10/10 |
| Capacity refusals, excess quotes and writes | 20/20 | 20/20 |
| Completed write requests, including refusals | 18/26 | 18/26 |
| Snapshots across all three application routes | 14 | 14 |
| Scheduled CSS p50, ms | 0.963 | 0.994 |
| Scheduled excess write p50, ms | 7.184 | 7.192 |
| Held application p50, ms | 978.439 | 979.346 |
| Held callback p50, ms | 978.469 | 979.367 |
| Release through eight replies and one correct quote, ms | 1.993 | 2.272 |

The 18 finished write requests comprise eight successful replies plus
ten refusals. Only the 16 held writes reached Python. Application time
runs from function entry through the in-memory commit, including the
deliberate gate wait. The broader callback also includes framework work.
Both use the eighth ordered observation of 16. Their percentiles cannot
be subtracted to isolate overhead. Scheduled client times include dispatch
delay. The single pair establishes neither a speed difference nor a
capacity limit, memory trend or durable storage guarantee.

## Reproduce

Use an isolated Linux virtual environment with one installed wheel,
readable child process entries under `/proc` and loopback access. Choose
available CPUs and fresh output filenames. The default runs the smoke.
Use `--reverse` for the opposite order and `--rounds 6 --seconds 60` for
longer paired windows on an isolated host.

```sh
taskset -c 6,7 python -IB benchmarks/export_load.py smoke.json.gz
python -IB benchmarks/export_load.py smoke.json.gz --verify
python -IB -m unittest discover -s benchmarks -p test_export_load.py
```

Offline verification and tests need only the standard library and the
benchmark helpers. They check consistency, not the origin of a report.
