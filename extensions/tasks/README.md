# hug-tasks

The package needs only the core of Hug. Import what you use from
`hug_tasks`, and use `python -m hug_tasks task`, `worker` and `tasks` where
this text says `hug task`, `hug worker` and `hug tasks`. Async tasks, tasks
without types, managed effects, project plans and named services need hug-dev.

With hug-dev, install the matching development wheels together. This package requires
Hug extension API 2 for validation before dispatch. Run `hug extensions
check` after upgrading. In a trusted project add
`[tool.hug.extensions]` with `enabled = ["hug-tasks"]` to pyproject.toml.
In app.py write the following.

```python
import hug


@hug.task(repeatable=True, retries=2)
def double(number: int) -> int:
    hug.progress(0.5, "Working")
    return number * 2
```

Run `hug task double 21` or enqueue with `hug task double 21 --enqueue`.
Run `hug worker . --once` in another process. Omit --once for a foreground
poller. Use `hug tasks --ui`, `hug tasks logs ID` and `hug tasks cancel ID`.
A task with `@hug.action(..., confirm=)` asks the person who runs `hug task`, or
takes the complete `--yes` flag. Each job records its action and confirmation
text. A worker marks the job incompatible if either declaration changes
before it claims the job. This also applies to tasks wrapped by `hug.local`.
`Queue.submit` is a call of the program and does not ask. Supply record inputs
as nested dictionaries to `Queue.submit`. Use ISO text for datetimes, including
a UTC offset when needed. Declare each record as a named input. A record
can contain another record. Both installations refuse optional records,
containers of records, variadic record inputs and file uploads before enqueueing.
Use one private trusted directory per principal. The SQLite database includes
plaintext JSON arguments, checkpoints and results. Never serve the directory.

Use `Queue.submit` for explicit durable dispatch and `Queue.drain(workers=4)`
for a thread pool. Pass futures directly as arguments. Before enqueueing,
Hug checks the argument names and required fields of every node, including
the prerequisites declared with `@hug.depends`. A missing argument stops
the whole submission. Workers still need to check resolved values and
permissions. Automatic retries
require explicit repeatability. Managed writes are quarantined after failure.
Unmanaged writes are invisible. Only mark repeatable work when interrupted
attempts are safe to repeat. Timeouts are cooperative. Inspect uncertain
outcomes outside the queue. Never reissue an ambiguous operation blindly.

`hug.submit` drives local work automatically. Sibling workflows share up
to four local drivers at each active nesting depth. A workflow can wait
for a nested submission without occupying its child's driver. Prefer
passing futures directly as inputs for large graphs. Keep nested calls
finite. Every additional active level can use more threads.
`Queue.submit` alone only enqueues. Arrange a worker to drive that queue.

A running task waiting on `future.result()` in the same store records the
wait with its lease. A wait that would close a cycle raises `ValueError`,
including one through queued future arguments. A zero timeout just polls.
Cancellation and task timeouts interrupt pending waits without cancelling
the child. A failed parent that dispatched work still needs reconciliation.
Waits on unrelated stores or external systems need application timeouts.

Stack `@hug.every(60)` or `@hug.cron("30 1 * * *", zone="America/New_York")`
with `@hug.task()` on a zero-argument function. Cron fields support numeric
lists, stars, ranges and steps on ranges or stars. Sunday is zero. The first fold wins. Gaps are skipped. Delayed polls
coalesce missed ticks and skip overlapping jobs. Enqueue and timer advancement
share a transaction. The scheduler reserves the `tick/` idempotency prefix.
Check for application keys using this prefix before upgrading. A matching
legacy occurrence counts as submitted even if the worker actor changes.
[Review stored timers](#review-stored-timers) before upgrading an existing
queue or changing a recurrence.

If app.py declares no tasks, the CLI uses Hug's inferred local functions.
A declared task pins the selection. Explicit dependency parents are also
registered. `hug task FILE.py:NAME --dry-run` lists literal declarations
without loading handlers. Use `hug tasks --project DIR` for another queue.
In `hug tasks --ui`, press Enter to refresh or type `watch 1` to follow
the first displayed job. The number selects the job ID in that snapshot.
Events include a per-job offset, state or progress, and no private messages.
Ctrl+C during a watch returns to the dashboard without cancelling work.
Commands typed during a watch are discarded. Wait for the next prompt
before issuing a control command.
After a refresh, check the ID again before selecting a row. For example,
`watch 2 17` follows the second row after event 17. Use
`hug tasks --ui --interval 5` for slower idle polling. Other commands
include `logs N`, `cancel N`, `retry N` and `q`.
Cancellation targets one job. Parents can have other consumers and continue
until cancelled individually. Blocked children can resume after successful recovery.
A policy mismatch ends the job as incompatible. After external verification
use `hug tasks reconcile ID --receipt REFERENCE` to archive an uncertain
attempt without running it or promoting its result.

Call `hug_tasks.defer(key, payload)` inside a task for a JSON outbox message.
The successful result and message commit together. The application calls
`queue.outbox.deliver(key, handler)` with its trusted handler. If an
acknowledgment is lost, verify delivery externally before using
`queue.outbox.confirm(key, receipt)`. No automatic delivery occurs.

`Controls(queue, authorize=..., project_result=...)` requires an application
decision for each actor, action and ID. No projection means no result.
Use a trusted actor per queue for idempotency. Separate private databases
are still required for tenant isolation. Redacted events omit input values,
exception text and progress messages. A private socket example is in
tests/test_socket.py. Optional `hug_tasks.sqs.Wakeups` transports only
IDs to workers sharing the same database. Test it with the local SDK stub
in tests/test_sqs.py. No queue is provisioned by the wheel.

## Review stored timers

Stop all pollers for this private store before upgrading. Use matching
versions and task declarations across workers. Older workers do not check
stored recurrence rules. Opening a queue preserves legacy due times and
marks their rules unknown. A new timer records its interval in microseconds
or the five cron fields and zone. Use one recurrence per task.

A missing or changed rule on any registered timer stops the entire
foreground worker before it drains jobs. The poll cannot leave a partially
enqueued batch. Older pollers that try to advance the time alone roll back
their transaction. This prevents a new schedule from firing at the old hour. Even a textual
change to a cron field can require review. From trusted Python in the
project, inspect the stored timer using the task name, including any
explicit alias. This example assumes a scheduled function named `publish`.

```python
from datetime import UTC, datetime

from app import publish
from hug_tasks import Queue
from hug_tasks.schedule import inspect_timer, replace_timer

queue = Queue()
snapshot = inspect_timer(queue, "publish")
print(snapshot)
```

A missing timer returns `None`. The first poll initializes it. For an
existing timer, compare the printed Unix due time and rule with your
intended schedule. A rule of `None` means the previous worker stored only
the instant. Inspect outstanding jobs and reconcile uncertain effects first.
Existing queued jobs remain committed work. Use their original handlers
and `Queue.run_one` to finish approved jobs independently of polling.

To deliberately skip pending occurrences through the current instant
and start at the next occurrence, use the same open Python session.

```python
replace_timer(queue, snapshot, publish, after=datetime.now(UTC))
```

This local operator action never runs the task. It refuses a different
queue handle, a changed snapshot, or a graph with active or uncertain work.
Review again if the timer moved. Restart the pollers with the chosen
declaration. Each new scheduled job, including its prerequisites, requires
a registered root with the same rule at claim time. A mismatched worker
leaves it queued for another worker. Manual submissions are unaffected.
The rule identifies a recurrence, not a version of application code.
See [the recovery tests](tests/test_recurrence.py).

## Account isolation

For a service, create each private database once with
`Queue.provision(path, principal="north")`. Reopen it in each worker with
`Queue(path, principal="north")`. Use stable non-secret account names.
The worker checks the binding in each transaction and rejects unbound stores.
A missing file fails closed. Provisioning never claims an existing file.
Provisioning requires a local filesystem with hard links. It publishes a
committed binding before initializing the queue tables. After interruption,
retry provisioning if the destination is absent. If it exists, reopen with
the expected principal. Never relabel or delete an unrecognized file.
Preserve it for inspection and restore a verified backup under operator
control. A heartbeat that observes a different principal loses its lease.
Review uncertain writes before resuming.
Keep existing unbound projects on `Queue(path)`. The ordinary CLI opens
unbound projects only. Stop older workers before using bound stores.

The binding catches routing mistakes. It cannot protect against code with
filesystem access. Restrict directory permissions and select both path and
principal from trusted application state. The queue actor scopes duplicate
submissions inside a store. The application still authorizes each caller.

In a disposable copy of examples, run `python -I accounts.py` to create or verify both stores, then
`hug serve accounts.py` on loopback. [The service](examples/accounts.py)
uses synthetic identities for two operators and an observer. Never expose
those example credentials on a network. [The tests](tests/test_principals.py)
exercise simultaneous requests, separate results and outboxes, denied
cross-account operations and scheduler recovery.

## Installed evidence

Run `python -I -m unittest discover -s extensions/tasks/tests` from the
monorepo. Run `hug test report --interfaces` in examples with the fixture
extras and matching renderer installed. This creates a private disposable
queue on each call and displays only the authorized count and progress.
It does not expose the local queue as a network service.

`python -I extensions/tasks/examples/kill_write.py` kills a disposable
worker after a local write and verifies reconciliation without replay.
`python -I extensions/tasks/examples/refresh.py` requires more than 2 GiB
free under TMPDIR and a POSIX host. It kills two worker processes, restarts
from committed blocks and validates four partitions before publishing
one local manifest. Both examples clean up their temporary projects.

## Composed signatures

For a function decorated with `@hug.inject(article=load_article)`, the
worker accepts the loader inputs in their public signature order. If
`load_article(article_id: int, edition: int)` constructs the article,
`hug task comments 4 2 --enqueue` stores the expanded names and values.
The worker converts the fields and runs the loader. A named project call
uses the same ordering for `args=[4, 2]`. Binding runs on trusted source
after command selection. Static dry runs do not import the project.

Use `queue.submit(comments, article_id=4, edition=2)` from Python.
Direct Python calls still accept an existing article. The [installed
test](tests/test_cli.py) checks that the loader waits for a separate
worker and that an incomplete call leaves no partial job.

## Project plans

Name a plan in the project's pyproject.toml. Use the public task names
registered by app.py. Arguments are positional JSON values.

```toml
[tool.hug.commands.task.fetch]
function = "download"
args = [2026]

[tool.hug.commands.task.publish]
depends = ["fetch"]
```

Review with `hug task @publish --dry-run`. The preview reads TOML and
Python declarations without binding or importing them. It shows argument
counts only. Run `hug task @publish --enqueue --key release_2026` and
`hug worker . --workers 2 --once` from the same trusted project.
The queue combines declared prerequisites with decorator dependencies.
Use each registered function once per plan. A shared prerequisite runs
once. Cycles, duplicate functions, missing handlers and positional binding
errors prevent submission. Runtime validation and authorization still apply
when each worker executes. Reusing a key with changed inputs is an error.

## Inspect and resume a workflow

Use `hug tasks dependencies ID` to inspect prerequisite IDs and
`hug tasks schedule ID` for the next due Unix timestamp, if any.
After a known repeatable failure, explicitly retry the failed parent.
When all parents have succeeded, `hug tasks resume ID` releases a blocked
child that has never started. Cancel a blocked child to prevent resume.
The same actions accept row numbers in the dashboard.

For a network or GUI adapter, use `Controls.list(actor)` and
`Controls.request(actor, action, job)`. Listing requires both list and
inspect permission. Dependency results include only inspectable parents.
Authorize schedule, retry, resume and cancellation separately. Use a
trusted identity provider and isolate each principal's database.
Run `hug test manage --interfaces` in examples to exercise cancellation,
retry, resume, schedule inspection and event history with synthetic data.
Each example owns a new workflow. No external writes or services are needed.

## Remote worker

Keep the database and registered handlers on the worker host. Expose
an ordinary Hug operation `run_job(job: str) -> bool` that calls
`controls.run(actor, job)`. Supply the actor from the trusted transport.
Only the authorized job may be claimed or recovered. The boolean reports
whether a claim ran. Check the durable state separately for the outcome.
A lost response does not authorize a retry.

For a same-account worker use a private mode 0700 directory and
`hug serve run_job --socket /absolute/private/jobs.sock`. In another
process run `hug worker --socket /absolute/private/jobs.sock --job ID`.
The [socket test](tests/test_socket.py) trusts access to that directory.
For HTTP, [the loopback test](tests/test_events.py) supplies an identity
provider and scopes permission to one ID. Its synthetic identity is a test
fixture. Supply real authentication and transport protection in deployments.
Neither client sends code, inputs or credentials inside job IDs.

Nested submissions must use the same private database. Each child has
its own lease. Dispatching a child commits work, so a parent that fails
after dispatch is held for reconciliation even if marked repeatable.
The scheduler also checks nested descendants before the next occurrence.
Review each uncertain outcome separately. A parent receipt cannot settle
a child's write. Synchronous workers must run outside an event loop.
In an async adapter use `await asyncio.to_thread(controls.run, actor, job)`.

## Share a dashboard across local clients

Use `controls.dashboard(actor, command)` as a text view in an ordinary
Hug function. Bind the actor from a trusted session. The input is
`list`, `activity` or an action and a full ID. Row numbers are local to a terminal
refresh and may change. Use `inspect`, `logs`, `dependencies`, `schedule`
or `result` for inspection and `cancel`, `retry` or `resume` for changes.
Logs contain UTC timestamps, event kinds and fractions. The result needs
a separate permission and a projection. The sample accepts a nonnegative
integer from the fetch task or the publication's `rows` field. Unexpected
shapes are denied. No command grants worker access.

Copy [dashboard](examples/dashboard) to an empty private directory. This
synthetic example grants the local session operator access to two IDs in
one database. The local board assumes its caller owns the project. Never
expose it as a public service. For HTTP, use an authenticated provider as
in [the adapter test](tests/test_dashboard.py). Replace its synthetic
identities with the application's trusted actors.

```sh
python -I jobs.py
hug run board.py:board list
hug tui board.py:board
hug worker jobs.py --once
hug ui --flutter board.py:board
hug worker jobs.py --once
hug run board.py:board "result $PUBLISH_ID"
```

Use the two IDs printed by jobs.py. Set PUBLISH_ID to the publish ID.
In the terminal submit `retry FETCH_ID` and exit. In the Flutter form
submit `resume PUBLISH_ID` and exit. The second worker runs publication
once. You can use the same command field in `hug web --flutter --no-open
board.py:board` or the board tool in `hug mcp board.py`. Every request
reopens the same durable queue. The worker stays separate from these clients.

## Review a project from an MCP client

Install the matching `hug[mcp-sdk]` and `hug-tasks` wheels. Review the tool
before starting the stdio server from the trusted project directory.

```sh
hug extensions docs hug-tasks
hug extensions inspect hug-tasks --source app.py
hug mcp --extension hug-tasks --explicit --preview
hug mcp --extension hug-tasks --explicit --tool task_plan
```

Call `task_plan` with `{"name":"publish"}` for the project plan above.
This exposes plan names, dependency order and argument counts to the
local client. It cannot submit, cancel or read jobs. Use the separate
application-owned dashboard when the operator has those permissions.

## Display authorized counts

The dashboard's `overview.py` calls `Controls.list("observer")` before
counting states. The `task_counts` widget receives those counts only.
After running `jobs.py` once in a fresh copy of the dashboard directory,
open `hug tui overview.py` for a compact summary or
`hug web --flutter --no-open overview.py` for a headed list. Reopen to
refresh. Native Studio's F8 dialog explains the installed task plan tool
without executing it. The panel does not read the job database.

## Watch a running workflow

From the same private dashboard directory, open one of these views.

```sh
hug tui live.py
hug web --no-open live.py
hug web --html --no-open live.py
hug ui --flutter live.py
```

The [observer page](examples/dashboard/live.py) refreshes a table every
second while visible. It shows task names, states, attempts and reported
progress. A dash means the current attempt has no report. Use the state
to decide whether a task finished. Retrying clears the displayed fraction
and preserves the old events in logs. Fast changes between reads may only
appear in logs. Closing the view leaves the worker alone.

`queue.activity()` and `hug tasks activity` return a local snapshot with
job IDs. For other callers, `controls.activity(actor)` requires list,
inspect and events permission for each row on every read. Use the
`activity` dashboard command through an authorized service, for example
`hug tasks --service refresh activity --authorization-stdin`. The example
observer rereads scope.json on each refresh. A missing or malformed scope
shows no jobs. Revocation affects future reads and cannot recall data a
client already received. The observer does not send progress messages,
inputs, results or checkpoints to the table.

### Follow an authorized job

The [event example](examples/dashboard/events.py) is for the same
disposable loopback project. Its synthetic HTTP identity is public.
Replace the provider with application authentication before using real
data. The local MCP process represents one trusted read-only observer.
Preview either selection without importing the application.

```sh
hug serve events.py --preview
hug mcp events.py --preview
```

Run `hug serve events.py` and use the printed loopback origin. A GET
to `/events?job=ID&offset=0` with the header
`Authorization: synthetic-observer` returns server-sent events. Use an ID
printed by jobs.py. Keep the offset of the last **complete** event for
that job. Heartbeats leave the offset unchanged. To reconnect, supply
that offset and the same job ID. Negative offsets and offsets beyond
the job history return HTTP 400. An interrupted stream does not establish
the job's outcome. A successful connection conveys no authority to retry.

For an MCP client, run `hug mcp events.py` and call `watch` with the job ID
in the `job` argument. Subscribe to progress to receive increasing
fractions during work. The returned string is the last observed state.
Each stdio server runs one tool call at a time. A watch on a queued job
can wait indefinitely. Cancel it or use a separate server process to run
other tools concurrently.

To keep the same server available between reads, call `history` with
`job` and an optional `offset`. This returns up to 128 events without
waiting for the worker. Save the last offset after processing the page.
A heartbeat means the job is still active with no new events. Wait before
polling again. An empty page means there are no more records for this
attempt. A later retry can append new records. The same job and offset
work across HTTP and MCP.

Both tools and the HTTP stream share the same scoped controls and durable history.
Changing `.hug-tasks/scope.json` takes effect at the next authorization
check, even for an open observer with buffered events. Access loss ends
the subscription and leaves the worker alone. Read access to the database
itself bypasses the sample policy. Keep it private.

## Optional SQS wakeups

Install `hug-tasks[sqs]`. The [adapter](hug_tasks/sqs.py) takes a queue,
a configured SDK client and its queue URL. Send a job ID with `notify`
and call `receive` in a trusted worker using the same private SQLite
database. Only the ID crosses SQS. Keep producers and consumers within
that principal's trust boundary. A message does not carry an actor or a
grant. The [loopback test](tests/test_sqs.py) rejects the first delete
request after completion. The redelivery observes the committed result
without repeating the local write. The emulator models these exchanges
only. It does not simulate IAM or qualify a shared filesystem.

## Use a named worker service

The worker host owns the handlers, database and schedule. The operator's
machine only needs Hug, hug-tasks, project activation and a trusted
`hug.use` service. Supply a client stub next to the services file.

```python
# worker.pyi
def run_job(job: str) -> bool: ...
def dashboard(command: str) -> str: ...
# Optional for live history
def event_lines(job: str, offset: int) -> list[str]: ...
```

```toml
# services.toml
[services.refresh]
transport = "http"
url = "https://worker.example.invalid"
interface = "worker.pyi"
timeout = 30
```

Point `HUG_SERVICES` at the file and replace the example URL with the
trusted host. The [installed service test](tests/test_remote.py) shows
these operations as ordinary Hug POST handlers. Authenticate the request
in a provider. Bind the authenticated actor to the correct private queue
before calling `Controls.run` or `Controls.dashboard`. Never expose the
local dashboard example's hardcoded operator through a network endpoint.
The HTTP client checks the destination OpenAPI schema before submission.

```sh
hug worker --service refresh --job "$id" --authorization-stdin
hug tasks --service refresh logs "$id" --authorization-stdin
hug tasks --service refresh logs "$id" --follow --after 3 --authorization-stdin
hug tasks --service refresh result "$id" --authorization-stdin
```

Pipe one Authorization header value from a trusted source to each command.
Hug rejects terminal input for that flag. Use a protected transport. The
header accompanies both contract review and the selected request. No
HTTP credentials are required for a service with its own identity
mechanism. Result projection and every read or control decision belong
to the application. Reconciliation stays local.

Use `hug tasks --service refresh --ui` for dashboard commands with full
IDs. On POSIX, add `--authorization-stdin` to pipe the header into an
interactive dashboard. This requires a controlling terminal and terminal
output. The session keeps the initial service client and header. Changes
to the named destination require a new session. The service still checks
each request against current permissions. Only the terminal supplies
commands, even if the pipe contains additional lines. Exit with `q` and
start a new session to change identity. Choose `watch ID [OFFSET]` to
follow a job through the optional history operation. A denied request
stops the watch and returns to the prompt. Enter refreshes the list.

A claim returning true means the worker ran an attempt. It can still have
failed. A timeout can follow a successful write. Check `inspect` and
`logs` before taking another action. The CLI never retries a failed claim
or switches to a local queue. Remote scheduling does not require sending
jobs or code to a second database. Each host runs the foreground scheduler
for its own queue. No distributed clock election is implied.

## Replay and follow a job

`hug tasks logs ID` reads a snapshot from a private queue.
`hug tasks logs ID --follow` prints one JSON event per line. To reconnect,
use `--follow --after 3` if the last complete event had offset 3.
`future.follow(offset=3)` produces the same events in trusted Python.
Offsets count events within one job. They convey no execution authority.
The stream ends when the job stops running or waiting. After manual retry
or resume, reconnect using the last offset to see the new attempt.

For a network endpoint, bind a trusted identity and expose
`controls.follow(actor, job, offset=3)` through an ordinary Hug stream as
in [the SSE test](tests/test_events.py). Access is checked before reading
each batch and before releasing each event. No database transaction stays
open while a reader processes events. While idle, the authorized stream
emits a heartbeat with the last offset on each poll. This lets an HTTP
client reconnect at the current offset and lets the server notice closed
connections. Ignore heartbeats when counting events. They are never stored
or sent to local future and CLI followers. A disconnected observer does not
cancel work. Dashboard lists remain snapshots until refreshed.

To follow a named service, implement the optional POST operation above
with `controls.event_lines(actor, job, offset=offset)` as in
[accounts.py](examples/accounts.py). Authenticate each request and
recheck the current grant. Each response contains up to 128 JSON lines,
one heartbeat while idle, or an empty list at the end. Revocation can
stop future reads but cannot recall a page already released.

Use `hug_tasks.follow_service(client.event_lines, job, offset=3)` with
a reviewed Hug client in Python. Like the CLI, it checks the whole page
before emitting any event, skips heartbeats and stops on a failed request.
Cancellation stops observation between requests and events. Configure
a service timeout to bound the wait for an outstanding request.
The default idle interval is 0.2 seconds. Each HTTP poll also checks
OpenAPI, so one idle reader can generate about ten requests per second.
Use `--interval 5` or `interval=5` for slower idle polling. Available
pages are read without a delay. Cancellation interrupts the idle wait.

## Completion

After enabling the distribution in a trusted project, load
`source <(hug extensions completion bash)` for the current Bash session.
Try `hug tasks re` followed by Tab to see retry, result, resume and
reconcile. Completion includes public flags only. Refresh the snapshot
after activation changes or removal.

### MCP observers

A local MCP tool can follow a run after the application has bound its
trusted principal and queue. The [installed SDK test](tests/test_events.py)
uses a synthetic observer and denies a second job. The observer receives
the first fraction before the worker can complete. It sees only projected
state at the end. In your own tool, use an application-owned `Controls`
instance and obtain the actor from the trusted session.

```python
for event in controls.follow(actor, job):
    if event["fraction"] is not None:
        hug.progress(event["fraction"])
return controls.request(actor, "inspect", job)["state"]
```

This is a blocking observer for a local session. Use a separate client
for controls while following. Reconnect to durable history to review
events across attempts. The MCP callback coalesces fractional updates.
