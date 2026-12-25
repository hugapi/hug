# Should one SQLite store serialize its writes?

**A burst of 16 simultaneous adds finished in 387 ms with a local mutex,
compared with 1,255 ms under ordinary SQLite arbitration.** All 768 measured
adds across the experiment survived a read-only reopen. Serialization
reduced the long waits in a burst, but the median individual call in a
backlogged workload got slower. A plain unbounded lock also doubled the
wait for a second caller when another connection held the database.

## What changed

The [driver](storage_lock.py) reuses the [board commit harness](storage_commit.md).
A temporary subclass in the benchmark process adds one Python lock to each
store instance, covering the original `_add` through transaction exit and
connection close. Validation and serialization precede the lock. Reads use
their existing path. No background thread receives a callback or transaction.
Two collections on one store share a lock. Two independent store instances
still rely on SQLite when they target the same file.

- **Direct** runs the ordinary installed writer.
- **Shared budget** starts a five-second clock before acquiring the instance
  lock. Only the remaining budget can be spent waiting for `BEGIN IMMEDIATE`.
  The probe sets the connection's busy timeout in whole milliseconds and
  restores 5,000 ms after successful acquisition. Later SQLite operations,
  including commit, retain their normal timeout. This bounds acquisition
  waiting, without promising a strict end-to-end deadline.
- **Naive** uses an unrestricted mutex followed by the original busy timeout.
  Only the external contention check uses this variant.

This leaves DELETE journaling, FULL synchronization, transaction boundaries
and the original schema and insertion checks intact. There is no automatic
retry, application queue, idle connection or global file registry.

## Local results

The unmodified protocol 22 installation used Python 3.12.16 and SQLite
3.54.1 with a Btrfs scratch directory and logical CPUs 4, 5, 20 and 21.
Aggregate host CPU use ranged from 18% to 47%. Four pairs per workload
alternated direct-first and mutex-first. Each trial initialized a fresh
board with one untimed post, then started the writers together. Times in ms
are medians of four per-trial statistics except Worst, the slowest
individual call across all four runs.

| Writers × adds each | Strategy | Batch | Call p50 | Call p95 | Worst |
|---|---|---:|---:|---:|---:|
| 1 × 16 | Direct | 435 | 25 | 35 | 44 |
| 1 × 16 | Shared budget | 430 | 23 | 38 | 38 |
| 16 × 1 | Direct | 1,255 | 454 | 1,255 | 1,359 |
| 16 × 1 | Shared budget | 387 | 201 | 386 | 674 |
| 16 × 4 | Direct | 2,469 | 32 | 1,912 | 2,851 |
| 16 × 4 | Shared budget | 1,707 | 410 | 503 | 1,500 |

With 16 observations the nearest-rank p95 is the maximum. Batch time runs
from the first call start to final completion. Each call includes all
waiting, insert, commit and close time. In repeated writes, a thread can
rapidly reacquire SQLite while others wait. A mutex changes that
distribution. Python's lock does not promise FIFO ordering. The direct and
shared single-writer batches overlapped substantially. These short runs
do not establish a general speedup, fairness or a production limit.

## Timeout and refusal checks

One external connection held `BEGIN IMMEDIATE` while two collections on
the same store each attempted a write. Both calls failed, no blocked
ticket appeared, a reader saw the original row and a write on another
file completed within 41 ms. A fresh write succeeded after release.

| Strategy | First failure | Second failure | Native SQLITE_BUSY errors |
|---|---:|---:|---:|
| Direct | 5.006 s | 5.008 s | 2 |
| Naive | 5.007 s | 10.014 s | 2 |
| Shared budget | 5.000 s | 5.006 s | 1 |

The local timeout raises `sqlite3.OperationalError` before starting a
transaction. It lacks SQLite's native `sqlite_errorcode` and
`sqlite_errorname`. Code inspecting those attributes could behave
differently. The installed test also runs 16 writers across two store
objects for the same file and checks exact IDs. A trigger ignoring an insert
must still produce the normal failure, release the lock and leave no row.

## Recommendation

Keep this experimental until the local busy outcome is explicit. The
smallest candidate is one instance lock around the existing SQLite write,
with a shared acquisition budget, guaranteed release on failure and no
change to reads. Document local timeout semantics first. Test forked
workers inheriting an acquired lock and compare another filesystem before
enabling it by default. Retain the existing HTTP refusal boundary. Waiting
inside a write already occupies a callback slot, so a local timeout must
never imply that the handler did not start. Measure a full [overload
drain](sustained.md#file-backed-control) with this variant before claiming
a service-level gain.

## Repeat

Use an isolated Linux environment with Hug installed, an existing scratch
directory on the intended filesystem and a new output filename.
`--smoke` runs one rotation without the external contention check.

```sh
mkdir -p target/storage-disk
taskset -c 4,5,20,21 python -IB benchmarks/storage_lock.py \
    target/storage-disk target/lock.json.gz
HUG_TEST_STORAGE_LOCK=1 python -IB -m unittest discover -s tests \
    -p test_storage_lock_benchmark.py
```

The [raw report](results/linux-storage-lock.json.gz) contains source
digests, settings, per-ticket monotonic timings and timeout outcomes.
The tests independently recalculate the measured summaries, check
non-overlap while the instance lock is held and reject missing tickets.
