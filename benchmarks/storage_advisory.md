# A short local wait before SQLite arbitration

A 250 ms advisory mutex improved every paired 16-writer batch in this
experiment. On Btrfs the median burst finished in **475 ms**, compared
with 1,311 ms for ordinary SQLite arbitration. Every blocked caller
received SQLite's native busy error. In a backlog, median individual
calls still became slower. Keep this an experiment until the full HTTP
path has been measured.

## One attempt, including on a local miss

The [driver](storage_advisory.py) extends the
[per-store mutex control](storage_lock.md). A temporary subclass in an
isolated process attempts to acquire a store-local lock for up to 250 ms.
If the process ID differs from the creator's, it skips the lock entirely.
Every caller proceeds to a single `BEGIN IMMEDIATE`, including those who
miss the lock. Callers that acquire the mutex hold it through transaction
exit and connection close. The database remains the authority when writes
overlap.

The probe subtracts elapsed time from the normal 5,000 ms SQLite wait,
rounding down to whole milliseconds with a floor of zero. It applies that
budget to the first acquisition and restores 5,000 ms after success. A
zero budget still allows one immediate attempt. This is not an overall
write deadline. The test retains the application's validation, insertion
and close behavior, DELETE journaling, FULL synchronization and separate
connection per writer. There is no replay, public configuration change
or process-wide path registry.

## Paired results

Each cell combines four alternating-order pairs. Each starts with a fresh
database and one untimed seed. The [commit harness](storage_commit.md)
times the whole board call including waiting and close. All 1,536 measured
posts matched the exact ticket and email pairs after a read-only reopen.
Times in milliseconds are medians of the four batch durations or the four
per-batch nearest-rank percentiles. Fallback counts include only advisory
calls that continued to SQLite without acquiring the mutex.

| Storage | Writers × adds | Batch direct → advisory | Call p50 direct → advisory | Call p95 direct → advisory | Fallback |
|---|---|---:|---:|---:|---:|
| tmpfs | 1 × 16 | 1.58 → 1.62 | 0.082 → 0.089 | 0.218 → 0.188 | 0/64 |
| tmpfs | 16 × 1 | 204.87 → 2.61 | 8.67 → 1.41 | 204.43 → 2.32 | 0/64 |
| tmpfs | 16 × 4 | 230.54 → 9.20 | 0.14 → 2.10 | 104.54 → 2.43 | 0/256 |
| Btrfs | 1 × 16 | 408 → 488 | 25.72 → 29.22 | 35.12 → 38.84 | 0/64 |
| Btrfs | 16 × 1 | 1,311 → 475 | 511 → 180 | 1,311 → 475 | 18/64 |
| Btrfs | 16 × 4 | 2,143 → 1,897 | 24 → 247 | 1,651 → 1,263 | 25/256 |

For a 16-call batch p95 is the maximum. The Btrfs single-writer result
was noisy. Within pairs the advisory batch took −19.80, −9.35, +169.52
and +8.94 ms relative to direct. Transaction exit accounted for 168.79 ms
of the largest difference. The median paired duration ratio was 0.999.
This small sample cannot establish neutral single-writer cost. On tmpfs
the median paired ratio was 1.041 for very short serial batches.

## Failure and process checks

- An external `BEGIN IMMEDIATE` blocked two callers using separate
  collections on the same store. On both filesystems every direct and
  advisory writer failed after 5.004–5.008 s. Both advisory failures per
  filesystem had native `SQLITE_BUSY` code 5. The mutex holder had
  4,999 ms of SQLite wait left and the other caller had 4,749 ms. Neither
  added a row. A reader saw the seed, a different database accepted a write
  during contention and both stores remained usable after release.
- In each fresh process the parent held the local mutex during a fork
  before starting any client threads, with no open SQLite connection.
  The child observed the changed PID, skipped the mutex and committed
  once. The parent confirmed that row. Descendants using the inherited
  store always bypass the lock. This check says nothing about forking
  with live handles or other threads.
- The [installed test](test_storage_advisory.py) forces a mutex miss when
  SQLite is free. It verifies one transaction attempt, the restored busy
  timeout and a single stored row. Offline tests recompute phase metrics
  and check timed fallback, overlap and failure metadata.

## Recommendation and limits

Try this as a temporary installed candidate in the
[file-backed HTTP control](sustained.md#file-backed-control), specifically
checking time to refusal, drafts, subsequent requests and sibling stores.
Measure the normal uncontended path separately, including any extra
PRAGMA calls. The mutex provides neither FIFO ordering nor a cap on
waiting callers. A bypass may overtake a waiter. A faster batch can mask
a slower median call. No evidence here establishes 250 ms as optimal.

Both reports use one shared Linux host, Python 3.12.16, SQLite 3.54.1 and
the same installed Hug protocol 22 store. Aggregate CPU use ranged from
11% to 44% across short, uncontrolled trials. The
[tmpfs](results/linux-storage-advisory-tmpfs.json.gz) and
[Btrfs](results/linux-storage-advisory-disk.json.gz) reports record
identical source digests and settings, plus individual monotonic times,
fork results and blocked caller outcomes.

## Repeat

Run from the checkout in an isolated Linux environment with Hug installed.
Check the scratch filesystems and choose new output paths. The controls
fork before starting client threads. Add `--smoke` for one rotation
without the external lock trial.

```sh
mkdir -p target/storage-disk
taskset -c 4,5,20,21 python -IB benchmarks/storage_advisory.py /tmp target/memory.json.gz
taskset -c 4,5,20,21 python -IB benchmarks/storage_advisory.py target/storage-disk target/disk.json.gz
HUG_TEST_STORAGE_LOCK=1 python -IB -m unittest discover -s benchmarks -p test_storage_advisory.py
```
