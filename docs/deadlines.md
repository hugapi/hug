# Limit how long a JSON request waits

Use `timeout_ms` on a registered `@hug.get` or `@hug.post` to give
one callback a time budget. In this local example the caller can ask
for an immediate result or simulate a slow dependency.

```python
import asyncio
import hug


@hug.get("/quote", timeout_ms=500)
async def quote(weight: float, slow: bool = False):
    if slow:
        await asyncio.sleep(5)
    return weight * 1.25
```

Save as `app.py` and run `hug dev app.py`. Visit `/quote?weight=10` for
12.5. Add `&slow=true` for HTTP 504. Direct Python calls have no Hug
deadline. `hug inspect --runtime app.py` shows the configured milliseconds.
A [runtime comparison](runtime-diff.md) flags adding, removing or changing
a deadline for review.

## What a timeout means

- Supply a whole number of milliseconds from 1 through 2,147,483,647.
  Omitting the option or using `None` leaves callback time unlimited.
- The clock begins on admission after upload, parsing and input validation.
  It includes interpreter access, providers, the function, public projection
  and cleanup. It excludes HTTP serialization and network delivery. Leave
  enough time for cleanup and set separate timeouts on underlying I/O.
- The native worker has separate pools for ordinary requests and streams.
  When all 16 slots in a pool are occupied, up to eight more requests
  can wait for a slot. A full queue or a missed 5 ms admission deadline
  returns 503 before invocation. The response itself can arrive later.
  Waiting for a slot is separate from the callback budget. An admitted call
  that runs out of time returns 504. Hug signals cancellation, and the
  worker slot stays occupied until that call actually exits. Async code
  may observe cancellation at an await. Synchronous code can keep running.
  A callback waiting for initial interpreter access checks expiry before
  starting. The budget gives no guarantee of interrupting Python.
- If a synchronous provider finishes after Hug has signaled cancellation,
  Hug unwinds acquired resources and skips later providers and the handler.
  If a synchronous wrapper returns a fresh coroutine after cancellation,
  Hug closes it before submission. These checks run on the callback thread.
  Cancellation can still arrive just after a check. Work already underway,
  including an async task that has yet to yield, may still have effects.
- **A write can commit after the caller sees a timeout.** Check the
  recorded outcome before attempting another write. If repeated requests
  must be safe, define an application operation ID and enforce uniqueness
  in durable storage. Hug never retries a request on its own.

These deadlines currently apply to registered JSON handlers. A stream,
page or temporary function endpoint has its own lifecycle.

## In-process requests and ASGI

A long-lived `hug.TestClient` or ASGI lifespan with timed routes keeps a
runtime open between requests. A blocked synchronous callback keeps its
slot after HTTP 504. Close the client from its owner outside callbacks. Closing stops new
dispatches and waits for active dispatches and timed-out callbacks to exit
before releasing application resources. This includes timed requirements on legacy requests
whose fields would otherwise return 400. A requirement that finishes after
cancellation stops before invoking the next requirement or handler.

Hug request and response middleware can share state with the callback.
With this middleware installed, the fixture waits for cleanup before
processing the response. A one-shot `hug.test` helper or WSGI request
also closes its client before returning. In these cases delivery of 504
can wait for a blocked dependency. Give the dependency its own timeout.
