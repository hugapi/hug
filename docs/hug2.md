# Everything Hug 2 made easy

## Add a managed Python call

Start with a function, then choose its interfaces independently. Save this in `demo.py`.

```python
import sys
import hug
from hug.asgi import Application

@hug.local()
@hug.cli()
@hug.mcp()
@hug.web()
@hug.ui()
@hug.tui()
@hug.get("/add")
def add(a: int, b: int) -> int:
    """Add two whole numbers."""
    return a + b

app = Application(sys.modules[__name__], host="127.0.0.1:8080")
```

```python
from demo import add
import hug

assert add("1", "2") == 3
assert hug.call(add, "1", "2") == 3
assert add.raw("1", "2") == "12"
assert "a" in add("x", "2")["errors"]
```

Without `@hug.local()`, `add("1", "2")` keeps ordinary Python semantics.
Use `hug.call(add, "1", "2")` for one managed call. Await async functions.
Python binding still rejects duplicate arguments and unknown keywords. Missing required
fields and failed conversions normally return an `errors` mapping. Local errors can
contain the original input. Never relay them as public diagnostics.

Run `hug inspect demo.py` for import-free selection and `hug run demo.py add 1 2`
for the command. With the optional interfaces installed, try
`hug ui demo.py`, `hug web --no-open demo.py`, `hug tui demo.py` or
`python -I -m hug._mcp demo.py`. A local decorator alone does not publish a function.
Only run trusted applications. A managed call can perform writes.

## Choose authority once

```python
import hug

routes = hug.Group()

def identify(token):
    return "reader" if token == "demo" else None

@routes.get("/me", requires=hug.auth.bearer(identify))
def me(user: hug.directives.user):
    return user

with hug.use.Local(routes) as service:
    assert service.get("/me").status_code == 403
    assert service.get("/me", headers={"Authorization": "Bearer demo"}).data == "reader"
```

The example token is synthetic. Keep real credentials out of code, descriptions
and logs. Basic takes a two-argument verifier, bearer strips its scheme, token passes
the complete Authorization value, and api_key reads X-Api-Key. Use api_key alone.
A denied request returns 403. A request-only requirement also denies a managed
Python call without credentials. For private `provide=` inputs, use the registered
route through `hug.use.Local`. Direct raw calls are trusted Python, never a security
boundary. Attach different policies to separate wrappers around a shared core.

## Serve and switch destinations

Install Uvicorn in the same environment. From the directory containing demo.py run

```sh
python -m uvicorn demo:app --host 127.0.0.1 --port 8080 --lifespan on --no-proxy-headers
```

```python
import demo
import hug

def total(service):
    return service.get("/add", a=1, b=2).data

assert total(hug.use.Local(demo)) == 3
assert total(hug.use.HTTP("http://127.0.0.1:8080")) == 3
```

Both clients return `data`, `status_code` and `headers`. Set `raise_on=(403, 500)`
to raise `hug.use.ServiceError` with a response. Keep Local open as a context manager
to share application resources. HTTP uses one connection per request and follows
no redirects. Use `service.operation(hug.openapi(routes), operation_id)` to bind
a described scalar operation with named inputs. Supply a trusted description.
For MCP use `await hug.use.MCP(session).request("add", a=1, b=2)` with an
initialized SDK session. Socket uses bounded TCP or UDP messages and returns
a BytesIO. These transports have different framing and error semantics.

Keep the exact host in sync with the listener. For a trusted prefix-stripping
proxy, set `prefix="/tools"` on Application and `--root-path /tools` on Uvicorn.
The ASGI scope must include that exact prefix in both root_path and path.
Forwarded headers do not establish authority. The local bridge accepts HTTP and
WS. Each worker owns its lifespan, thread, provider state and limits. Multiple
workers require externally coordinated writes and sessions. See [ASGI](asgi.md)
for admission, cancellation and cleanup.

## Reference and migration matrix

| Area | Available | Remaining differences |
| --- | --- | --- |
| Python | `@hug.local()`, `hug.call`, `__wrapped__`, `raw`, instance methods, async, `map_params`, `version`, `directives`, `validate`, `raise_on_invalid`, `transform`, `output`, `on_invalid`, `output_invalid` | No wholesale Falcon API. Async calls need await. Explicit False from a requirement denies. Generic return annotations describe data. |
| Injection | `@hug.directive()`, context factory, delete context, synchronous cleanup, user and api_version | No automatic injection by arbitrary public parameter name. Use Hug 3 providers for async resources. |
| Types | `@hug.type()`, number, text, decimal, uuid, smart_boolean, DelimitedList, InlineDictionary, OneOf, Mapping, Nullable, Chain, InRange, UUID, Decimal, Path, dates, enums and scalar Annotated bounds | Decimal travels as finite text. Paths confer no read permission. Typed lists use repeated text fields. Arbitrary nested containers are local only. No full schema parity. |
| Responses | Public projection before HTTP output, text, JSON, PNG and MP4 file formatters, FileResponse, redirect.to, Response | Files are bounded downloads. Use `@hug.stream` for incremental NDJSON or SSE. No movie seeking or automatic redirect to a returned callable. |
| HTTP | TestClient, hug.test methods, ASGI, opt-in local WSGI, version paths, requires, exception handlers, object methods, extend_api | TestClient and ASGI add request/response middleware, form decoding, static, sink, not_found and version header/query support. Native listener capabilities differ. |
| Models | Existing Pydantic v2 plan, Marshmallow field conversion and local schema load/dump | Keep timestamps timezone-aware. Migrate private database sessions to scoped providers. Sensitive fields require an explicit adapter. |
| UI and tools | The shared runtime field plan serves CLI, HTTP, Flutter, TUI and MCP | Static readers do not execute converters. Custom controls, generated clients, schema examples and version diffs need further coverage. |

Supply `versions=1` or `versions=range(2,5)` for explicit /v1 or /v2 through /v4
routes. Use distinct function names for import-free review. X-API-Version and
api_version select a version in TestClient and ASGI. Conflicts return 400.
Choose `default_version=` explicitly. Set `deprecated=True` for OpenAPI.

The ASGI and in-process form adapters accept at most 64 KiB, 64 URL-encoded fields
or 32 multipart fields. A multipart `body: hug.input_format.upload` maps field
names to bytes or text. Files are never saved automatically. Only serve a fixed,
trusted static directory. Keep mutable uploads outside it.

For content negotiation pass `negotiation=hug.output_format.Negotiation(
{"application/json": hug.output_format.json, "text/plain": hug.output_format.text},
suffixes={"txt": "text/plain"})` to TestClient or Application. Scope this to
GET APIs that return JSON. Suffixes are explicit aliases. Reserve them in the
route design. An unacceptable format yields 406 before invoking the handler.

## Reproduce the comparison

Install a checkout-built Hug 3 wheel in a disposable environment. Use Python 3.12
and a separate environment for the archived source. From the repository root run

```sh
export TMPDIR="$HOME/.cache/hug-compat"
mkdir -p "$TMPDIR"
python3.12 -m venv "$TMPDIR/oracle-env"
"$TMPDIR/oracle-env/bin/python" -m pip install -r tools/hug2/requirements.txt
python -m pip install -r tools/hug2/requirements.txt
python tools/hug2/compare.py "$TMPDIR/oracle-env/bin/python" > "$TMPDIR/report.json"
```

The probe archives commit `c588961850408aa1956296125e0132acd9fd84d7`, inventories
example files and Python API candidates, then runs each selected example in fresh
interpreters. It blocks socket connections, substitutes a fixed news response
and uses SQLite in memory. It exits nonzero on differences. No live credentials
or network service are needed. Review the report before changing any expectation.
