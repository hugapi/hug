# Use Hug APIs with an asyncio ASGI client

Use `hug.asgi.Application` when a trusted local ASGI host or test needs an
existing Hug API. It runs the same Rust router as `hug.TestClient`. A normal
Hug installation needs no ASGI packages. The example client uses
`httpx==0.28.1` and `asgi-lifespan==2.1.0`.

Save this as `stock.py`.

```python
import hug
from hug.asgi import Application

routes = hug.Group()


@routes.get("/items/{sku}")
def stock(sku: int):
    return {"sku": sku, "quantity": 2}


api = Application(routes, host="testserver")


async def app(scope, receive, send):
    # Ordinary ASGI middleware. Forward lifespan events unchanged.
    async def mark(message):
        if message["type"] == "http.response.start":
            message = dict(message, headers=[*message["headers"], (b"x-shop", b"demo")])
        await send(message)

    await api(scope, receive, mark)
```

Run this beside it. HTTPX doesn't drive startup or shutdown on its own.

```python
import asyncio

import httpx
from asgi_lifespan import LifespanManager
from stock import app


async def check():
    async with LifespanManager(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.get("/items/7")
        assert response.json() == {"sku": 7, "quantity": 2}
        assert response.headers["x-shop"] == "demo"
        assert (await client.get("/items/bad")).status_code == 400


asyncio.run(check())
```

## Choose the boundary

Pass a group or an imported trusted module with explicit API registrations.
A module runs its own `@hug.lifespan` hooks. A group runs its explicit
`@group.lifespan` hooks and the providers required by its routes. CLI registrations stay private. Pages and UI registrations fail startup. Select a smaller group to leave them out.
Group documentation settings apply to the mounted HTTP routes. No
foreign routes, automatic discovery or foreign
dependency injection are added. Other ASGI applications must manage their
own lifespans, policies, schemas and errors. For loopback serving, set `host="127.0.0.1:8080"` and run
`python -m uvicorn stock:app --host 127.0.0.1 --port 8080 --lifespan on --no-proxy-headers`.
Use the root by default. Behind a trusted prefix-stripping proxy, set
`prefix="/tools"` and Uvicorn `--root-path /tools`. Both the scope path and
root_path must include the prefix. Each process has independent resources
and admission limits. Multiple workers need shared storage for shared state.

Use one instance per asyncio loop and lifespan. Wait for startup, drain
requests and sockets, then send shutdown. HTTP outside that lifetime gets
503. By default the bridge serializes ordinary calls on the lifespan
thread. Set `concurrency=2` through `concurrency=8` on `Application` to
allow overlapping requests on a separate thread pool. The limit of eight
outstanding calls still includes queued work. Startup and shutdown stay on
one thread and shutdown drains outstanding requests. If the host cancels
shutdown during that drain, Hug finishes closing resources before propagating
cancellation. Keep the event loop running until shutdown exits. Only opt in if shared
resources, validators, session stores and [middleware](managed.md#request-and-response-middleware)
can be used concurrently. Use request-scoped providers for resources
that must be created and closed together.
Async Hug handlers use the native client's separate asyncio loop. Keep
ASGI loop objects and request context variables out of handlers. Use Hug
providers for authorization and Hug return annotations for public projection.

Configure the exact Host including any port. The default requires HTTP and WS.
For a trusted host delivering HTTPS and WSS scopes, set `scheme="https"`.
The scheme must match even if a request supplies forwarded headers.
Exactly one Host and at most one matching HTTP Origin are accepted. HTTP can also opt into an exact origin allowlist via CORSMiddleware.
Register each origin once. Credentials require explicit
[`allow_credentials=True`](managed.md) on trusted origins. Preflight checks
the requested method against the selected version and path without calling
the handler.
The bridge translates those fields to the fixture's local authority after
checking them. Routes binding either as input fail startup. Forwarded
headers never select the authority. Configure the host server's own network,
message and connection limits. This adapter does not terminate TLS or
establish a public deployment policy. Middleware can see private headers and
rewrite requests, so use only trusted middleware.

* Up to 16 active non-streaming exchanges and eight outstanding ordinary
  HTTP calls. Streams have a separate limit from the start of upload. Excess HTTP
  work gets 503. A cancelled queued call is cancelled where possible. A
  running native call can still finish and commit. Never retry writes blindly.
* ASCII headers up to 100 fields and 16 KiB combined, target up to 8 KiB.
  The bridge buffers the request within ten seconds by default. Configure
  `body_timeout=` in seconds on `Application` for slower transfers. The byte
  limit applies across arbitrarily many chunks. A deadline or 1,024
  consecutive empty continuation events returns 408.
  The body limit defaults to 64 KiB. [Upload routes](http-uploads.md) can
  specify a different limit in bytes with `max_body_size=`.
  An early disconnect stops dispatch. Ordinary responses buffer up to
  16 MiB, including [file downloads](http-responses.md#text-redirects-and-downloads)
  with single byte ranges. A separate stream pool defaults to the larger of two and
  `concurrency`. Set `stream_concurrency=8` to allow eight simultaneous streams
  independently of ordinary requests. The supported range is 1 to 64.
  A full pool returns 503. This covers fixed and parameterized
  [NDJSON, SSE and binary streams](streams.md).
  Keep stream resources safe for concurrent use. The adapter waits for each
  send before reading another chunk. Disconnects cancel async producers.
  A disconnected synchronous producer holds its stream slot until it exits,
  including when the same application has timed JSON routes. Synchronous
  generators must yield or return for cleanup to proceed.
  Stream apps reject compatibility middleware and negotiation. Wrap the ASGI
  app with ordinary ASGI middleware instead. Set handler deadlines separately.
* Ordinary provider cleanup finishes before the ASGI response except on
  [callback timeout](deadlines.md). A 504 may arrive while the callback is
  still finishing. Later requests can overlap that work. No write is retried.
  Lifespan shutdown waits for outstanding callbacks before releasing application
  resources. Streaming providers stay open during iteration.
* Hug compatibility middleware shares a mutable request context with the
  callback. When installed, the bridge waits for callback cleanup before
  running response hooks, so delivery of a 504 can be delayed. Use outer
  ASGI middleware when the client needs an immediate timeout response.

## Mount inventory under an existing app

The runnable `examples/inventory/mounted.py` uses Starlette to mount a child
with its own routes, documentation and lifespan. Install Starlette and
Uvicorn alongside Hug, then run these commands from `examples/inventory`.

```sh
python -m uvicorn mounted:app --host 127.0.0.1 --port 8000 --lifespan on --no-proxy-headers
```

In another terminal, try a browser preflight and upload.

```sh
url=http://127.0.0.1:8000/tools/inventory/import
curl -i -X OPTIONS "$url" -H 'Origin: http://localhost:5173' \
  -H 'Access-Control-Request-Method: POST' \
  -H 'Access-Control-Request-Headers: Authorization, X-Trace'
printf '7,2\n8,4\n' | curl -i -H 'Authorization: Bearer demo' \
  -H 'Origin: http://localhost:5173' -F 'file=@-;filename=stock.csv' "$url"
```

Expect 204, then 200 with `X-Imported: 2`. Missing authorization returns
401. An invalid CSV returns 400 without applying any rows. The entire
multipart body must fit in 128 KiB. The token and process-local data are
for this fictional example only.

Use `Mount("/tools", app=child)` with `Application(..., prefix="/tools")`.
The parent owns startup and shutdown. Pass `lifespan=child.lifespan` to
Starlette or enter `async with child.lifespan():` around the parent's
own lifespan yield. Configure the prefix once per layer. Leave Uvicorn's
root path empty when Starlette supplies it. At `/tools/docs`, the schema
link, Send request, cURL and Python snippets use the mount. The document
lists local paths with a relative server URL of `/tools`. Without a
prefix the document omits `servers`. Application code owns `Location`
headers, redirect destinations and URLs embedded in response bodies.

| Capability | Native listener | ASGI | TestClient |
| --- | --- | --- | --- |
| Typed JSON, multipart, bytes and file ranges | Yes | Yes | Yes |
| Public projection, scoped checks and providers | Yes | Yes | Yes |
| Module middleware, CORS and custom migration decoders | No | Yes | Yes |
| Host, scheme and root path supplied by an ASGI server | No | Explicit | No |
| Live streams | Yes | Fixed and parameterized paths | Buffered for assertions |
| WebSocket sessions | `hug.websockets.serve` | `websockets=` | Use an ASGI test client |
| Work after the final send | No | `after_response=` | No |

Use this matrix when choosing a test transport. To test middleware, use
the ASGI entry point as well as TestClient. To test a native deployment,
send a real request to the listener. For the separate native Unix socket
experiment, follow the [single-worker proxy guide](proxy.md).

In a managed deployment, configure the trusted edge to terminate TLS,
validate the public host, and supply the agreed scheme and mount to the
ASGI server. Limit trust in proxy headers to the actual proxy hop. Set
request limits and timeouts there as well. Each worker starts its own
providers, connection pools and background work. Size pools across all
workers. Keep shared state, sessions and durable work in external stores.
On restart, stop routing new traffic to the retiring worker, drain active
connections, allow lifespan shutdown to release resources and wait for
readiness on the replacement. A forced stop can lose callbacks or leave
the result of a write unknown.

## Opt into post-response work and WebSockets

Replace the `api` assignment in the first example with this code.

```python
completed = []


async def record(scope, status):
    if scope["method"] == "GET":
        completed.append(status)


async def connect(scope):
    # Fictional credential for this example only. Check each connection.
    tokens = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
    if tokens != [b"Bearer demo"]:
        return None

    async def reply(text):
        return "pong" if text == "ping" else None

    return reply


api = Application(
    routes, host="testserver", after_response=record, websockets={"/ping": connect}
)
```

The optional async callback runs once after the final successful 2xx body
send returns. It remains part of the ASGI request with a five-second
cooperative timeout. Exceptions reach the ASGI host after the response has
been sent. Cancellation, send failure or process exit may prevent completion.
There is no retry, detached worker or durable queue. Keep this callback
short, avoid retaining the scope and use a durable outbox for required work.

The text callback above uses an exact WebSocket path. Return `None`
to deny before acceptance or an async text handler to accept. Returning
`None` from that handler closes normally. The application owns permission,
message validation and every byte of the reply. No HTTP providers, public
projection or schema apply to this separate protocol. Each connection has
a 60-second cooperative deadline and 64 incoming messages, with 4 KiB of
UTF-8 per input or reply. Binary messages close with 1003 and oversized
input with 1009. Handler errors close with 1011 and propagate to the host.

## Send updates independently of incoming messages

Use `Session` for a single async handler that owns the connection. Here a
client can wait for the opening stock update before sending its first
message. The server can also send while another task waits for input.

```python
import asyncio
from hug.websockets import Session, WebSocket


async def may_watch(scope):
    # Fictional credential for this example. Check access to this item.
    tokens = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
    return tokens == [b"Bearer demo"] and scope["path_params"]["sku"] == 7


async def watch(socket: WebSocket, sku: int):
    async with asyncio.TaskGroup() as tasks:
        first = tasks.create_task(socket.receive())
        await socket.send(f"Watching item {sku}")
        await socket.send(b"\x02")
    if first.result() == b"\x01":
        await socket.send("Update received")


sockets = {"/stock/{sku}": Session(watch, check=may_watch)}
api = Application(routes, host="testserver", websockets=sockets)
```

Test this application with Starlette's optional ASGI client.

```python
from starlette.testclient import TestClient

with TestClient(api) as client:
    with client.websocket_connect(
        "/stock/7", headers={"Authorization": "Bearer demo"}
    ) as peer:
        assert peer.receive_text() == "Watching item 7"
        assert peer.receive_bytes() == b"\x02"
        peer.send_bytes(b"\x01")
        assert peer.receive_text() == "Update received"
```

Pass the same `sockets` mapping to `hug.websockets.serve` for native
loopback. Each `{name}` captures one segment. After the socket, declare a
required `str`, `int`, `float` or `bool` argument per capture. Both hosts
use the HTTP path decoder and scalar checks. Overlapping socket routes
fail setup. Under an ASGI prefix, register paths relative to that prefix.

The optional async `check(scope)` can be shared across sessions. It sees
typed `scope["path_params"]` after host, origin and path checks. Only
`True` accepts. A denial or `PermissionError` prevents the upgrade and
the session handler never runs. The accepted handler can read
`socket.scope`. The application still decides what each operation permits
and which bytes to send. HTTP providers and projection do not apply.

Each `receive()` returns a `str` or `bytes`. Await each `send(message)` for
backpressure. Sends are serialized independently of reads. Return from
the handler to close normally. A disconnect cancels the handler even
while it waits for an application update. Keep child tasks inside an
`asyncio.TaskGroup` and release resources in `finally`. Keep callbacks
cooperative so cancellation can finish before application teardown.

Sessions allow 60 seconds and up to 64 messages in each direction.
Each complete binary or UTF-8 message may contain at most 4096 bytes.
An oversized input closes with 1009. A bad output raises in the handler.
An unhandled application error closes with 1011. The ASGI host also
receives the exception, so keep sensitive data out of its logs.

## Serve the same text callbacks on native loopback

Use the `routes` group and `connect` function above. Add this to `stock.py`
and run `python stock.py`. The native server needs only Hug. The ASGI
application and middleware are separate and can be omitted.

```python
if __name__ == "__main__":
    from hug.websockets import serve

    serve(routes, websockets={"/ping": connect})
```

The server prints its loopback HTTP URL. In a second terminal with
`websockets==15.0.1`, run this client and paste that URL when prompted.

```python
from websockets.sync.client import connect

url = input("Loopback HTTP URL? ").strip().rstrip("/")
with connect(
    url.replace("http://", "ws://", 1) + "/ping",
    additional_headers={"Authorization": "Bearer demo"},
) as socket:
    socket.send("ping")
    assert socket.recv(timeout=2) == "pong"
```

Pass a `hug.Group` and a nonempty map of explicit absolute paths. Choose
paths separately from the group prefix. Overlaps with the group's HTTP
routes, including captures and documentation, fail startup. Group HTTP
providers, public projection, documentation settings and group lifespans
still apply to HTTP. No module, CLI command, proxy, ASGI middleware or
other socket is mounted. Neither `hug dev` nor `hug.TestClient` infers
sockets. Use a real client to exercise upgrades.

Each connector receives a dictionary with `type`, `scheme`, `path`,
`raw_path`, empty `root_path`, `query_string` and byte-pair `headers`.
This is a subset of the ASGI scope. Check access before returning a
handler and recheck permissions for each protected operation. HTTP
providers and response projection do not run on socket messages.
Text callbacks can return plain text or `None`. Sessions send text or
bytes explicitly. Objects are rejected without serialization.

* The exact local Host and optional matching HTTP Origin are checked
  before the connector. Duplicate Authorization headers are rejected.
  Returning `None` or raising `PermissionError` in the connector refuses
  the upgrade with HTTP 403. Other connector exceptions return 500.
  After upgrade, handler exceptions including `PermissionError` close
  with 1011. For exceptions, Hug writes the route template, callback stage
  and a generic exception category to stderr. It omits query strings,
  headers, message content, custom exception names and exception text.
  Return `None` for a quiet denial before upgrade.
* At most 16 socket sessions across all paths, including pending
  connectors. Excess connections receive 503. Each session gets 60
  seconds from admission, 64 incoming messages including ping and pong,
  and 4 KiB per complete input or reply. The same binary, size
  and handler error close codes above apply. A deadline closes with 1001
  after upgrade. Sending a close frame gets up to one additional second.
* Ctrl+C stops the server. Cancellation is cooperative on the shared
  asyncio loop. Keep callbacks nonblocking. For text callbacks, a client
  disconnect may only be observed after the callback returns. A deadline
  or disconnect cannot undo a write. No automatic retries or durable
  sessions. Use only with trusted local applications.
