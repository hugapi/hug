# SQLite lock waits and commit time

A separate control for the [overlapping board trial](board_overlap.md)
runs the installed board writer directly. All 2,304 measured calls produced
one matching row each when reopened. **Eight writers spent up to 3.23 s
entering a single write transaction.** Most long waits came at startup.
Across the nine parallel trials, 62 of the 64 waits over 100 ms were a
thread's first submission. A writer could repeatedly reacquire the database
while its peers waited. This tight loop has no network delay or think time.

## Results on local Btrfs

Each cell shows the median of three trial statistics. Times in milliseconds
except the last column, which gives seconds for 128 writes. All modes used
FULL synchronization.

| Writers | Journal | BEGIN p50 | BEGIN p95 | Commit p50 | Close p50 | Callback p95 | Batch s |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | Default DELETE | 0.017 | 0.034 | 19.014 | 0.022 | 21.282 | 2.469 |
| 1 | WAL | 0.004 | 0.010 | 10.121 | 5.641 | 21.059 | 2.300 |
| 1 | WAL + idle connection | 0.003 | 0.006 | 5.572 | 0.016 | 9.800 | 0.823 |
| 8 | Default DELETE | 0.022 | 329.001 | 15.613 | 0.033 | 346.058 | 2.583 |
| 8 | WAL | 0.003 | 103.474 | 5.438 | 0.016 | 111.432 | 1.131 |
| 8 | WAL + idle connection | 0.003 | 128.524 | 6.450 | 0.016 | 135.166 | 1.357 |

With one writer, WAL saved commit time while adding work on connection
close. Keeping one connection idle across the batch reduced both costs.
With eight writers, another connection may already be open. The extra
connection provided no consistent benefit there. Its parallel batches
ranged from 0.821 to 2.550 seconds. The largest BEGIN waits across parallel
runs were 3.231 s with DELETE, 1.330 s with WAL and 2.431 s with WAL plus
the idle connection.

Keep the existing defaults while testing a bounded first-in, first-out
writer queue. Compare **time from submission**, including queue wait, and
the slowest writer under overload. Require explicit rejection before a
write starts, accurate outcomes after it starts and no automatic replay.
If exploring longer-lived connections, include shutdown, concurrent
readers, checkpoint costs and crash recovery. These timings alone cannot
establish the cause of every stall or equivalent recovery behavior.

## Method

The [driver](storage_commit.py) creates a fresh database for every trial and
loads [the board](../examples/board/board.py) from its disposable working
directory. A temporary connection factory in the benchmark process
instruments the installed [SQLite adapter](../python/_hug_dev/store.py).
Nothing changes in the package. The default condition leaves SQLite settings
alone. WAL conditions set journal mode on the disposable database and
synchronous FULL on each writer connection. The driver checks DELETE or WAL,
FULL (2), and records the busy timeout (5,000 ms here) and autocheckpoint
threshold (1,000 pages).

An untimed first post creates the schema. Each timed post opens a new
connection. The idle control also holds a separate connection after a
completed read with no open transaction. Threads start together, each
taking every Nth ticket for N writers. The driver measures wall time
inside `BEGIN IMMEDIATE`, successful transaction context exit and connection
close. These include scheduling and SQLite work. BEGIN includes lock wait.
Percentiles use nearest rank. Batch time runs from the first callback start
to the last callback end plus the idle connection's final close where
applicable (median 7.5 ms). A read-only reopen checks all message and
email pairs, including the seed. There is no HTTP, request queue, retry
or concurrent reader workload.

The recorded run used Python 3.12.16, SQLite 3.54.1 and the same installed
Hug 3.0.0a2 environment and disk as the board trial. It ran on a shared
host around 18:56 UTC on 2026-12-25, overlapping a planned Rust build
window. Whole-host CPU use including this benchmark ranged from 6% to 26%
across trials, excluding idle and I/O wait. Other disk and CPU use was
uncontrolled. The three rotations provide exploratory evidence only.

## Reproduce

Use an isolated environment with the Hug wheel installed, two physical
cores and their SMT siblings on Linux, and a scratch directory on the
intended filesystem. Pass a new report path. Add `--smoke` to check six
short cases first.

```sh
mkdir -p target/storage-disk
taskset -c 4,5,20,21 python -IB benchmarks/storage_commit.py \
    target/storage-disk target/storage-trial.json
python -IB -m unittest discover -s tests -p test_storage_commit_benchmark.py
```

The [compressed JSON report](results/linux-storage-commit.json.gz) retains
source digests, settings, aggregate CPU use, ticket numbers and per-call
monotonic timestamps in nanoseconds relative to the trial. The test
recomputes phase metrics and checks the trial matrix and ticket coverage.
