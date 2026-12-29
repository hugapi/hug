# Read results as they arrive

Save this as `events.py`. Each yield sends one JSON value on its own line.
The client can process the first update while the producer waits for the next.

```python
import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass

import hug


@dataclass
class Update:
    step: int
    label: str
    _internal_id: int


@hug.stream("/events")
async def events(start: int = 1) -> AsyncIterator[Update]:
    for step in range(start, start + 3):
        yield Update(step, "ready", 42)
        await asyncio.sleep(0.1)
```

Run `hug dev events.py`. In another terminal replace the URL below with
the printed address and keep the path and query.

```sh
curl --no-buffer 'http://127.0.0.1:8000/events?start=4'
```

Expect three lines with steps 4, 5 and 6. Each contains the label
`"ready"`. The private ID stays on the server. The response type is
`application/x-ndjson`. Parse each complete line separately, even if a
network read contains several lines or only part of one.

## Send server-sent events

Change the decorator above to `@hug.stream("/events", format="sse")`
and repeat the curl request. Each update is now a UTF-8 message with a
single JSON `data` field followed by a blank line. The first event looks
like this.

```text
data: {"label":"ready","step":4}

```

The response type is `text/event-stream`. Use `EventSource` on a page whose
content security policy permits same-origin connections. For example,
a mounted group's docs page permits them. A JSON response page blocks them.

```js
const feed = new EventSource("/events?start=4");
feed.onmessage = ({data}) => {
    const update = JSON.parse(data);
    console.log(update.label, update.step);
    if (update.step === 6) feed.close();
};
feed.onerror = () => feed.close();
```

EventSource can reconnect automatically, even when a finite feed ends.
Close it when done. Hug sends unnamed messages without IDs, replay,
heartbeats or retry directives. A reconnect starts a fresh request and
may repeat items. Use a client that supports request headers if the feed
requires a bearer token.

`@group.stream("/events", format="sse")` works the same on a `hug.Group`.
Omit `format` or specify `format="ndjson"` for the original line format.
The route selects one format regardless of the client's Accept header.

## Choose what leaves the process

Register a GET route explicitly with `@hug.stream`. A synchronous generator
can declare `Iterator[Update]` and use ordinary `yield`. Both styles apply
the declared result shape to **each item**. Add `include=["step"]` to
the decorator to publish only the step. Keep the stream read-only.

The example is public. For a protected feed use
`@hug.stream("/events", provide={"_actor": identify}, include=["step"])`
and accept a keyword-only `_actor` in the generator. Use a
[request provider](providers.md) to verify the caller before yielding.
Filter records for that actor in application code. Field selection alone
cannot decide who may read a row. Decide how to handle revoked access
during a long stream. Never put credentials in query strings.

## Bound work and handle interruption

- Each encoded record must fit in 64 KiB, including the NDJSON newline
  or the SSE `data: ` prefix and both terminating newlines. Hug queues
  up to two records between producer and response. Transport buffers can
  hold additional bytes. Fetch incrementally to keep application memory bounded.
- Put cleanup in `finally` or a provider context manager. Providers remain
  available during iteration. On disconnect asynchronous work can be
  cancelled at an await. Synchronous work must return control, so use
  bounded waits and yield regularly.
- Invalid query inputs fail before iteration. Before the first record,
  a generator may raise `hug.InputError("start", "Choose a valid offset.")`
  for a declared public input to return HTTP 400. Keep corrections safe
  to display. Provider failures stay private.
  `PermissionError` from a provider or handler gives 403 and unexpected
  failures give 500. After headers have gone out the status cannot change.
  A failure interrupts the body. Treat an interrupted response as incomplete
  even after parsing valid lines. If clients must resume, design a stable
  cursor and a way to recognize duplicates.

A generator's own code can be cancelled at any await, even during a
`finally` reached on normal completion. For essential asynchronous
release, use an async context manager as a provider. Hug stops requesting
disconnect cancellation once it begins closing the generator or exiting
providers. Forced process shutdown can still interrupt cleanup. Limit
individual application objects too. The encoded size cap applies after
projection and conversion.
