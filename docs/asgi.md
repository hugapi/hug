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
resources, validators, session stores and [middleware](hug2.md#request-and-response-middleware)
can be used concurrently. Use request-scoped providers for resources
that must be created and closed together.
Async Hug handlers use the native client's separate asyncio loop. Keep
ASGI loop objects and request context variables out of handlers. Use Hug
providers for authorization and Hug return annotations for public projection.

Configure the exact Host including any port. Use local HTTP and WS only.
Exactly one Host and at most one matching HTTP Origin are accepted. HTTP can also opt into an exact origin allowlist via CORSMiddleware.
Register each origin once. Credentials require explicit
[`allow_credentials=True`](hug2.md) on trusted origins. Preflight checks
the requested method against the selected version and path without calling
the handler.
The bridge translates those fields to the fixture's local authority after
checking them. Routes binding either as input fail startup. Forwarded
headers never select the authority. Configure the host server's own network,
message and connection limits. This adapter does not terminate TLS or
establish a public deployment policy. Middleware can see private headers and
rewrite requests, so use only trusted middleware.

* Up to 16 active exchanges and eight outstanding native calls. Excess HTTP
  work gets 503. A cancelled queued call is cancelled where possible. A
  running native call can still finish and commit. Never retry writes blindly.
* ASCII headers up to 100 fields and 16 KiB combined, target up to 8 KiB.
  The bridge buffers up to 64 KiB in 1,024 request events within ten seconds.
  An early disconnect stops dispatch. Ordinary responses buffer up to
  16 MiB. Two dedicated threads admit fixed-path NDJSON or SSE streams.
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

Only exact, explicitly mapped WebSocket paths can connect. Return `None`
to deny before acceptance or an async text handler to accept. Returning
`None` from that handler closes normally. The application owns permission,
message validation and every byte of the reply. No HTTP providers, public
projection or schema apply to this separate protocol. Each connection has
a 60-second cooperative deadline and 64 incoming messages, with 4 KiB of
UTF-8 per input or reply. Binary messages close with 1003 and oversized
input with 1009. Handler errors close with 1011 and propagate to the host.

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

Pass a `hug.Group` and a nonempty map of fixed absolute paths. Choose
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
providers and response projection do not run on socket messages. Only
plain text or `None` can leave the handler. Objects are rejected without
serialization. Never include private fields in the text.

* The exact local Host and optional matching HTTP Origin are checked
  before the connector. Duplicate Authorization headers are rejected.
  Returning `None` or raising `PermissionError` in the connector refuses
  the upgrade with HTTP 403. Other connector exceptions return 500.
  After upgrade, handler exceptions including `PermissionError` close
  with 1011. For exceptions, Hug writes the fixed path, callback stage
  and a generic exception category to stderr. It omits query strings,
  headers, message content, custom exception names and exception text.
  Return `None` for a quiet denial before upgrade.
* At most 16 socket sessions across all paths, including pending
  connectors. Excess connections receive 503. Each session gets 60
  seconds from admission, 64 incoming messages including ping and pong,
  and 4 KiB per complete UTF-8 input or reply. The same binary, size
  and handler error close codes above apply. A deadline closes with 1001
  after upgrade. Sending a close frame gets up to one additional second.
* Ctrl+C stops the server. Cancellation is cooperative on the shared
  asyncio loop. Keep callbacks nonblocking. A client disconnect during
  a callback may only be observed after the callback returns. A deadline
  or disconnect cannot undo a write. No automatic retries or durable
  sessions. Use only with trusted local applications.
