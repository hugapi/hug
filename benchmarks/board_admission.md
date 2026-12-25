# What happens to the draft when the board is busy?

In 18 local HTTP trials, **2,096 submissions were confirmed and committed
exactly once. All 208 refusals preserved the email and message and left
no row.** A separate blocked-writer rehearsal verified a deliberate later
submission and denial when a queued member lost access.

The [experiment](board_admission.py) changes only a disposable copy of the
[board](../examples/board/board.py). Keep admission opt-in. The queue made
WAL with short-lived connections substantially worse at this load. A useful
first product change would be a form-level temporary failure that preserves
the draft without requiring the contested table to render.

## Results

Eight logged-in sessions submitted 128 distinct messages per run, scheduled
at 120/s. Each cell combines three fresh databases. All tickets eventually
dispatched, including late ones. Timings are median trial p95 values in ms.
A dash means the outcome never occurred. Queue measures the wait inside
the app for accepted writes. Dispatch measures delay from the scheduled
time until a client session sent its request. Saved and busy run from that
scheduled time through verification. Parentheses show the separate p95
from actual dispatch through verification.

| SQLite | Gate | Saved | Busy | Dispatch | Queue | Saved ms | Busy ms |
|---|---|---:|---:|---:|---:|---:|---:|
| DELETE | Direct | 384 | 0 | 1,523 | 0 | 1,877 (830) | – |
| DELETE | FIFO | 377 | 7 | 1,569 | 45 | 1,800 (750) | 634 (633) |
| WAL | Direct | 384 | 0 | 1.78 | 0 | 19.17 (18.69) | – |
| WAL | FIFO | 183 | 201 | 1.14 | 62.15 | 83.99 (83.25) | 12.43 (11.59) |
| WAL + idle | Direct | 384 | 0 | 2.31 | 0 | 17.83 (17.19) | – |
| WAL + idle | FIFO | 384 | 0 | 1.89 | <0.01 | 12.17 (10.41) | – |

DELETE frequently fell behind the offered schedule even when every
submission eventually succeeded. The short-lived WAL cases are consistent
with [last-connection close costs](storage_commit.md) when only one writer
runs. A worker-lifetime connection without an active read transaction kept
WAL open in the idle cases. Its median shutdown close took 11.14 ms direct
and 11.10 ms with FIFO, outside request timings. All cases checked FULL
synchronization on a fresh connection. These short trials on shared Btrfs
storage with 10–25% aggregate CPU use do not establish production capacity,
checkpoint behavior under long runs or crash recovery.

## Authority and transaction boundaries

The staged app explicitly binds one queue to its single SQLite file.
Direct runs bypass the queue. FIFO admits four calls including the active
one and refuses excess work before calling the original writer. The caller
waits on a condition, keeping the original synchronous callback thread,
actor and context marker. It opens no transaction before its turn. The
original writer owns its connection, transaction and close. A failure or
denial releases the slot. Each permitted turn rechecks membership in the
synthetic application's current member list. That check depends on unique
fixture identities. It cannot establish a general permission model or close
a race between a policy change and a later commit.

Both DELETE and WAL with idle connection passed this rehearsal.

1. Hold an external SQLite writer. Let one member enter the writer and
   another queue behind it. Set capacity to two.
2. Refuse a third submission. Check the same hidden fields and retained
   email and text, a visible correction, a public table and no success.
3. Revoke the queued member and release the lock. Require one confirmation,
   HTTP 403 for the former member and exactly one new row.
4. Submit the retained values once using the original session. Confirm
   the resulting two rows again after shutdown.

No automatic retry occurs. The timings use ordinary POST and redirect GET
with the [HTML checks](board_html.md). They do not exercise a browser,
enhanced submissions, cross-process fairness or cancellation while queued.
Waiting occupies a callback thread. Independent processes or a second
gate for the same file would bypass this ordering. Do not hold a database
transaction while waiting or blindly move request-scoped logic to a worker
thread.

## A refusal can still wait for the database

The existing `hug.InputError` mechanism produces HTTP 400 and marks Text
invalid, even though the text was valid. It also renders a fresh page.
The seven DELETE refusals took 7–1,134 ms after dispatch.

In an additional diagnostic outside the timed archive, set capacity to one
and mark the instant just before raising the busy correction. Hold an
external DELETE-mode transaction for 350 ms beyond observing the marker.
With `BEGIN IMMEDIATE`, the second client's busy page arrived after 3.9 ms,
while the lock was still held. With `BEGIN EXCLUSIVE`, the marker was
visible within 2.7 ms, but the page arrived only after 533.4 ms. Both runs
saved only the first writer. This isolates the response's dependence on
read access after refusal. It does not assign every observed delay to a
specific lock.

Explore a temporary form-level response with explicit draft retention,
keyboard-focusable status and deliberate resubmission. Avoid a fresh table
read on that path. Distinguish a known refusal before the write from an
unknown outcome after dispatch. The application must be able to justify
any claim that nothing changed.

## Repeat

Use the isolated installed Linux wheel and client dependencies from the
[overlap trial](board_overlap.md). Choose a fresh output path and verify
the scratch mount. Add `--smoke` for the two rehearsals and one short run
per case.

```sh
mkdir -p target/board-disk
export HUG_PYTHON="$(command -v python)"
taskset -c 4,20 python -IB benchmarks/board_admission.py \
    wheelhouse/hug-*.whl target/board-disk target/board-admission.json.gz \
    --server-cpus 5 21
python -IB -m unittest discover -s tests -p test_board_admission_benchmark.py
```

The [raw report](results/linux-board-admission.json.gz) contains source
digests, environment, rehearsal outcomes, committed IDs, worker traces and
client samples. Each sample records ticket, dispatch lag and completion
time relative to due time in ns, then status. Worker times use a separate
monotonic origin. The audit checks exact identities, FIFO order and no
overlapping writes in bounded runs.
