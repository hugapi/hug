# Return HTTP responses

A plain return value produces JSON. Set the usual success status on the
route so the API description and runtime agree. Use `hug.Response` when a
particular result needs headers, a different status or a media type.

Save this as `app.py` and run `hug dev app.py`. The dictionary lasts only
for this worker. Restarting or editing the module clears it.

```python
from dataclasses import dataclass

import hug


@dataclass
class Item:
    sku: str
    count: int
    _revision: int


@dataclass
class Problem:
    reason: str


items = {}


@hug.post("/items", status=201, responses={409: Problem})
def create(sku: int, count: int) -> hug.Response[Item] | hug.Response[Problem]:
    if sku in items:
        return hug.Response(Problem("SKU already exists"), status=409)
    item = Item(str(sku), count, 1)
    items[sku] = item
    return hug.Response(item, headers={"Location": f"/items/{sku}"})


@hug.get("/items/{sku}", responses={404: Problem})
def read(sku: int) -> hug.Response[Item] | hug.Response[Problem]:
    if sku not in items:
        return hug.Response(Problem("Unknown SKU"), status=404)
    return hug.Response(items[sku])


@hug.delete("/items/{sku}", status=204)
def remove(sku: int) -> None:
    items.pop(sku, None)
```

POST `{"sku":7,"count":2}` to `/items`. Expect 201, a `Location` header
of `/items/7` and the JSON body `{"sku":"7","count":2}`. Repeating the
POST returns 409 and `{"reason":"SKU already exists"}`. GET the location
to see the item. DELETE it for an empty 204. A later GET returns 404.

## Use the same function as a command

Add `@hug.cli("show", output="json")` above `@hug.get("/items/{sku}", ...)`
on `read`. Run `hug run app.py show 7`. Each process starts with an empty
dictionary, so this command writes `{"reason":"Unknown SKU"}` to stderr and
exits 1. For a runnable example, use the [inventory app](first-class.md).

If the return annotation includes `hug.Response`, a command registered on
the same function uses the route's default status, alternate bodies, media
type and `include` selection. This also applies to unannotated and `Any`
results that could return an envelope. These declarations survive CLI-only
inclusion. If the routes disagree, give the command a separate wrapper.

A plain typed result keeps the command's own public projection. For example,
`-> Item` can expose both public fields to a command while GET selects
only `sku`. Keep private fields private in the record itself.

Declare command providers separately. When another registration for the
same function supplies a private parameter, the corresponding command
must explicitly bind it too, even
when the Python parameter has a default. For example, use
`@hug.cli("show", provide={"_actor": local_identity})` for a local
identity. This check covers siblings in the same module or composed group,
including UI and page registrations. Hug cannot see a provider in a separate
group that was never included. Keep required private inputs free of defaults
and explicitly authorize each command in the application.

Only the projected body reaches the command formatter. A status from 400
through 599 sends the result to stderr and exits 1. Other statuses use
normal command output. An unannotated `Response` body follows the same
dynamic projection as HTTP. Annotate records for an explicit field
selection. Commands discard headers, never follow redirects and do not
schedule HTTP background work. Use separate commands for downloads or
binary bodies.

## Choose the public shape

The type inside `Response[Item]` describes the usual body. Declare other
shapes by status in `responses`. Use distinct integer codes from 200 through
599. A handler can also return plain data using a normal annotation.
An explicit envelope status overrides the route default, which is 200
when omitted. A direct Python call returns the original object. Its
`status` is `None` if the adapter will supply it.

Hug checks the body against the selected annotation before sending headers.
Private fields and extra subclass fields stay out of typed records.
`include=["sku"]` narrows the usual item body and alternate responses
using that same record type. Other types have their own public fields,
so choose a small error record.
`hug.ensure` sees the projected body, including alternate bodies. A failed
check withholds the response. Check for saved changes before retrying.

Use `responses={304: None}` and return `hug.Response(status=304)` for a
conditional request your application determined was unchanged. A `None`
alternate declares an empty body. Omit the body and media type for 204,
205 and 304. A plain `None` with status 200 is JSON null.

Explicit errors describe outcomes the application chooses to share.
Unexpected exceptions stay private and access denial still uses the
normal provider path. Route declarations do not authorize access.

## Text, redirects and downloads

```python
@hug.get("/note")
def note() -> hug.Response[str]:
    return hug.Response("Ready", media_type="text/plain; charset=utf-8")


@hug.get("/latest", status=307)
def latest() -> hug.Response[None]:
    return hug.redirect("/items/7")


@hug.get("/report")
def report() -> hug.FileResponse:
    return hug.FileResponse("summary.csv", filename="items.csv", media_type="text/csv")
```

Use a trusted redirect destination. The default 307 preserves the request
method. Choose 303 after a write when the next request should read a page.
The application must select and authorize the file. Never pass a request
path directly. A download reads a regular file up to 16 MiB before provider
cleanup. Missing or oversized files fail before any bytes are sent.
Use `hug.Response[bytes]` for already encoded binary data or
[stream bytes](streams.md#stream-bytes) for a larger sequential transfer.

A successful GET returning `FileResponse` advertises `Accept-Ranges: bytes`.
Try `curl -i -H 'Range: bytes=0-9' http://127.0.0.1:8000/report` to read
up to ten bytes. A satisfiable range returns 206 with `Content-Range`.
Use `bytes=10-` for an open end or `bytes=-10` for the last ten bytes.
A valid but unsatisfiable single byte range returns an empty 416 with
`Content-Range: bytes */SIZE`. Malformed ranges, other units and multiple ranges receive
the complete response. With `If-Range`, only an exact match against a
strong `ETag` supplied by the application selects a range.

The same rules apply on the native listener, TestClient and ASGI. Hug
checks the entire download, including any `hug.ensure` guarantee, before
selecting a range. A small range still requires the file to fit in 16 MiB.
Range requests leave ordinary `Response[bytes]` and generators unchanged.

Strings use JSON quoting by default. A non-JSON media type sends a string
as UTF-8 or bytes unchanged. JSON and `+json` media types require projected
data. Use printable ASCII header values and set the media type through
`media_type`. Hug controls framing, connection headers, cache control and
the content security policy.

## Cookies and repeated fields

Each entry in `headers=` supplies one value. Use `response.append_header(name,
value)` for separate Set-Cookie, Link, Vary, WWW-Authenticate, Warning,
Server-Timing or X- fields. For example, `response.set_cookie("theme", "dark",
secure=True, httponly=True)` and `response.delete_cookie("old")` send two
Set-Cookie fields. Assert both with `result.headers.get_all("Set-Cookie")`
in TestClient. Cookie defaults are path `/` and SameSite Lax. Choose
Secure and HttpOnly explicitly. SameSite None requires Secure. When
deleting, match the original path, domain and any cookie prefix requirements.

GET keeps its explicit method contract by default. Use
`hug.Group(auto_head=True)` or `@app.get("/stock", auto_head=True)` to
serve HEAD with the same checks and handler, omitting response bytes.
Access checks see `request.method == "HEAD"`. GET side effects and costs
still apply. Use `auto_head=False` on individual
GETs to opt out. A separate HEAD declaration wins. Streams stay GET-only.

## Schedule best-effort work for one response

Pass a zero-argument async function or a `hug.BackgroundTasks()` collection
as `background`. A request-scoped provider can create the collection,
call `tasks.add_task(function, *args, **kwargs)` and return it to the handler.
The handler can append work and return `hug.Response(data, background=tasks)`.
The ordered collection occupies one scheduler slot and shares one deadline.
The first failure or cancellation stops the sequence. Synchronous calls run
on a thread. Cancellation stops later steps but cannot interrupt an active
thread. The scheduler keeps the slot and application resources until the
thread returns, which can delay shutdown beyond the deadline. Give blocking
I/O its own timeout. Pass independent data
to tasks because request resources close before scheduling.

For example, this
route counts successful lookups in the current worker. A missed count
is acceptable here. Keep authorization and required writes in the handler.

```python
from collections import Counter

lookups = Counter()


@hug.get("/lookup/{sku}", responses={404: Problem})
def lookup(sku: int) -> hug.Response[Item]:
    if sku not in items:
        return hug.Response(Problem("Unknown SKU"), status=404)

    async def count():
        lookups[sku] += 1

    return hug.Response(items[sku], background=count)
```

Pass the function itself. Calling `lookup` directly returns the envelope
without scheduling work. The callback never enters the public body or
OpenAPI schema. Capture only the values you need, such as the SKU. Request
providers have already closed when the callback runs.

The native HTTP router schedules the callback at most once, after it
constructs a successful 2xx response. Projection, result checks, provider
cleanup and the request deadline must all succeed. The callback may start
before the client receives any bytes. A disconnect after scheduling does
not cancel it. This differs from the [ASGI send hook](asgi.md), which runs
after the final body send. The ASGI bridge uses the native router
internally, so choose one hook for a given operation.

Each worker or `TestClient` accepts up to 16 outstanding callbacks across
routes. If worker admission or callback capacity is unavailable, Hug skips
the work. Skips, failures and timeouts produce a generic stderr diagnostic.
They never replace the response or trigger a retry.

Callbacks share the worker event loop and have a five-second cooperative
timeout. Avoid blocking calls and detached tasks. On graceful shutdown or
client close, Hug gives outstanding work 250 ms together, cancels the
remainder and waits for cleanup before releasing application providers and
lifespans. Use `with hug.TestClient(app) as client:` to exercise that
boundary. Ignoring cancellation can delay shutdown. A forced stop can lose
work. Use a durable outbox for guaranteed delivery.
