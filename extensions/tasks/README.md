# hug-tasks

Install the matching development wheels together. In a trusted project add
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
Use one private trusted directory per principal. The SQLite database includes
plaintext JSON arguments, checkpoints and results. Never serve the directory.

Use `Queue.submit` for explicit durable dispatch and `Queue.drain(workers=4)`
for a thread pool. Pass futures directly as arguments. Automatic retries
require explicit repeatability. Managed writes are quarantined after failure.
Unmanaged writes are invisible. Only mark repeatable work when interrupted
attempts are safe to repeat. Timeouts are cooperative. Inspect uncertain
outcomes outside the queue. Never reissue an ambiguous operation blindly.

Stack `@hug.every(60)` or `@hug.cron("30 1 * * *", zone="America/New_York")`
with `@hug.task()` on a zero-argument function. Cron fields support numeric
lists and stars. The first fold wins. Gaps are skipped. Delayed polls
coalesce missed ticks and skip overlapping jobs.

If app.py declares no tasks, the CLI uses Hug's inferred local functions.
A declared task pins the selection. Explicit dependency parents are also
registered. `hug task FILE.py:NAME --dry-run` lists literal declarations
without loading handlers. Use `hug tasks --project DIR` for another queue.
The dashboard accepts Enter to refresh, logs N, cancel N, retry N and q.
Cancellation targets one job. Parents can have other consumers and continue
until cancelled individually. Blocked children need a fresh submission.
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
