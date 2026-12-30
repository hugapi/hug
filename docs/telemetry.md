# Trace registered HTTP operations

Use [local profiles](profile.md) for aggregate request counts without a
collector. To see individual requests, install `opentelemetry-sdk` in the
application environment and opt in once on the module or group you serve.
Ordinary Hug applications need no OpenTelemetry packages.

This example keeps all spans in memory. Save it as `trace_shop.py` and run
`python trace_shop.py` with the Hug wheel installed.

```python
from contextlib import contextmanager

import hug
from hug.telemetry import instrument
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

shop = hug.Group()


@contextmanager
def stock(request):
    yield {7: 5}


@shop.get("/items/{sku}", provide={"_stock": stock})
def count(sku: int, *, _stock) -> int:
    return _stock.get(sku, 0)


provider = TracerProvider()
memory = InMemorySpanExporter()
provider.add_span_processor(SimpleSpanProcessor(memory))
instrument(shop, tracer_provider=provider)
try:
    with hug.TestClient(shop) as client:
        assert client.get("/items/7").json() == 5
    for span in memory.get_finished_spans():
        print(span.name, dict(span.attributes))
finally:
    provider.shutdown()
```

The server span is `GET /items/{sku}`. Its children show `hug.provider`,
`hug.handler` and `hug.cleanup`. Each provider acquisition includes entering
its context manager. Each request resource stack has one cleanup span for
unwinding the stack, even if it has no resources to release. A mixed graph
can have separate synchronous and asynchronous stacks. Handler time
includes waiting for its return value and excludes public projection.
An application-scoped provider runs outside these spans.

For `hug dev app.py`, call `instrument(tracer_provider=provider)` in
`app.py`. This selects the entry module, including routes mounted there.
For ASGI, instrument the group or module passed to `hug.asgi.Application`
before startup. Omitting `tracer_provider` uses the application's global
provider. The application owns sampling, processors, exporters and shutdown.
Use a batch processor for network export. A synchronous processor can delay
callbacks, cleanup, in-process responses and ASGI refusals.

## Read a request

- `http.request.method` uses a known method or `_OTHER`. `http.route` is
  the registered template. The server span covers the matched native route
  after host and origin checks through response construction. The status
  in `http.response.status_code` precedes any outer middleware or network
  delivery. Server errors set the span status to error.
- `hug.queue_wait_ns` appears only for requests that entered the native
  admission queue. `hug.asgi.queue_wait_ns` measures time from submission to
  the ASGI executor until dispatch starts, outside the native span.
- `hug.outcome` distinguishes `success`, `denied`, `rejected`, `error` and
  `cancelled`. A dropped response can have no status. A native 503 before
  admission due to saturation is `capacity_refused`. An application 503
  or shutdown refusal is `unavailable`.
  ASGI can return 503 before a route is known. Those spans omit the route
  and use `asgi_capacity_refused` or `not_ready`.
- A callback [deadline](deadlines.md) produces 504 and `deadline`.
  A handler or cleanup span may finish later. A write might still commit.
  Check the operation's recorded outcome before considering a retry.

## What leaves the request

Hug starts a fresh trace by default. At a trusted ingress,
`instrument(shop, tracer_provider=provider, propagate=True)` accepts a W3C
`traceparent`. The parent can influence sampling. Hug ignores baggage and
tracestate. A `hug.stream` span covers production, which can outlast the
server span. A `hug.background` span links detached work to the request
using only its span identity.
It supplies no raw URL, query, header, cookie, body, argument, result,
identity, exception message or traceback. Route literals are visible.
Keep secrets out of registrations. Review your own spans, application
logs, SDK resource attributes and exporter configuration separately.

Coverage follows registered HTTP operations on the native router, including
TestClient and ASGI. Unmatched paths, early adapter validation, pages,
WebSockets and direct calls have no
operation spans. Reporting is best effort. The native bridge limits active
and pending observations to 64 per process and skips tracing excess work.
A processor failure never triggers another invocation. Use local counters
for totals, especially during overload or shutdown.
