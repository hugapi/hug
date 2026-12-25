# SQLite admission under mixed HTTP traffic

**Keep direct SQLite writes.** A 250 ms advisory lock shortened the median
time to confirm all 16 writes from 1,047 to 507 ms. During the same bursts,
p95 latency for successful reads rose from 19 to 230 ms, and refused reads
increased from 14 to 22 out of 480. All four pairs showed slower read tails.
The lock improved one part of the application at a cost to other users.

## User-visible results

Each strategy used four fresh workers and twelve bursts in total. Times
below are pooled milliseconds. A read includes client scheduling delay,
connection setup and the response body. Each write confirmation includes
the checked ticket and media type. The 16 writers enter a controlled wait
before release, so the full request time includes about one intentional
second.

| Sample | Count per strategy | Direct median | Advisory median | Direct p95 | Advisory p95 |
|---|---:|---:|---:|---:|---:|
| Serial POST, including first schema creation | 64 | 16.42 | 28.54 | 37.63 | 37.53 |
| Held POST from issue to reply | 192 | 1,348 | 1,202 | 2,065 | 1,619 |
| Held POST from release to reply | 192 | 346 | 201 | 1,063 | 616 |
| Release to final write confirmation | 12 | 1,047 | 507 | 1,365 | 915 |
| Successful scheduled read | 466 direct, 458 advisory | 1.35 | 1.60 | 19.17 | 229.94 |
| Refused scheduled read | 14 direct, 22 advisory | 6.63 | 6.66 | 6.94 | 7.02 |

Times use nearest-rank p95. With twelve releases p95 is the maximum. The
median time from release to the first successful read completion rose
from 44.52 to 107.80 ms. One successful direct read exceeded 100 ms,
compared with 66 advisory reads. The application served both old and
new snapshots. There were 464 verified reads of a partly committed burst
under direct SQLite and 204 with advisory locking.

| Pair | Median drain direct | Median drain advisory | Read p95 direct | Read p95 advisory |
|---|---:|---:|---:|---:|
| 1 | 1,260 | 910 | 20.09 | 229.93 |
| 2 | 1,047 | 597 | 2.57 | 231.62 |
| 3 | 1,047 | 506 | 2.62 | 229.55 |
| 4 | 1,047 | 320 | 2.17 | 230.61 |

Direct and advisory read dispatch lag p95 was 0.23 and 0.21 ms respectively.
The four advisory workers also reported read callback p95 between 229
and 232 ms. This places much of the delay inside the callback. The
experiment cannot separate disk latency, SQLite lock waits and thread
scheduling within it. Serial results varied on a shared host, so the
fast path needs additional measurements before making a neutral-cost claim.

## Issued tickets and admission

The [driver](storage_http.py) uses the file-backed
[overload fixture](sustained.md#file-backed-control). Each worker starts
from an empty directory. Sixteen serial writes exercise the normal path.
In each of three bursts, sixteen different held tickets must acknowledge
entry on private loopback sockets before overload begins.

- Schedule 150 additional requests over one second. Each burst must
  serve 50 assets and return 503 before invocation for 50 quotes and 50
  additional writes. Across all eight workers this accounted for 1,200
  correct CSS responses and 2,400 explicit refusals. Every refused write
  carried a distinct negative ticket within its worker.
- Release all 16 callbacks and time confirmations concurrently. Schedule
  40 reads at 25 ms intervals from release without waiting for prior reads.
  Each successful response must be the reverse of a valid prefix of final
  SQLite insertion order, containing every prior burst and no future rows.
  All scheduled requests received responses.
- The local profile must reconcile route requests, callbacks and refusals.
  Across direct workers 15 reads waited in the callback queue, 14 expired
  and one was admitted. Across advisory workers 28 waited, 22 expired and
  six were admitted. No unknown writes, deadline failures or abandoned
  callbacks were reported.
- After the final burst each app deliberately receives one already
  confirmed ticket again. Its explicit check returns the previous ticket
  without repeating storage. Each worker therefore records 65 successful
  POST callbacks for 64 distinct mutations. Reopen SQLite read-only after
  shutdown. All 512 original tickets across eight files appeared once,
  matching the application audits and final reads. No refused ticket
  appeared. This in-memory demonstration covers a completed replay in the
  same worker. It cannot deduplicate simultaneous submissions, survive a
  restart or provide framework-level idempotence.

## Does this application need a writer pool or queue?

The measured application can keep its existing callback pool and issue
one transaction per accepted write. There is no demonstrated need for a
second thread pool. More writers do not remove SQLite's single-writer
constraint. A queue adds a waiting location, an overload policy and
shutdown behavior. In the separate [bounded FIFO trial](board_admission.md)
the board returned a correct retained draft on refusal, but rebuilding the
table could still wait on the same database.

Let the application owner decide how long a user should wait, when to
offer manual resubmission and whether a durable idempotency key belongs
with the business operation. Never automatically retry a timed-out write.
A confirmed pre-invocation refusal differs from a lost reply. Keep
journal mode and synchronization unchanged unless the owner chooses a
different storage policy after evaluating backup, recovery, reader latency
and deployment constraints. This test does not justify auto-enabling WAL,
pooling connections, weakening durability or serializing all application
callbacks.

## Reproduce

Run in the checkout on Linux with Python 3.12 and local venv support.
Use a fresh output filename. The [recorded results](results/linux-storage-http.json.gz)
used SQLite 3.54.1 on Btrfs, four logical CPUs shared between clients and
server and aggregate host CPU use between 4% and 15%. The wheel SHA-256
was `43d1462658fa73b99e677cf3444012e7bcabb8e415ebd281f0e0de1a2cf4affc`.
This is an installed development-worker comparison with local profiling.
No production proxy, network or browser was involved.

```sh
mkdir -p target/storage-disk
taskset -c 4,5,20,21 python3.12 -IB benchmarks/storage_http.py \
    wheelhouse/hug-*.whl target/storage-disk target/storage-http.json.gz
python3.12 -IB benchmarks/test_storage_http.py
```

The driver builds two disposable environments offline from the same wheel.
It checks installed files against the archive before changing only
`hug/store.py` in the second environment. A pinned source digest protects
the edit. The [advisory approach](storage_advisory.md) tries the lock
without waiting first. Only on contention does it start a clock, wait up
to 250 ms and subtract elapsed time from SQLite's busy budget for a single
BEGIN attempt. It restores the normal timeout after acquisition. Forked
children skip inherited mutexes. Both variants use DELETE journaling and
the same synchronization settings. The SDK checkout is untouched.

Pairs alternate order. The report includes matched package, executable,
fixture and helper hashes. Overload samples follow the existing scheduler
format. Each held write records ticket, issue offset and confirmation
offset relative to release in ns. Scheduled reads record dispatch lag and
response time relative to due time in ns plus the returned synthetic
ticket list or null on refusal. The offline tests check the archived file.
