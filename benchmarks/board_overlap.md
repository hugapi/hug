# Do overlapping board writes survive a restart?

All 7,055 dispatched writes across 18 local trials produced a verified
confirmation and exactly one matching row when SQLite reopened after worker
shutdown. **The disk-backed trial missed its offered load at every rate.**
Of 6,300 tickets scheduled there, 5,545 never left the client. These were
missed deadlines with busy sessions, distinct from server refusals or lost
writes. The disk run exited unsuccessfully and its report is preserved.

| Storage | Scheduled/s | Scheduled | Verified and stored | Unsent | Overlapping client tickets (peak) | Overlapping callbacks (peak) |
|---|---:|---:|---:|---:|---:|---:|
| tmpfs | 50 | 300 | 300 | 0 | 0 (1) | 0 (1) |
| tmpfs | 400 | 2,400 | 2,400 | 0 | 0 (1) | 0 (1) |
| tmpfs | 600 | 3,600 | 3,600 | 0 | 1,437 (4) | 39 (2) |
| Btrfs | 50 | 300 | 241 | 59 | 237 (8) | 237 (8) |
| Btrfs | 400 | 2,400 | 261 | 2,139 | 261 (8) | 261 (8) |
| Btrfs | 600 | 3,600 | 253 | 3,347 | 253 (8) | 253 (8) |

Count each interval intersecting at least one peer once. Touching endpoints
are disjoint. Peak is the largest simultaneous count across three runs.
Client intervals cover dispatch through HTML verification. A wrapper around
the actual [board](../examples/board/board.py) writer records monotonic
start and end times in memory, then flushes the trace at worker shutdown.
The two clocks are analyzed independently. Overlapping callback lifetimes
include waiting. SQLite serializes writers with `BEGIN IMMEDIATE`.

## Where did time go?

Median of three per-run p95 values, in milliseconds. Latencies describe
dispatched successes only. Columns overlap and cannot be added.

| Storage | Scheduled/s | Due to dispatch | Board callback | Body received to verified | Due to verified |
|---|---:|---:|---:|---:|---:|
| tmpfs | 50 | 0.052 | 0.524 | 1.625 | 4.052 |
| tmpfs | 400 | 0.002 | 0.162 | 0.797 | 1.880 |
| tmpfs | 600 | 0.769 | 0.539 | 0.877 | 4.155 |
| Btrfs | 50 | 305.788 | 556.936 | 1.606 | 1,067.344 |
| Btrfs | 400 | 1,665.793 | 1,055.091 | 1.625 | 1,949.195 |
| Btrfs | 600 | 1,781.666 | 1,156.835 | 1.634 | 2,054.889 |

At 600/s on tmpfs, client HTML checks consumed a substantial fraction of
the 1.67 ms scheduling interval. Client overlap alone would overstate write
contention. On Btrfs even the lightest schedule had long callback waits.
A separate exploratory control timed 100 sequential direct calls after
one initialization write per fresh database. A Python SQLite connection
subclass timed the successful transaction exit around `super().__exit__`.
On Btrfs median exit took 15.595 ms of a 16.004 ms median callback, with
97.4% of total callback time spent exiting transactions. On tmpfs the
medians were 0.007 and 0.062 ms. This control excludes HTTP and concurrent
lock waits. Only the aggregate control results were retained.

The [commit study](storage_commit.md) separates lock acquisition and
transaction exit. The [mixed storage trial](storage_http.md) observed
partly committed bursts in a separate overload application. Keep the disk
path in release trials and measure HTML verification on a separate client
core before inferring capacity.

## What can another reader see between commits?

The [installed board check](board_overlap_check.py) passed three times on
tmpfs and three times on Btrfs with CPython 3.12.16 and the Linux x86-64
3.0.0a2 wheel with SHA-256
`42d3b4874177d4259b642ef18edb78d6d3a9d030030e1b0f9f3e96ca73fa2a6a`.
Run from the checkout using an environment with just the installed Hug wheel.
Choose a writable `TMPDIR` on the filesystem of interest.

```sh
python -IB benchmarks/board_overlap_check.py -v
```

A disposable copy of the example uses a SQLite connection subclass to pause
after each of two inserts inside the normal transaction. The requests use
separate form sessions on the installed `hug dev` server. A fresh reader
checks both the whole page and the independent table at each step.

| Transaction state | Visible messages, newest first |
|---|---|
| Post 1 committed, post 2 inserted, post 3 entered `BEGIN IMMEDIATE` | 1 |
| Post 2 committed, post 3 inserted | 2, 1 |
| Both submissions confirmed | 3, 2, 1 |
| Original board restarted without the probe | 3, 2, 1 |

SQLite trace and insert markers control the sequence. Timeouts bound
failures. All submissions returned 303 and each sender saw one confirmation
with only their own email. Reader responses contained no sender email.
After shutdown a read-only SQLite connection verified every email and
message pair exactly once. The requests overlap and the commits serialize.
This local correctness test leaves throughput, comparative load, and
power-loss recovery open.

## Repeat the trial

Use an isolated Linux environment with the supplied Hug wheel, aiohttp
3.14.5 and psutil 7.2.2 installed. The recorded host ran Python 3.12.16
and SQLite 3.54.1 on an AMD Ryzen AI Max+ 395. Choose distinct physical
cores for client and server. Here each pair contains SMT siblings. Choose
a fresh output path and an existing writable temporary directory on each
filesystem. Check the mount before running.

```sh
export HUG_PYTHON="$(command -v python)"
TMPDIR=/tmp taskset -c 4,20 python -IB benchmarks/board_overlap.py \
    wheelhouse/hug-*.whl memory.json.gz --server-cpus 5 21
mkdir -p target/board-disk
TMPDIR="$PWD/target/board-disk" taskset -c 4,20 python -IB benchmarks/board_overlap.py \
    wheelhouse/hug-*.whl disk.json.gz --server-cpus 5 21
python -IB -m unittest discover -s tests -p test_board_overlap_benchmark.py
```

The [driver](board_overlap.py) checks installed Python, CLI and native
bytes against the supplied Linux wheel. The recorded Hug 3.0.0a2 wheel
SHA-256 was `c8e125c8b4b92fe53b58050b786c8c651ab628b5b8be25955a5d4a1a18946194`.
Each filesystem ran three rotations of 50, 400 and 600 scheduled writes/s
for two seconds each, with a fresh `hug dev` worker and 203 seeded rows
per trial. Eight sessions across two members log in before timing. No
write warmup. Each slot can issue one pending POST followed by its 303
destination GET. It waits for validated feedback before reuse. Late slots
can catch up until the window closes, then outstanding requests drain.
The client never retries.

This uses the [protected HTML board](board_html.md) and its
[write checks](html_writes.py), including origin, cookies, CSRF, retained
email, cleared and focused text, confirmation, public rows and pagination.
After shutdown the audit checks the intact seed, UTC timestamps and exact
email and message pairs in a read-only connection.

[Memory report](results/linux-board-overlap.json.gz) and
[disk report](results/linux-board-overlap-disk.json.gz) retain hashes,
ticket IDs, timings and outcomes. Each sample is dispatch delay and elapsed
time in ns plus status, or null for unsent tickets. Body arrival is relative
to scheduled time. Callback triples contain ticket, start and end in ns
relative to the first callback. The test recomputes the archived summaries
and matches all dispatched IDs to callback and commit IDs.
