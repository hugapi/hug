# Reading local request profiles

From `examples/timer`, run `hug profile timer.py`. Open the printed URL
with `timer` appended and submit the form twice. Visit
`seconds?minutes=2` on the same origin to exercise the JSON route.
Use Ctrl+C to stop. This command imports a trusted registered app once.
It serves on loopback without reload. Export is off by default.
For individual HTTP requests and provider, handler and cleanup timings,
see [optional OpenTelemetry traces](telemetry.md).

Startup lines separate file resolution and script discovery, interpreter
and worker launch, application import, Python plan construction, native
plan construction and router setup. The launch estimate spans processes
using the system clock. Other stages use monotonic clocks. Gaps include
requirement checks, selection, event-loop setup and network startup.

The routing stage runs from service entry through route selection and
host and origin checks on accepted routes. Unknown paths and rejected
origins do not contribute samples. Routing is included in total time.

For JSON routes and template pages, `binding` measures typed field
conversion after parsing. Invalid typed inputs contribute a binding
sample even when they prevent admission.
Admission includes time waiting for capacity. Callback includes
interpreter attachment, providers, invocation and public result projection.
On a template page, `callback` also includes Jinja template loading and
rendering. Those operations have no separate timings.
Serialization measures creating a successful JSON response. For component
pages the page stage includes the entire blocking task, from interpreter
attachment through rendering. On a generated form, `render` times HTML generation.
On a component page it covers the requested tree or table, including
table reads. The `document` stage wraps that content in the full page.
Both stages sit inside `page`. A table fragment skips `document`.

Each attempted table read contributes one sample inside `render`. The
sample includes the reader call and row projection, ending before HTML
generation. Its stage tells you what happened.

- `table_read` counts successful reads, including empty results.
- `table_failed` counts reads that produce a failure message in place
  of the table data. The surrounding page can still return HTTP 200.
- `table_denied` counts reads that stop rendering with HTTP 403.
  If the page itself denies access before a read, no table stage runs.

Two placements of the same reader count twice when both run. A
fragment refresh counts only the selected table. A denial can leave
earlier reads in the counts even though the page was withheld. Stages
group by route and method without recording table keys or row values.

On a component page, `form_binding` measures conversion of submitted
fields inside `page`. Editing a list or rejecting a stale session before
conversion skips this stage. A conversion error stops before the action.
Each completed action call contributes one of these stages inside `page`,
including the work to project its result.

- `form_success` means the action returned successfully.
- `form_rejected` means the application returned an input correction.
- `form_busy` means the application explicitly refused the operation.
- `form_denied` means the action refused access.
- `form_failed` covers other action errors, including projection failures.

These timings stop before session updates and rendering. They group
all forms on the route. A successful callback cannot confirm that the
client received its response. A failure can follow an actual write.

A protected standalone form checks its account before showing the form
or accepting a submission. The `identity` stage measures that check,
including interpreter attachment. A successful POST has two admissions,
one for identity and another for the action. A denied identity has no
action sample. If the request disappears during the identity check,
`unknown_writes` still counts the POST because provider code can have
effects of its own.

Hug's opt-in local profiler writes a summary to standard error for each
registered route and method. For example, two completed requests to a
shipping endpoint might produce this line.

```text
hug profile POST /calculate-shipping requests=2 refused=1 capacity_refused=1 active=0 peak=1 abandoned=0 deadlines=0 unknown_writes=0 queued=0 queue_peak=0 queue_expired=0 queue_cancelled=0 total[n=2 window=2 p50=94.000us] callback[n=1 window=1 last=230.000us]
```

One request lacked worker capacity and returned HTTP 503. Only one
callback was measured. The median uses the lower of the two total times,
so it can be shorter than the single callback. Check refusals and counts
before interpreting latency.

## Counts and timings

- `requests` counts requests the worker recorded as finished, including
  errors. `refused` counts all HTTP 503 responses among them. A 503 alone
  does not identify its cause. A disconnected client may leave an unfinished
  request even if application code went on to commit a write.
- `capacity_refused` counts attempts the running worker could not admit
  because the queue was full or the wait expired. An application returning
  503 through `hug.Busy` after it acquired a slot increments only `refused`.
  Check both counters before changing worker capacity. Admission and
  response completion happen at different times, so an intermediate
  snapshot can record a capacity refusal before its HTTP response.
  Earlier version 1 exports omit this counter. Treat missing counts as
  unknown.
- `active` counts held execution slots for this method and route, including
  outstanding cleanup after a timeout. `peak` is the maximum seen. The
  native worker has separate pools for ordinary requests and streams.
  Each has 16 slots and eight waiting places.
  `recovery` measures elapsed time from the first refusal for lack of
  capacity until the next admission for the same method and route.
  It includes any idle gap until someone tries again.
- `queued` and `queue_peak` count current and peak waiters for this
  method and route. `queue_wait` samples only requests that entered
  the queue. It includes successful waits, missed 5 ms admission
  deadlines (`queue_expired`) and dropped waits (`queue_cancelled`).
  A request refused because the queue was already full has no wait
  sample. A cancelled wait cannot produce an unknown write.
- `abandoned` counts admitted response futures dropped before completion,
  including stream readers lost before the end of the body. It cannot
  distinguish a client disconnect from server-side cancellation.
  `deadlines` counts [callback timeouts](deadlines.md).
  `unknown_writes` is the sum of those two counts on POST, PUT, PATCH
  and DELETE routes. It marks requests to investigate. A POST can be
  read-only, and the profiler cannot detect responses lost after Hug
  has handed them to the HTTP server.
- `total` measures elapsed time at the server's request boundary. Network
  delivery to the client and browser rendering are outside this measurement.
  A `callback` measures the instrumented callback boundary and can include
  framework work. It does not isolate time spent in the user's Python function.
- Each named stage counts its own observations. Some requests skip stages,
  others repeat them, and concurrent requests can contribute stage timings
  before they finish. Stage timings can overlap or be nested. Do not add
  percentiles or subtract them from the total to infer missing work.
- `n` is the cumulative sample count for that stage. `window` is the number
  of samples retained, up to the latest 1,024 in recording order. A single
  observation shows `last`. Nearest-rank p50, p95 and p99 appear at 2, 20 and
  100 observations respectively. Values marked `us` are microseconds.
  Startup timings are separate from these request samples.

## Scope and cost

The recorder groups by the route literal from registration and by `GET`,
`POST`, `PUT`, `PATCH`, `DELETE`, `HEAD` or `OPTIONS`. All other methods
share the label `OTHER`. Stage labels are fixed by the framework.
The recorder receives no incoming URI, argument values, headers or
response bodies. Registered route names are visible in the output.
Keep secrets out of those names.
Startup measurements appear on stderr only. No collector is required.
The profiler suppresses framework tracebacks from application callbacks.
Python output, startup errors and application logs may still contain
sensitive information. Do not share unreviewed terminal capture.

Each worker reports at 1, 2, 4, 8 and subsequent powers of two completed
requests per route and method. When the recorder is dropped it reports any
new observations since the last line, including pending stage samples.
Abrupt termination can lose the final line. A new worker starts with fresh
counters. Compare counts within one worker, especially across reloads.

Each observed distribution retains at most 8 KiB of timing values plus
bookkeeping. Reporting sorts a temporary copy of one window at a time.
Profiling adds locking, timing and output costs. A slow stderr consumer
can delay a reporting thread. Measure normal performance with profiling off.

For [streaming responses](streams.md), `total` ends when the response
is ready, usually after the first record. The `callback` sample spans
production, including waits for a slow reader. It can finish much later.
A failure after headers cannot change the initial HTTP status.

## Save a local profile

Run `hug profile timer.py --export samples.jsonl` from `examples/timer`.
Use a new filename ending in `.jsonl` in a private directory outside
served assets. This suffix is excluded from Hug's asset types. Hug creates
the file before importing the application and refuses existing names.
If import fails the new file can remain empty. On Unix only the owner
gets read and write permissions. Other systems inherit directory access.

Each JSON line is a cumulative snapshot of one registered route and method.
Read the last line for each pair. Do not sum cumulative snapshots.
Version 1 has `route`, `method`, `version`, the counts above, and `stages`.
A stage records `n`, `window` and available timing fields in nanoseconds
(`last_ns`, `p50_ns`, `p95_ns`, `p99_ns`). Rates require your own elapsed
time measurement. Route names can disclose application structure.

A background writer accepts up to 64 pending snapshots. If it falls
behind, Hug warns on stderr and drops snapshots. It does not replay
requests or export individual traces. Normal shutdown waits for the
writer. Use a regular file on local storage. An interrupted process or
a failed disk write can leave an incomplete last line. Confirm the
expected counts before using results.

Run `cargo test --lib -p hug-python --locked web::profile` to check
aggregates, queue accounting and a blocked or closed export channel.
