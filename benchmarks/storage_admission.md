# Fair admission for SQLite board writes

**6,443 writes committed exactly once. The other 469 submissions were
refused before execution and left no row.** All bounded runs committed
in admission order. Serializing writes reduced the longest delays with
eight callers. Its effect on typical waits depended on connection lifetime.

## Eight callers waiting for results

Three trials of 128 writes per cell. All 384 were accepted in every cell.
The table shows median trial p95 times in milliseconds, the single slowest
submission across all three trials and median batch time in seconds.

| Storage | Dispatch | Queue p95 | BEGIN p95 | Total p95 | Worst | Batch s |
|---|---|---:|---:|---:|---:|---:|
| DELETE | Direct | 0.23 | 328.87 | 357.91 | 3,561.26 | 3.174 |
| DELETE | FIFO | 265.44 | 0.04 | 303.16 | 332.27 | 2.972 |
| WAL | Direct | 0.39 | 178.62 | 185.52 | 1,250.74 | 1.560 |
| WAL | FIFO | 215.60 | 0.01 | 245.58 | 292.61 | 3.004 |
| WAL + idle | Direct | 0.26 | 178.65 | 185.99 | 1,341.25 | 1.261 |
| WAL + idle | FIFO | 71.10 | 0.01 | 80.96 | 105.41 | 1.029 |

Waiting moved from SQLite to the dispatch queue. The WAL control with a
fresh connection per call got slower at p95 despite shorter lock waits.
With only one writer active, each close can become the final close.
An idle connection kept open across the batch changed this result.

The single-caller controls accepted all writes. Median trial p95 total
times for direct and FIFO respectively were 29.64 and 30.22 ms for DELETE,
34.35 and 30.61 ms for WAL and 10.31 and 10.36 ms for WAL with idle.

## Fixed schedule at 120 submissions per second

Each cell scheduled 384 submissions over three runs. Latencies are median
trial p95 values in milliseconds **for accepted work only**. Direct dispatch
could accumulate an arbitrarily long backlog within each finite trial.

| Storage | Dispatch | Committed | Refused | Queue p95 | Total p95 |
|---|---|---:|---:|---:|---:|
| DELETE | Direct | 384 | 0 | 1,711.54 | 2,408.89 |
| DELETE | FIFO | 161 | 223 | 200.73 | 230.54 |
| WAL | Direct | 384 | 0 | 29.32 | 539.46 |
| WAL | FIFO | 158 | 226 | 262.79 | 300.34 |
| WAL + idle | Direct | 384 | 0 | 91.89 | 540.44 |
| WAL + idle | FIFO | 364 | 20 | 59.30 | 68.51 |

The slowest refusal took 0.022 ms or less in the dispatch code. The largest
trial p95 scheduling lag was 0.085 ms or less. These exclude HTTP overhead.

## Architecture recommendation

Keep current runtime defaults. First test an **opt-in bound per database**
through the real HTTP form. Preserve the submitted draft when the writer
is busy. Distinguish refusal before the write from an uncertain result
after dispatch. Avoid automatic retries and avoid claiming that a handler
with other effects did nothing. A per-process queue cannot control writers
in other processes. Moving arbitrary application handlers onto a shared
thread also risks changing context and authorization semantics.

Test WAL connection lifetime separately, including shutdown, checkpoint
latency and recovery under load. A queue size of eight served as an
experimental control. The high refusal rates rule out treating it as a
general policy. One shared Btrfs host, a short schedule and aggregate CPU
activity ranging from 6% to 46% limit performance conclusions. Other CPU
and disk activity was uncontrolled.

## Method

This extends the [SQLite phase controls](storage_commit.md) with two
dispatch policies in a separate [benchmark process](storage_admission.py).
It exercises the installed board callback, with no HTTP, browser, external
database users or runtime changes.

- **Direct** submits to a thread pool with one worker per waiting client,
  or eight workers at a fixed rate. Its executor backlog is unbounded. The
  experiment caps the entire schedule at 128 submissions per database.
- **FIFO** uses one worker. The admission lock establishes order. At most
  eight calls may be outstanding, including the active one. A full queue
  rejects immediately before invoking any application code. There are no
  retries. The worker releases its slot after the write and connection close.

Each case uses a fresh disposable database on the same Btrfs mount. One
untimed post initializes the schema. Each measured submission carries a
distinct ticket. One or eight closed-loop callers wait for their own result
before submitting again. The fixed schedule instead offers 120 submissions
per second independently of completion. The report uses zero clients for
this schedule. After the schedule, accepted work drains. The read-only
audit reopens the database and checks exact ticket identities, email,
uniqueness, absence of rejected tickets and FIFO commit order where
applicable. Every writer opens its own connection with FULL synchronization.
The idle WAL variant holds one extra connection without a read transaction
until all writes have finished.

End-to-end time runs from the caller's submission or fixed due time through
the completion notification after close. Queue time runs from entering
dispatch to starting the callback. It includes scheduling and admission
overhead. BEGIN covers the whole SQLite statement, including lock wait.
Rejected callers have a separate latency from submission to refusal.
Batch time includes draining the workers and the extra final connection
close when present. The caller never waits for that extra close.

## Repeat

Use the same isolated Linux environment as the phase controls. Choose a
new output path. Add `--smoke` for one rotation of 16 requests per case.

```sh
mkdir -p target/storage-disk
taskset -c 4,5,20,21 python -IB benchmarks/storage_admission.py \
    target/storage-disk target/admission.json.gz
python -IB -m unittest discover -s tests -p test_storage_admission_benchmark.py
```

The [archived report](results/linux-storage-admission.json.gz) contains
per-ticket timestamps in nanoseconds from a trial-local monotonic origin,
ordered committed IDs, settings, source digests and aggregate CPU use.
The tests independently exercise saturation and failure recovery, then
replay launch decisions, recorded capacity releases, order, counts and
latency summaries.
