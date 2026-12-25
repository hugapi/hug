# Sustained overload, queues and process retention

Can a single worker refuse calls under sustained overload, drain every
accepted write and return to idle without keeping extra processes? This
extends the [short retention windows](retention.md) and the
[60-second overload test](overload.md) with local route profiles, raw
client outcomes, per-second process samples and a control for the
application's ticket history.

## Reproduce on Linux

Use Python 3.11 or newer and a dedicated virtual environment containing a
matching Hug wheel. The scripts need standard library modules and access to
the test processes' Linux procfs entries. Use an isolated host if possible.
Pick a CPU set appropriate to that host. Run from the repository root with
fresh output paths. All requests and callback gates use loopback. The
profile exports to a local temporary file.

```sh
taskset -c 4,5,20,21 python -IB benchmarks/sustained.py smoke.json.gz --smoke
python -IB benchmarks/verify_sustained.py smoke.json.gz
taskset -c 4,5,20,21 python -IB benchmarks/sustained.py profile.json.gz
taskset -c 4,5,20,21 python -IB benchmarks/sustained.py dev.json.gz --dev
python -IB benchmarks/verify_sustained.py profile.json.gz
python -IB benchmarks/verify_sustained.py dev.json.gz
```

The main [driver](sustained.py) takes about 14 minutes for two fresh
profiled workers. The shorter development control adds about three minutes.
The [verifier](verify_sustained.py) checks reports offline. Archive digests
identify measured files and cannot authenticate their origin.

## What the controls isolate

Each pair runs bounded history first and growing history second. Both use
the same [application](retention.py), keeping exact started and committed
ticket numbers. A bounded audit clears both lists after each round. The
growing arm retains every ticket and advances its read offset. Each audit
returns only the new entries. No forced garbage collection or allocator
trimming occurs. A maximum of 96 held writes per profile arm makes this a
small control for application memory.

For each worker, warm up for two seconds with 150 quotes and 150 CSS reads.
Hold all 16 Python callback slots on distinct socket gates. At 150 scheduled
requests per second cycle through a typed quote, a static stylesheet and
a new write. Every quote and excess write must return the explicit 503
refusal before invocation. Every asset must return exactly the expected
CSS. Each probe uses its own connection and is never retried.

After the scheduled requests complete, release the held writes and measure
until all 16 HTTP responses and a fresh quote have been checked. This
recovery interval includes release signaling and checking responses in
ticket order. Require the exact expected starts and commits on the same
PID. Leave two seconds idle between rounds. Recheck for late work after
the final quiet period. Writes are synthetic in-memory audit entries.

- **Profile with local JSONL export** runs six 60-second saturation windows
  per worker and 30 more quiet seconds. On Linux the CLI executes the
  worker in place. There is no second process to sum into the worker RSS.
- **Development control** runs three 20-second windows per worker and 15
  more quiet seconds. Track the separate supervisor and its worker. This
  shorter run checks supervision and cleanup. Use [matched profile
  runs](profile.md) for instrumentation costs.

### Interpreting the data

`during` samples the processes once per scheduled second. `full` follows
the last probe before release. `drained` follows response and audit checks.
`idle` follows the two-second pause and `quiet` samples once per second
during cooldown. Each records Linux `smaps_rollup` RSS, private and
anonymous KiB, approximate kernel resident high-water counters, descriptor
and thread counts, and children across tasks. Sampling runs in the client
scheduler and can affect the next dispatch. A short-lived process or memory
peak can fall between samples.

Client samples record route, result, dispatch lag and time from the scheduled
send through completion, in nanoseconds. Missed submissions have no timing
and remain in the denominator. The first attempt with eight probe threads
stopped in its second 60-second window after one unsent quote during a
roughly 55 ms stall. That window recorded 2,999 quote refusals, 3,000 write
refusals and 3,000 correct assets. The repeated runs allow 32 client threads
at the same offered rate and keep individual samples even on a missed
submission. Worker callback capacity is unchanged.

Route telemetry is cumulative and emitted at powers of two and final
pending counts. Queue depth and peak are per route and method. Adding
separate peaks would not establish a simultaneous worker-wide depth. The
server's queue deadline is independent of the client timing interval.
The verifier checks request, callback, refusal and expiration counts,
bounded stage windows, no outstanding calls at shutdown and the exact
held-ticket and late-work audits. Callback time includes the entire
intentional wait on the test gate. This fixture provides no independent
timing of application logic.

## Protocol 22 on one shared Linux workstation

The [profiled pair](results/linux-sustained-profile.json.gz) used CPython
3.12.16 and the installed Hug 3.0.0a2 wheel with SHA-256
`ea53c05e321c8ea05b48d7934e9f9d8ee7075b24cd4c3fca3a6d57cc8f73efd6`
on an AMD Ryzen AI Max+ 395. Client and server shared logical CPUs
4, 5, 20 and 21. Both arms ran for 404 seconds each.

- **All 108,000 scheduled probes counted.** Exactly 36,000 assets succeeded,
  36,000 quotes were refused and 36,000 extra writes were refused. Every
  refusal matched a queue expiration. There were no missed requests in
  the repeat, though the largest dispatch lag reached 52.52 ms.
- **All 192 held writes completed once.** Every audit found the expected
  starts and commits. No late work appeared. Profiled writes peaked at 16
  active calls. The largest per-method queue peak was three. Instantaneous
  queue readings at export were zero, illustrating why peaks and cumulative
  expirations matter. Both workers finished with zero queued and active
  requests, zero cancellations and zero unknown write outcomes.
- **Recovery** from the release signal through the checked responses and
  fresh quote took 1.52–2.13 ms. The profiler's `recovery` stage measures
  a different interval, from the first refusal to the next admission for
  that route and method. Its median was about 60 s for quotes and 62 s for
  writes because the next held write arrived after the two-second idle.
  The write callback p95 was about 60.03 s, including the gate wait.
- **Queue wait** p95 was 6.08–6.12 ms in the final 1,024-sample windows.
  The five-millisecond admission deadline determines whether a waiting
  call may start. The timer can be observed later. Across rounds, median
  client p95 refusal time for writes was 6.64 ms bounded and 6.73 ms
  growing, including dispatch delay and connection setup.

Resident memory in KiB, from 409 process samples per arm.

| History | Warm | Idle 1 | Idle 2 | Idle 3 | Idle 4 | Idle 5 | Idle 6 | Quiet 30 s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Cleared | 18,344 | 19,788 | 19,904 | 19,936 | 19,968 | 20,040 | 20,080 | 20,144 |
| Growing | 18,296 | 19,736 | 19,832 | 19,952 | 19,964 | 20,048 | 20,064 | 20,128 |

Both workers had 44 descriptors when full and 12 at every drain. Threads
peaked at 19 and 20 respectively and fell to two after cooldown. No child
processes were observed. The two audit list containers ended at 112 bytes
and 1,840 bytes respectively, excluding the integers. First-to-last idle
RSS and anonymous memory rose 292 KiB with cleared lists and 328 KiB with
growing lists. During cooldown both gained another 64 KiB RSS with unchanged
anonymous memory. Clearing the app lists did not remove the upward drift.
These observations cannot distinguish retained live objects from allocator
or runtime caches. They do not establish a memory ceiling or prove a leak.

## Development supervisor control

In the [short unprofiled pair](results/linux-sustained-dev.json.gz) all
18,000 scheduled probes reconciled, with 6,000 assets served and 12,000
refusals. All 96 held writes committed exactly once. At every one of 170
snapshots each live supervisor had its original single worker and no
grandchildren. Each worker exited on shutdown. Supervisor RSS at warmup and
at the end of cooldown matched within each arm, 7,692 KiB bounded and
7,492 KiB growing. Both supervisors finished with 11 descriptors.

The workers returned to 12 descriptors after every drain and one thread
after cooldown. Bounded idle RSS ran 19,680, 19,856 and 19,880 KiB, then
19,944 KiB after cooldown. Growing idle RSS ran 19,704, 19,828 and
19,876 KiB, then 19,940 KiB. Release through recovery took 1.58–2.36 ms.
The shorter run and different process model prevent treating these RSS
differences as isolated profiler overhead.

## File-backed control

The [SQLite pair](results/linux-sustained-disk.json.gz) extends the
development supervisor control. The preceding in-memory and profile
reports used the driver at `282ed83d`. The extension keeps the same installed
wheel, helper digests, CPU affinity, thread limit, route mix, history order
and round schedule. Use an existing directory on the intended storage
device. The recorded scratch directory was on Btrfs.

```sh
mkdir -p target/overload-disk
taskset -c 4,5,20,21 python -IB benchmarks/sustained.py disk.json.gz \
    --dev --disk target/overload-disk
python -IB benchmarks/verify_sustained.py disk.json.gz
```

Each released writer appends its ticket to a typed Hug SQLite collection
before entering the in-memory audit lock. This allows the 16 writes to
compete for the database. Each arm has a fresh file. The first release
includes creating the schema. After shutdown the driver reopens the file
read-only, checks every collection and integer payload and compares all
ticket IDs with the expected range. No refused ticket may appear. This
checks orderly shutdown and reopening, without simulating power loss.

All 96 released writes appeared exactly once across the two reopened
databases, 48 per file. Every one of 12,000 excess callbacks was refused
and all 6,000 asset reads succeeded. Release through confirmation of all
16 writes and the next quote took **1.063–1.266 seconds**, compared with
1.58–2.36 milliseconds in the in-memory development pair. This includes
SQLite contention and commit time. The check does not isolate how early
a quote could succeed while some writes were still draining.

Bounded idle RSS was 23,948, 24,384 and 24,488 KiB, then 24,552 KiB after
cooldown. Growing idle RSS was 23,872, 24,264 and 24,332 KiB, then 24,396
KiB. Both workers returned to 12 descriptors after every drain and one
thread after cooldown. Every supervisor snapshot showed one worker and
no grandchildren. Supervisor RSS at warmup and cooldown matched in each
arm, 7,816 KiB bounded and 7,616 KiB growing. The file-backed runs had
higher host load and ran after the in-memory pair. Compare longer reversed
pairs and the [separate lock and commit checks](storage_commit.md) before
attributing memory growth or changing persistence settings.
