# Check local profiles against actual writes

A protected form reported four unknown writes after four completed POSTs.
Only one submission reached its handler. The identity check had moved the
response observation into the blocking worker, where dropping it counted
as losing the HTTP response. This happened even when the client received
the whole response.

The [shared blocking path](../crates/hug-python/src/web/admission.rs) now
keeps the observation on the HTTP future while the worker holds the execution
slot. It records identity separately from the action callback. The same
exercise now reports **zero false abandonments and zero unknown writes**.

## Installed checks

Run the [outcome tests](../tests/test_profile_outcomes.py) against an
installed wheel with loopback available. These tests use registered
routes, separate HTTP connections and Hug's optional local JSONL export.

```sh
python -IB -m unittest discover -s tests -p 'test_profile*.py'
```

For the [protected form](../tests/test_form_identity.py), the client
received a denied GET and a successful GET. POSTs exercised invalid input
(400), another account (403), provider failure (500) and success (200).
The application's independent write log recorded only the successful call.

| Route | Completed | Earlier abandoned | Corrected abandoned | Earlier unknown writes | Corrected unknown writes |
| --- | ---: | ---: | ---: | ---: | ---: |
| GET /cost | 2 | 2 | 0 | 0 | 0 |
| POST /cost | 4 | 4 | 0 | 4 | 0 |

The corrected POST summary has five admission observations, four identity
checks, two bindings and one handler callback. A successful protected form
can enter admission twice. In this sample only the successful submission
needed a slot for the action. Neither the identity nor the input appears
in the exported timings.

## Which calls actually ran under load?

The [capacity fixture](../tests/test_capacity.py) records starts and
commits under a lock. Each handler acknowledges its ticket on a separate
socket and waits for permission to commit. The log is in memory and
provides no evidence about durable storage.

1. Hold all 16 execution slots. Close one HTTP connection after its
   handler acknowledges entry. Keep its gate closed.
2. Submit 16 more tickets serially. Each gets 503. The live POST snapshot
   reports 16 active, 16 expired waits and one abandoned request.
3. Release the gates and submit one fresh ticket. The application
   records exactly 17 starts and 17 commits. They include the disconnected
   ticket once and none of the refused tickets.

For **33 attempts**, the final JSONL snapshot reports 32 finished requests
(16 successes and 16 refusals), 33 admission observations, 17 callbacks,
one recovery sample, no active or queued work and **one unknown write**.
Counting only finished requests would lose the disconnected client.
Counting the unknown write as a failure and retrying could duplicate it.

A separate scheduling-sensitive probe held the same 16 slots and sent 32
more tickets serially, closing each HTTP connection about 1 ms after sending.
Eight additional callers waited for refusal. After releasing the gates,
eight new writes succeeded. In this Linux run the recorder saw 40 waits,
32 cancellations, eight expirations, 24 callbacks and zero unknown writes.
Only the 16 held and eight recovery tickets appeared in the audit.
A cancelled wait contributes to queue timing even though it never finishes
the admission stage. A different host could observe a dropped request
before queue entry or after the 5 ms deadline. The installed tests avoid
asserting that particular race. [Native tests](../crates/hug-python/src/web/profile.rs)
exercise each queue exit deterministically.

## Separate admission failures from application refusals

A 503 can mean that the worker ran out of slots or that the application
could not begin a write. In the [SQLite exercise](../tests/test_busy_storage.py)
we held an exclusive lock while submitting a form. The handler raised
`hug.Busy` before writing. After rollback, one deliberate submission
created one row. Both POSTs entered page execution without a queue wait.

The added `capacity_refused` counter measures the decision at admission.
The original `refused` counter continues to count completed 503 responses.
These were the final POST counts in both the terminal and JSONL export.

| Trial | Requests finished | Refused | Capacity refused | Recovery samples |
| --- | ---: | ---: | ---: | ---: |
| Sixteen held slots plus excess requests | 32 | 16 | 16 | 1 |
| SQLite lock then deliberate resubmission | 2 | 1 | 0 | 0 |

In a separate burst, we held 16 writes, opened 32 additional HTTP
connections and sent all 32 POSTs before reading any responses. All
returned 503 and `capacity_refused` reached 32. Only eight entered the
queue and expired. The other 24 found the queue full. No unknown writes
appeared and the audit contained only the original 16 tickets.
The exact split depends on how quickly clients submit work.

A high `refused` count alone is insufficient evidence for adding workers.
Even on a quiet worker, other causes of HTTP 503 remain possible. Earlier
exports lacking `capacity_refused` cannot establish the split.

## HOPE 323 coverage and remaining limits

- [Local profiles](../docs/profile.md) separate startup, routing, admission,
  binding, callback, serialization and rendering. The new identity timing
  covers the protected form's separate provider call. Python attachment and
  framework work remain inside these worker timings. Page rendering can
  include table reads. Overlapping distributions cannot establish time
  spent exclusively in business logic.
- The [recorder](../crates/hug-python/src/web/profile.rs) groups by method
  and registered route, bounds each timing window at 1,024 samples and
  exports aggregates only on request. [Privacy checks](../tests/test_profile_privacy.py)
  cover output files and redaction. Local aggregates cannot trace individual
  requests. The export has no OpenTelemetry bridge.
- A dropped future may reflect client loss or server cancellation.
  Timeout and abandonment on a POST are conservative reasons to investigate.
  Even a lost identity check can run provider code. A successful handoff
  to the HTTP server cannot confirm network delivery. Reconcile consequential
  effects in application records before retrying.
- [Instrumentation costs](../benchmarks/profile.md) cover disabled,
  local and exporting modes on a simple JSON route. The cost of profiling
  protected forms has not been isolated. [Sustained overload](../benchmarks/sustained.md)
  covers asset availability, refusals, memory and recovery. Per-route
  peaks cannot reconstruct simultaneous worker pressure. The
  [server comparisons](../benchmarks/http.md) include the same FastAPI
  application on Granian and Uvicorn. They do not establish a comparative
  advantage for the guarded form or the gated workload here.

Each trial used an isolated Linux x86-64 CPython 3.12 installation of Hug
3.0.0a2, protocol 23. With identity tracking fixed, the two original
outcome tests passed five successive runs pinned to one CPU. With the
capacity counter added, all eight profile tests and four queue, capacity
and SQLite refusal tests passed. Windows and macOS remain unverified in
this trial.

| Build | Local wheel SHA-256 |
| --- | --- |
| Earlier | `0599590a69f5b6c82b717e5a0bc4f22c1d2bbe96991749b5ad1a192ca442a800` |
| Identity fixed | `639de8cde60aed7b6fc446275f3eec8d72ebf21f65840e67cb45d447f67cdffc` |
| Capacity counter added | `1a702116a2992a6dacc9b33e1e658181112c7218d51fef44a8d200e890b9e561` |
