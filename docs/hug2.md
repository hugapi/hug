# Everything Hug 2 made easy

## Start with ordinary inputs

Save this as `demo.py` and run `hug serve demo.py --port 8000` or
`hug -f demo.py -p 8000`. Both listen on loopback. Omit the port for an
available port. Open the printed URL for the interactive documentation.
If a file has no HTTP registrations, Hug can infer POST routes from its
public functions. Review them with `--preview` or require registrations
with `--explicit`.

```python
import hug

@hug.get("/hello/{team}")
def hello(team, name):
    return f"Hello {name} from {team}"

@hug.post(examples="name=Ada&count=2")
def echo(name, count: int = 1):
    return name * count
```

Try `/hello/hug?name=Ada` or POST `{"name":"Ada"}` to `/echo`.
Required public HTTP arguments without annotations default to text.
Use annotations for numbers and structured inputs. On POST, a bare
`body` receives the whole JSON value, form fields or multipart mapping.
`request` supplies request metadata and `response` allows a plain GET or
POST handler to set an error status. Hug reserves untyped `hug_*` and
`api_version` arguments for directives. Use a provider for identity.
Ordinary names such as `user` and `session` are public inputs. Documentation examples
do not alter binding. Use `request_examples=` for nested JSON documents.
Supply each argument once. Conflicting path, query and body values,
repeated scalars and undeclared fields are rejected.

Return bytes directly for a binary response. Annotate the return as
`bytes` to document it. Decode text explicitly if it belongs in JSON.
To reuse a calculation, call a shared function and return its result.
Returning a function object never dispatches a second request.

A command with one positional list accepts both `add 1 2 3` and
`add --numbers 1 --numbers 2 --numbers 3`. Keyword-only lists and
commands with multiple inputs use named options.

For direct calls, `hug.use.HTTP(url, timeout=5).get("items", timeout=(1, 3))`
sets connect and read timeouts for one request. Each limit is in seconds,
above zero and at most 300. Use `json_transport=False` only for direct
requests that intentionally send parameters in the URL. URLs can appear in
logs. Contract-bound operations with bodies require JSON. Local calls accept
the timeout options for interchangeability and run synchronously without a
network deadline. Pass `fields={"timeout": 1}` to send an application field
named `timeout`.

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

For a managed Python call, annotate each extra argument with its element type.

```python
import hug

@hug.local()
def invoice(*prices: int, **fees: int):
    return sum(prices) + sum(fees.values())

assert invoice("4", "5", shipping="2") == 11
issues = invoice("4", "oops", shipping="bad")["errors"]
assert 1 in issues["prices"] and "shipping" in issues["fees"]
```

Each annotated group accepts up to 4,096 values. Errors use zero-based
indexes within `*prices` and the original keys within `**fees`.
`raise_on_invalid=True` raises the first conversion failure.
`validate=False` leaves values untouched. Use named parameters for
directives and `map_params` aliases. This is a managed Python feature.
For interfaces with a fixed field list, declare a collection parameter.
Hug 2 raised `IndexError` on extra positional values and passed extra
keyword values through unchanged.

In managed Python inputs, forwarding annotations preserve supplied values
without runtime type checking. These include `Unpack`, starred tuples,
`ParamSpec`, type variables, `object`, `Any`, `Self`, `LiteralString`,
`type[User]`, protocols, abstract collection interfaces, callable signatures
and unions with several non-null alternatives. This also applies inside
collections, type aliases, `Annotated` and optional inputs. Concrete converters
and constraints still run. For instance, `int | None` converts non-null values
to integers, and `Annotated[int, hug.Range(ge=1)]` rejects zero.
Use an explicit converter when you need validation for a forwarded value.

You can put `@hug.local()` above or below `@classmethod` or `@staticmethod`.
A class method receives the class through which it was called, including
subclasses. For raw access, pass the receiver explicitly just as you would
to the original unbound function, for example `Account.credit.raw(Account, "5")`.

For a prefilled call, register the original function and then create a
plain `functools.partial`. Pass that partial to `hug.call` to convert both
prefilled and supplied arguments and run the original checks once.

```python
from functools import partial
import hug

def subtotal(count: int, price: int):
    return count * price

pair = partial(subtotal, "2")
assert hug.call(pair, "4") == 8
```

If you use `@hug.local()`, apply it before creating the partial. Normal
Python keyword overrides still work. Hug rejects direct registration of
partials because their reduced signatures can hide inputs used by policy.
Keep the original function's checks and signature on that function.
The separate `hug.form` resource binding rules are unchanged.

Managed calls also apply `@hug.require` before the handler and `@hug.ensure`
to its public result. You can opt in for a single bound method call without
changing other callers.

```python
class Ledger:
    @hug.require(lambda amount: amount > 0, field="amount", message="Enter a positive amount.")
    @hug.ensure(lambda result, amount: result == amount)
    def credit(self, amount: int = 1) -> int:
        return amount

ledger = Ledger()
assert ledger.credit("3") == "3"
assert hug.call(ledger.credit, "3") == 3
```

Passing `"-1"` to the managed call raises `hug.InputError` before credit runs.
A failed output guarantee raises a `ValueError` after the handler has run.
Check for saved changes before retrying. Registering `ledger.credit` with
a CLI or HTTP group keeps both rules. A predicate receives the converted
argument even when the caller supplied a positional value in place of a default.

Run `hug inspect demo.py` for import-free selection and `hug run demo.py add 1 2`
for the command. With the optional interfaces installed, try
`hug ui demo.py`, `hug web --no-open demo.py`, `hug tui demo.py` or
`python -I -m hug._mcp demo.py`. A local decorator alone does not publish a function.
Only run trusted applications. A managed call can perform writes.

## Reuse a converter

```python
import hug

@hug.type(extend=hug.types.greater_than(0), error_text="Choose a positive quantity.")
def quantity(value):
    return value

@hug.local()
@hug.get("/label")
def label(name: hug.types.length(1, 20), count: quantity):
    return [name] * min(count, 5)

assert label("Box", "2") == ["Box", "Box"]
assert "count" in label("Box", "0")["errors"]
```

`length` and `in_range` include the lower bound and exclude the upper bound.
`less_than`, `greater_than`, `shorter_than` and `longer_than` are strict.
`cut_off(n)` keeps the first n characters. `Multiple[int]()` lifts a single
input into a list. Use `DelimitedList[int](",")` to split one string.
`InlineDictionary[str, int]()` parses `x:1|y:2`. These helpers allow up to
4,096 entries. `multi` tries conversions in order on ordinary input errors.
Unexpected exceptions propagate. `json` accepts JSON text or comma-split
fragments and enforces the same byte, depth and duplicate-key checks as the
body decoder. On the wire, `hug.types.json` is a text field containing JSON.
Use a model for structured request bodies. `Multiple[int]()` accepts repeated
query fields and JSON integer arrays, with the native limit of 128 entries. Parsed Python objects passed directly are trusted inputs.

For an ordered, immutable input, declare a homogeneous tuple.

```python
import hug

@hug.get("/total")
@hug.cli()
@hug.local()
def total(values: tuple[int, ...]) -> int:
    return sum(values)

assert total(["1", "2"]) == 3
```

Save this as `totals.py`. Try `hug run totals.py total --values 1 --values 2`
or request `/total?values=1&values=2`. CLI options and query fields preserve
order and duplicates. A JSON POST accepts an array of typed items, including
an empty array. Each wire input allows up to 128 items of one scalar type
(`int`, `float`, `bool` or `str`). Flutter and terminal forms offer an item
editor for both lists and tuples. Use a separate record for a fixed set of
different input types. To keep tuples in a typed client, [declare the
container in its stub](use.md).

Use `hug.types.accept(converter)` for an existing callable. With
`accept_context=True`, declare a parameter named `context`. Converters on
the same operation share its invocation context, including converters inside
`Chain`, `Nullable`, `multi`, delimited lists and `Annotated`. Every ordinary
HTTP operation runs the declaring module's context hooks, even without a
directive. Streams, pages and registered HTTP forms reject module context
hooks and converters that require request context at startup. This also
applies to protected forms whose converters previously received `None`.
Use a plain input or a context-independent converter. Keep identity checks
in a provider. A provider does not supply converter context. Actions embedded
with `hug.form(action)` have a separate invocation context. Do not rely on
HTTP context there. Instantiate converter classes in annotations, for example
`hug.types.DelimitedList[int]()`. A subclass overriding
a converter with contextual items must accept and forward `context=`.
In managed Python, a plain converter such as `def quantity(value, *, context)`
also receives that call's context. Hug calls it once, including when the
converter raises `TypeError`. Use `@hug.type(accept_context=True)` to
declare a contextual wire converter.

Local converters propagate context through list, tuple, set and dictionary
annotations used with `extend=` as well. HTTP dataclass fields and rows
share that request’s context. A failed conversion names the field, for
example `main.units` or `others[1].units`. Use `requires=` or a provider for explicit authorization. Keep application exceptions
private and use `error_text=` for public validation messages.

## Port a module

`@hug.startup()` runs synchronous or asynchronous initializers in declaration
order at each module worker startup. A callback can take `api` or no arguments.
Register middleware at module scope before startup. Registering it from a
startup callback is refused to avoid adding a copy on every lifespan.
Use `@hug.lifespan` to release resources after serving. Reuse a test client
to keep a single lifespan across several calls.

`@hug.cli(version="2.3")` enables `command --version` and permits plain
multiword help text where an annotation cannot be a Python expression.
Prefer `Annotated[str, hug.Argument(help="The name")]` for new commands.
A bare `list = None` command parameter takes repeated text options.
`@hug.extend_api(sub_command="child")` groups included commands under
`child`, keeping HTTP paths independent.

In legacy HTTP, a fixed GET with only untyped `**kwargs` accepts no query
fields. Declare any inputs explicitly. A plain GET or POST with an untyped
result may assign a standard error status such as `response.status = "400 Bad Request"`
on the implicit `response` parameter. Use `hug.Response` for headers, redirects,
typed results, providers or combined formats. The helpers `hug.redirect.permanent`,
`found`, `see_other` and `temporary` send 301, 302, 303 and 307 respectively.

`output=hug.output_format.html` serves trusted HTML strings without escaping.
The PNG formatter also accepts an unannotated handler returning a plain
`PIL.Image.Image` in RGB, RGBA or L mode up to four megapixels. It encodes the
pixels without copying image metadata. Call `.copy()` on an opened image to
materialize pixels from a file-specific Pillow subclass. Downloads are capped at 16 MiB.

An exact `io.BytesIO` may instead supply an already encoded PNG at its current
cursor. Hug checks the signature and 16 MiB limit and preserves all bytes,
including metadata. Only use this with trusted renderers. For indented JSON
use `output=hug.output_format.pretty_json`. Projection precedes formatting. The same four-space UTF-8 output is available through Accept and suffix negotiation.

HTTP decorators accept `status_code=201` or `status_code="201 Created"`.
Choose one of `status=` and `status_code=`. Accessing `hug.falcon` imports
the optional installed Falcon package. A tuple of up to 64 distinct paths
registers aliases with the same requirements, versions and provider bindings.
For example, use `@hug.get(("/jobs", "/jobs/{job}"))` with `job: str`.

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
Default clients receive 403 on denial. In legacy HTTP mode a missing or
invalid credential returns 401 with the scheme challenge. A separate
permission denial remains 403. A verifier can declare a trailing `context`
parameter. A verifier exception never triggers a second attempt. A request-only requirement also denies a managed
Python call without credentials. For private `provide=` inputs, use the registered
route through `hug.use.Local`. Direct raw calls are trusted Python, never a security
boundary. Attach different policies to separate wrappers around a shared core.

## Serve and switch destinations

For typed clients and config-only switches, follow [Decide where a Python
function runs](use.md). The same `inventory.reserve(42, quantity=3)` call is
tested over five destinations including an offline AWS fixture.
For dataclass operations, [declare the public record fields](use.md#share-a-record-contract)
with `TypedDict` in a client stub. Local, HTTP and MCP check the projected
shape and restore nested UUID and Decimal values. Use `NotRequired[T]` for
keys that may be omitted, or `Required[T]` inside a `total=False` record.
A field typed as `T | None` accepts JSON null. Use `NotRequired[T | None]`
to allow [both omission and null](use.md#distinguish-omission-from-null).
For string literals, enum members and flat Pydantic inputs, see
[choice and model contracts](use.md#share-string-choices-and-model-inputs).
Legacy model result reconstruction still needs an explicit adapter.
For public parameters and dataclass inputs annotated with `Decimal` or
`UUID`, declare native Python defaults such as `Decimal("1.20")` or
`UUID(int=1)`. Hug publishes text in the schema and leaves omitted values
to Python. A quoted string in the Python signature or a nonfinite Decimal
now fails during field planning. Earlier builds recommended text, which
could leave the handler with a string and cause a result projection error.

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

For legacy clients set `legacy_http=True` on `hug.asgi.Application` or
`hug.TestClient`. The old `hug.test` helpers and local WSGI adapter select
this mode. It adds a UTF-8 charset to JSON, converts a 400 JSON object
containing only a list of distinct public field errors into a field map,
and preserves timezone-naive datetimes as ISO text in dynamic responses.
This also applies to application errors matching that shape. Duplicate or
unaddressed errors stay in list form. Use an explicit offset for new APIs.
Keep `hug.type(error_text=...)` messages suitable for public display.

A legacy request with missing or invalid fields must pass `requires=`
before the caller receives field errors. For example, a protected quote
needs a credential even when the client forgets the quantity.

```python
import hug

quotes = hug.Group()

@quotes.get("/quote", requires=hug.auth.api_key(lambda key: key == "fixture"))
def quote(quantity: int) -> int:
    return quantity * 5

with hug.test.Client(quotes) as client:
    assert client.get("/quote").status_code == 401
    headers = {"X-Api-Key": "fixture"}
    assert client.get("/quote", headers=headers).status_code == 400
    assert client.get("/quote", headers=headers, quantity=3).data == 15
```

The example uses a fixed test key. Supply your own verifier for real
requests. The native binder collects field errors without running application
code. Legacy mode checks the requirements once before returning these errors,
skips directives and providers on binding failure and releases the context.
A `delete_context` hook can accept `errors=None` to receive the native field
messages after successful authorization. Unexpected HTTP verifier failures
produce a generic requirement error to avoid logging credentials. Local handler
tracebacks follow the usual route diagnostics. Malformed transport data, invalid
input locations and unsupported routes can still fail earlier. Ordinary Hug 3
keeps its validation order. See [callback deadlines](deadlines.md) for
capacity and cleanup when a verifier blocks.

Use `with hug.test.Client(app) as client:` to reuse a single router and
lifespan across calls. Outside the block each request opens and closes its own
lifespan. Untimed synchronous test handlers run on the calling thread,
which preserves thread-local fixtures such as in-memory SQLite. Inside an
already running asyncio loop they use a worker instead. A nested
fixture on that runtime thread is refused. Use a separate thread for a nested
client. Timed handlers, ordinary TestClient, WSGI and ASGI still use workers.
Use a shared database for those workers. A response has `status` such as `"200 OK"`, numeric `status_code`,
`headers_dict` and `data`. This adapter accepts relative paths, query_string
and GET field dictionaries. For other hosts or schemes use ASGI.

In legacy HTTP mode a required untyped `request` receives the current
request. Use `request: hug.directives.request` for explicit injection.
A fixed POST route with a single untyped `body` receives the entire JSON
document or multipart fields. The document and its encoded envelope each
have a 64 KiB limit. Duplicate keys and nesting beyond 64 levels are refused.
Prefer typed public fields for schema generation. An untyped `hug_timer`
receives elapsed seconds through `float(hug_timer)` in managed Python calls
and legacy HTTP. Its default sets rounding precision. New code can annotate
a timer explicitly with `hug.directives.Timer`.

## Reference and migration matrix

| Area | Available | Remaining differences |
| --- | --- | --- |
| Python | `@hug.local()`, `hug.call`, `__wrapped__`, `raw`, instance methods, async, `map_params`, `version`, `directives`, `validate`, `raise_on_invalid`, `transform`, `output`, `on_invalid`, `output_invalid` | No wholesale Falcon API. Async calls need await. Explicit False from a requirement denies. Generic return annotations describe data. |
| Injection | `@hug.directive()`, context factory, delete context, synchronous cleanup, user and api_version | No automatic injection by arbitrary public parameter name. Use Hug 3 providers for async resources. |
| Types | `@hug.type()`, number, text, decimal, uuid, smart_boolean, DelimitedList, InlineDictionary, OneOf, Mapping, Nullable, Chain, InRange, UUID, Decimal, Path, dates, enums and scalar Annotated bounds | Decimal travels as finite text. Paths confer no read permission. Homogeneous scalar lists and tuples accept repeated text fields or typed JSON arrays up to 128 items. Arbitrary nested containers are local only. No full schema parity. |
| Responses | Public projection before HTTP output, text, JSON, PNG and MP4 file formatters, FileResponse, redirect.to, Response | Bounded downloads support [single byte ranges](http-responses.md#text-redirects-and-downloads). Use `@hug.stream` for incremental NDJSON, SSE or bytes. No automatic redirect to a returned callable. |
| HTTP | TestClient, hug.test methods, ASGI, opt-in local WSGI, version paths, requires, exception handlers, object methods, extend_api | TestClient and ASGI add request/response middleware, form decoding, static, sink, not_found and version header/query support. Native listener capabilities differ. |
| Models | `args=`, `hug.types.Schema`, Pydantic v2, Marshmallow field conversion, local load/dump and named or whole JSON schemas | Keep timestamps timezone-aware. Migrate private database sessions to scoped providers. Sensitive fields require an explicit adapter. |
| UI and tools | The shared runtime field plan serves CLI, HTTP, Flutter, TUI and MCP | Static readers do not execute converters. Custom controls and schema examples need more coverage. Explicit stubs cover scalars, bounded lists and tuples, and closed records on Local, HTTP and named MCP. |

For a local WSGI host, pass `hug.wsgi.Application(routes, host="127.0.0.1:8080")`
to a WSGI server after importing `hug.wsgi`. This opt-in adapter opens a legacy
test client per request. It requires an exact Host and plain HTTP, rejects
transfer encoding and accepts up to 65,536 bytes with a known Content-Length.
Use [ASGI](asgi.md) for application-wide lifespan and streaming.

Supply `versions=1` or `versions=range(2,5)` for explicit /v1 or /v2 through /v4
routes. Use distinct function names for import-free review. X-API-Version and
api_version select a version in TestClient and ASGI. Conflicts return 400.
Choose `default_version=` explicitly. A registration accepts up to 100
versions, each a nonnegative integer of at most nine decimal digits.

Use `False` to register the bare URL alongside numbered versions. It is
distinct from numeric zero, which publishes `/v0`. For example, serve this
module through ASGI or use the test client.

```python
import sys
import hug

@hug.get("/release", versions=(False, 0, 2))
def release(hug_api_version):
    return {"version": hug_api_version}

with hug.TestClient(sys.modules[__name__]) as client:
    assert client.get("/release").json() == {"version": None}
    assert client.get("/v0/release").json() == {"version": 0}
    assert client.get("/release?api_version=2").json() == {"version": 2}
    assert client.get("/release?api_version=3").status_code == 404
```

A bare-only registration rejects a requested version that has no matching
numbered operation. Use ASGI for these registrations. The native listener
cannot enforce query and header selection and refuses them. OpenAPI marks
the bare path with `x-hug-unversioned-only`. Import-free file inspection
expands literal path tuples and version ranges in registration order.
The CLI and editor check those published paths for duplicate declarations.
Required HTTP path arguments default to text. Explicit converters take precedence.

On explicitly versioned routes, the unannotated names `api_version` and
`hug_api_version` receive the selected version unless explicitly bound
by `args=`, `inputs=` or a path capture. On numbered routes the
`api_version` query parameter is reserved for selection. Use a different
query name for application data. A JSON body can still contain an explicit
`api_version` field. The caller does not supply an extra field. Use
`version: hug.directives.api_version` for another spelling. For managed
Python calls, `@hug.local(version=2)` supplies a missing `hug_api_version`.
Ordinary Python calls retain the original signature.

A Hug 2 list such as `versions=(None, 1)` accepts unspecified future
versions. Hug 3 rejects this wildcard. List the supported numbers and add
`False` for the bare URL. Standalone `versions=None` is the ordinary
unversioned registration.

Version selectors follow the group prefix and precede the authored route.
A default for GET leaves a POST-only sibling alone. A versioned capture
cannot take over a more specific unversioned endpoint. When the same fixed
route has both declarations, a selector chooses the matching versioned
one. If a default has no matching version, an existing unversioned route
stays available. An explicit selector for an unavailable version of the
same route returns 404. The selector is consumed before binding the
remaining query inputs. When an unversioned handler owns the request,
it retains its own declared `api_version` query input or `X-API-Version`
header. A path or JSON field of that name still binds from its own source.
Stream and page query inputs retain their values. For a native page form,
submit the same query used to render the page. Changing its scope rejects
the write with 409. Declare HEAD separately when needed. A GET-only route
returns 405 for HEAD. When both exist, HEAD uses its own declared inputs.
An explicit mounted URL wins over an implicit capture in another group.
If two mounts have the same implicit path, use the explicit versioned URL
and compare their groups separately with `version_diff`.
Set `deprecated=True` for OpenAPI. Each versioned operation publishes
`x-hug-version` for [mounted clients](use.md#select-a-mounted-version).
`hug.version_diff(app, 1, 2)` compares published paths after removing the version
segment and generated IDs. It returns added, removed and changed operations.
It cannot compare application behavior. For native serving use explicit URL
paths. Header and query selection require TestClient or ASGI.

### Versioned failures

Register handlers in the same module as the operation. This example
uses an explicit failure status and returns only public information.

```python
import hug

@hug.exception(LookupError, versions=range(1, 3), exclude=IndexError,
               status="410 Gone")
def retired(exception):
    return {"message": "This item is no longer available."}

@hug.not_found(versions=(1, 2))
def missing(api_version):
    return {"missing": True, "version": api_version}

@hug.get("/item", versions=range(1, 3))
def item():
    raise KeyError("internal detail")
```

`GET /v1/item` returns 410. A bodyless `GET /unknown?api_version=2`
returns the custom 404 on TestClient and ASGI. A leading `/v2/`,
`X-API-Version: 2` or the query parameter can select a missing-route
handler. On mounted routes the version segment follows the longest
matching versioned group prefix, as in `/api/v2/unknown`. A request
for an unavailable version by header or query can reach its custom 404
without dispatching the unversioned operation or a sink. Conflicting
or malformed selectors return 400, including on missing URLs with
versioned 404 handlers. Hug 2 sometimes returned documentation or the
common 404 for malformed selectors. An unversioned `@hug.not_found()`
supplies the fallback. A 404 returned by a matched handler stays intact.
Keep static files and sinks on their own prefixes.

For exceptions, the selected operation's version chooses the handler
table. Hug uses the unversioned table when that version has no table.
Within a table the closest exception class wins. An excluded subclass
can still reach a broader registered class. Use
`exceptions=(LookupError, ValueError)` for several classes or
`@hug.exception()` for a general handler. Register each class once per
version. A synchronous handler takes no arguments, one parameter named
`exception` (also accepted as keyword-only or with a default), or one
required positional parameter named `error`. Rename other parameters that
receive the exception to `exception`. Hug rejects ambiguous signatures at
registration to keep private errors out of request fields. Legacy request, body and
response injection into exception handlers is unsupported. Choose a 4xx
or 5xx status, defaulting to 500. Authorization
denials, busy responses and input corrections retain their own handling.

### Request and response middleware

Save this example in `hooks.py` and serve the module through ASGI.

```python
import sys
import hug
from hug.asgi import Application

@hug.request_middleware()
def before(request, response):
    request.context["checked"] = True
    response.set_header("X-Service", "orders")

@hug.response_middleware()
def after(request, response, resource):
    if resource is not None and request.context["checked"]:
        response.set_header("X-Route", resource.path)

@hug.get("/orders/{number}")
def read(number: int):
    return number

app = Application(sys.modules[__name__], host="127.0.0.1:8080", concurrency=2)
```

Run `python -m uvicorn hooks:app --host 127.0.0.1 --port 8080 --lifespan on --no-proxy-headers`.
A GET to `/orders/4` returns 4 with `X-Service: orders` and
`X-Route: /orders/{number}`. Response hooks run in reverse registration
order. The native router supplies the matched template. The resource
exposes `method` and `path` and is absent on an unmatched route.
It does not expose Falcon's callable responders.

Legacy hooks share a response header view with `set_header`,
`get_header`, read-only `status` and `status_code`. Header setters use
Hug's normal response header restrictions. The operation's own headers
take precedence over pending request headers. Return the body and status
from the operation. In legacy tests, `result.headers_dict["X-Service"]`
and `result.headers_dict["x-service"]` read the same header. This mapping
is a mutable mapping. Use `dict(result.headers_dict)` for JSON serialization
and `result.headers` to see repeated fields.
Shorter Hug 3 hooks remain available as
`before(request)` and `after(request, response)`. The latter gets the
completed test response with its mutable header collection.

Use `@hug.middleware_class()` on a no-argument class with
`process_request`, `process_response` or both. A fourth positional
argument to `process_response` receives true for completed responses
below 500, including field corrections. Keep state on the request because
the class instance is shared. For a single generator, use this pattern.

```python
@hug.reqresp_middleware()
def mark(request):
    response, resource = yield request
    response.set_header("X-Result", str(response.status_code))
    yield response
```

Use synchronous hooks. Return None or pass through the original request
or response. A generator can also use a bare yield and finish after setting
headers. Use `request.env` for per-request application entries. It starts
empty and does not contain server or process variables. Request hooks may
replace `request.context` without changing the legacy authentication challenge
or validation error handling.

Variadic hooks receive two request arguments, three response arguments
or four arguments for a class response method. For optional arguments
use `response` or `resp`, `resource` or `route`, and `req_succeeded`.
Other optional parameters keep their defaults. Raise `PermissionError` in a request
hook to deny dispatch. Put cleanup in a generator's `finally` block.
Hug closes each generator on its own request, even on early rejection.
Transport rejections can precede middleware. A denied request or an
intercepted CORS preflight skips ordinary response hooks. Use `provide=`
for route-specific access checks. Pass `api=` to these decorators for a
loaded module, its name or its `hug.API`. Register hooks before startup.

Register `hug.middleware.LogMiddleware()` with `hug.API(__name__).add_middleware`
to record method, status and byte count. SessionMiddleware requires an
application store with exists, get and set. Supply atomic commit_session
for concurrent use. The store owns expiry, revocation and capacity. By default
the cookie is Secure, HttpOnly and SameSite=Lax. Use a trusted TLS terminator.
`session: hug.directives.session` receives the session mapping. Only successful
responses persist changes. Session data alone does not establish identity.
Without an `Origin` header, an `OPTIONS` request follows its own route even
when it carries `Access-Control-Request-Method`. Older middleware subclasses
that configure only `origins` and `max_age` default to credentials off.

CORS preflight selects the version and most specific registered path before
checking the requested method. A literal path can shadow a capture. Allowed
request headers default to Content-Type, Authorization and X-Api-Key.
Replace this set with `allow_headers=["Authorization", "Content-Type", "X-Trace"]`.
Use `expose_headers=["X-Page"]` for response fields browser scripts may read.
Register each exact origin with one CORSMiddleware. Wildcards are refused.

```python
api.http.add_middleware(hug.middleware.CORSMiddleware(
    api, allow_origins=["https://app.example"], allow_credentials=True, max_age=30
))
```

Only enable credentials for trusted origins. Hug 3 defaults to False.
Legacy HTTP returns 200 with the registered methods plus OPTIONS and limits
Max-Age to OPTIONS. Modern HTTP returns 204 with the requested method.
For public GETs only, legacy HTTP accepts `cors: hug.directives.cors = "*"`.
Use a fixed path, no credentials, other injected arguments, policies, middleware,
fallbacks or negotiation. This permits simple reads. Use the explicit allowlist
for preflight, authenticated requests and more complex routes.

Plain bool in a managed Python call retains Python truthiness, so the string
`"false"` is true. Use `hug.types.smart_boolean` to parse textual flags.
Native boolean wire fields have their own strict input grammar. Keep a
single shared requirement function when stacking. Repeated references to the
same check run once. Different checks all apply.

The native listener (`hug serve`), ASGI and `hug.TestClient` accept up to 64
URL-encoded fields or 32 multipart parts. The default request size is 64 KiB.
A multipart `body: hug.input_format.upload` maps unique field names to bytes or
text. Use [`hug.UploadFile`](http-uploads.md) for repeated files, filename
and declared media type, and `max_body_size=` to bound a larger request.
Only serve a fixed, trusted static directory. Keep mutable uploads outside it.

Declare `@hug.default_output_format("text/plain")` before routes in a
module. The formatter receives the projected value and returns text. Use
`@hug.output_format.content_type("text/plain")` for a reusable formatter
passed to `output=`. A route-specific formatter takes precedence.
`@hug.default_input_format("text/number")` registers an additional decoder
that receives a byte stream and returns a dictionary of public fields.
The module must be served through TestClient or ASGI. Built-in media types
cannot be replaced. Global defaults are refused.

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
python tools/hug2/compare.py "$TMPDIR/oracle-env/bin/python" --check
python tools/hug2/compare.py "$TMPDIR/oracle-env/bin/python" > "$TMPDIR/report.json"
```

The probe archives commit `c588961850408aa1956296125e0132acd9fd84d7`, inventories
example files and Python API candidates, then runs each selected example in fresh
interpreters. It blocks socket connections, substitutes a fixed news response
and uses SQLite in memory. It exits nonzero on differences. No live credentials
or network service are needed. Review the report before changing any expectation.

A mapped handler exception reaches providers before the public error is
rendered. A valid `hug.redirect.to` is a successful response and lets
providers commit. If cleanup fails, the redirect is withheld. Keep request
middleware on the declaring module. Serving only a group with module
middleware is refused, even for handlers imported from another module.

## Keep converters on a single HTTP route

Use `args=` when the HTTP input or public result needs a different
representation from an existing Python function. Here the service
accepts an integer query field. Ordinary calls keep Python multiplication.

```python
import hug

@hug.get("/double", args={"n": int, "return": int})
def double(n):
    return n * 2

assert double("3") == "33"
```

GET `/double?n=3` returns the JSON number `6`. A non-integer returns 400.
The operation stores a snapshot of the mapping. Hug 3 applies it only
to this HTTP registration, including its path aliases and versions.
Other HTTP registrations use their own declarations. Untouched fields
retain their annotations. An empty mapping leaves them all intact. Hug 2 used the first interface's entire
mapping for the function. Check omitted fields when porting.

Use actual types, `@hug.type` converters or supported Marshmallow fields.
A Marshmallow schema under `"return"` can narrow an unannotated result
or a bare `dict` annotation to named public fields. Declare shared converters
and projections on the function itself. A command, tool, form or managed
Python call refuses to drop an HTTP-only override. To keep separate
contracts, register distinct wrappers around a plain function. To call
the HTTP contract in process, use `hug.use.Local`. Ordinary undecorated
Python calls and explicit `.raw` access keep Python semantics. Keep credentials, providers and directives out of
`args=`. Unknown names, replacement of existing constraints, and changes
to an existing typed result fail during planning.

Only trusted `hug.test` calls without providers support HTTP
`raise_on_invalid=True`. A Python converter exception, including a
Marshmallow `ValidationError`, reaches that test caller. A failed
Marshmallow result projection raises `hug.exceptions.InvalidTypeData`.
Native binding errors such as malformed requests still return 400.
Omit the option on served operations and when generating OpenAPI.
Test invalid requests against HTTP responses there. No endpoint runs
a second time to recover an exception.

## Validate a mutable record

Declare fields with converter instances, functions decorated with `@hug.type`
or nested `hug.types.Schema` classes. A record can inherit one other record.

```python
import hug

class Line(hug.types.Schema):
    title = hug.types.text
    units = hug.types.in_range(1, 10)

@hug.local()
@hug.post("/line")
def save(item: Line) -> Line:
    return item

line = save({"title": "tools", "units": "3"})
assert line.units == 3
line.units = "4"
assert Line(line) is line
```

Assignment validates before replacing a value. Omitted fields read as
`None` in Python. Unknown keys and writes to private fields fail.
For a converter that uses context, pass a fresh dictionary to each call
so validation runs in that call's context. Reconstruct the record to
change a contextual field.

Send `{"item":{"title":"tools","units":3}}` to POST `/line`. JSON requires
all declared fields and the documented scalar types. Use increasing finite
numeric bounds for JSON ranges. The upper limit is exclusive. Invalid
input returns 400 before the handler runs. Corrections identify the
declared field and list index, such as `items[1].units`.

Use `hug.types.number` for an integer field. Bare Python types and
uncalled converter factories raise declaration errors. Custom functions
decorated with `@hug.type` receive text on the wire. Built-in composites
such as `Nullable`, `Multiple`, `Chain` and `one_of` remain local to Python.
Use nested records, a top-level list, or a typed model for structured JSON. For output, select
fields with supported result types or return an explicit public record.
Sensitive field names are refused on input and omitted from public results.
The JSON plan accepts up to 16 nested levels and 512 expanded fields.
Use `list[Line]` for up to 128 rows and `inputs={"items": ("body", "")}`
for a whole-body array on a parameter named `items`.

Only trusted Python construction accepts `Line(data, force=True)`. This
skips conversion and keeps the values in private storage. Assign each
forced field through its public name before passing the record to a
managed call. Projecting an unvalidated or missing required field fails.

## Use a Marshmallow schema on a JSON operation

The optional runtime adapter uses the same native JSON model binding as
Pydantic. This example uses Marshmallow 3.26.

```python
import hug
from marshmallow import Schema, fields, validate

class Line(Schema):
    sku = fields.String(required=True)
    quantity = fields.Integer(required=True, validate=validate.Range(min=1))

orders = hug.Group()

@orders.post("/line", inputs={"line": ("body", "")})
def check(line: Line()) -> Line():
    return line

with hug.TestClient(orders) as client:
    assert client.post("/line", json={"sku": "A", "quantity": 2}).status_code == 200
    assert client.post("/line", json={"sku": "A", "quantity": 0}).status_code == 400
```

For a managed Python call, use a schema instance for both directions.

```python
@hug.local(on_invalid=False)
def normalize(line: Line()) -> Line():
    return line

assert normalize('{"sku":"A","quantity":"2"}') == {"sku": "A", "quantity": 2}
assert "quantity" in normalize({"sku": "A"})["errors"]["line"]
```

The local adapter accepts a dictionary or bounded JSON text and retains
Marshmallow's field errors. Use `raise_on_invalid=True` to catch
`hug.exceptions.InvalidTypeData` and inspect `.reasons`. A schema in
`transform=` can also format the result. Local loading and dumping run
with copies of the schema bound to the current context. For a typed list,
the adapter binds the input schema once for the call. Each direction binds
only its active fields. Hooks can still inspect field metadata. A dump-only
subtree is skipped on input unless a hook explicitly accesses it. Use a
dictionary context for hooks inspecting inactive nested schemas. Custom
field wrappers can store child fields directly on the wrapper. Arbitrary
user-defined containers of child fields are outside this adapter. Nested
factories for active fields resolve when binding, even for omitted keys.
Use nonrecursive schemas with up to 512 fields and 16 nested levels in
each direction. A schema that exceeds these limits raises a configuration
error. Hug binds the local output schema before running the handler.
Application validators, default values and other resources retain their
identity. Make shared validators safe for concurrent use. Store per-call
data in the context.

Local dump hooks on a bare schema can access the original Python result.
Keep their output private. Use `hug.types.MarshmallowReturnSchema(Line())`
to project declared public fields before and after the dump hook.

On HTTP operations with module context hooks, input validators receive
that request's context, including validators in nested schemas. Keep
schema instances and fields copyable. Public output still uses a separate
projection of declared fields. Do not rely on request context in HTTP dump hooks.

Omit `inputs=` to send the same object under the `line` key. The legacy
`hug.types.MarshmallowInputSchema(Line())` and
`hug.types.MarshmallowReturnSchema(Line())` wrappers use the same wire plan. Declare
String, Integer, Float, Boolean or Nested fields with direct public names.
Wire types are checked before load, so a quoted number is rejected for
an integer field. A schema can expand to 512 fields and 16 nested levels.
Each collection accepts up to 128 records. OpenAPI includes required fields,
nullability, numeric Range and string Length. Application validators can
add further checks at runtime. Use finite bounds, explicit optional fields
instead of partial loads, and numbers without `as_string=True`.

The output must supply every dump field. Load-only fields are omitted.
Serialization receives a detached public dictionary and Hug checks the
result again. For SQLAlchemy, load the selected columns and list relationships before returning
the record. Missing columns, lazy attributes and properties cannot trigger
queries or getters during projection. Use separate public schemas for
different views. Field aliases and arbitrary custom field classes need an
explicit adapter. These schema instances require live declarations. Static
inspection never instantiates them.

## Routes that require migration

In legacy HTTP mode a fixed GET or POST with a public secret input or a
Marshmallow input schema outside the supported subset is reserved and unavailable. The client emits
a runtime warning and exposes `client.legacy_issues[(method, path)]` after
startup. Requests to the exact route normally receive 501. When the first
requirement is a built-in Basic, bearer, token or API key check, Hug can
challenge a missing or malformed credential with 401 using the same header
parser as a live Hug 3 route. The legacy client uses the ASGI limit of
100 headers and 16 KiB of header names and values on reserved routes.
Duplicate headers or conflicting authorization on an API key route receive
400. A foreign Host or unlisted Origin receives 403. The built-in
`CORSMiddleware` applies its exact origin allowlist without running custom
middleware or subclasses. A syntactically valid header still receives
501. This says nothing about whether the credential is valid. Hug never
runs the verifier, context factory, policy callbacks or handler on these
reserved method and path pairs. A preflight selecting such a pair also skips
callbacks. An origin listed only on a subclass receives 403. Other methods
on the same path follow their own middleware rules. A custom requirement or wrapper in first position keeps
the 501 response. These rules apply to the legacy test client and to
`hug.asgi.Application(..., legacy_http=True)` after transport validation.
This keeps sibling routes usable without publishing secret inputs or claiming
the unsupported operation works. With generated HTTP docs enabled, startup
fails instead of advertising an unavailable operation. Replace password
parameters with explicit credential verification and use public schema fields. A mounted module can use its parent's legacy context factory
and cleanup. Defining context hooks in both modules requires an explicit
choice.

## Recorded migration gaps

The case baseline in `tools/hug2/cases.json` records exact observed outcomes.
`--check` fails on any changed observation, including a changed oracle. The
full report intentionally returns 1 while differences remain. The inventory
counts 74 archived example files, 56 Python files and public candidates from
29 framework modules. Decorators and imports are syntax evidence. Dynamic
exports and wildcard imports need runtime review. The report compares
same-module names from source, lists unmatched declarations and records
lazy module access separately from behavior. It gives a reason for each
file without its own probe. The 43 example probes
use the archived source unchanged. The remaining Python files include support
modules and examples without an independent probe.

| Observation | Result and migration |
| --- | --- |
| Local binding, options, CLI object, PNG, static file, movie bytes | These probes match, including local lifecycle and mapped validation errors. The original hug.test.cli call uses CliRunner on the registered group. Byte equality does not establish range or streaming behavior. |
| Write once, versions, upload, 404, sink, multiple files | Selected status, body and headers match in compatibility mode. Write once makes two fixture calls. Versioning compares six responses across explicit paths, header and query selection, matching simultaneous selectors and an unversioned sibling. |
| Hello world, Unicode, JSON POST, birthday tests and three quick-start files | Match. The quick-start fixtures freeze the timer and check local calls plus available HTTP routes. The archived tests import Falcon status strings. |
| CLI, repeated options, nested CLI, startup, HTML, 400, redirect, quick server and Pillow | Selected outputs match. The image probe compares bytes and the redirect checks Location. Nested command execution has a separate installed test. |
| Happy birthday | Both selected responses match. Default Hug 3 clients receive an error list. |
| Authentication | Basic success, missing, invalid and malformed credentials, and missing and invalid API keys and tokens match. The separate login operation requires migration. |
| CORS middleware | The unchanged example gets Allow-Credentials by default only on Hug 2. With explicit credentials the versioned preflight and GET match, including headers and handler calls. |
| Per-route wildcard CORS | The public GET matches with and without an Origin header. Use exact origins with CORSMiddleware for other policies. |
| SQLAlchemy | The greeting, protected denial, nested schema output and six committed rows in a fresh session match. Both user creation routes match for missing credentials. The first also matches for `Basic` and the second for `Basic !!!`. Accepting public passwords still requires migration. |
| Marshmallow | The archived date addition matches with legacy HTTP enabled. Default HTTP projection requires an aware datetime or explicit ISO text. |
| Matplotlib | The Agg backend produces the same PNG length and SHA-256 in both pinned environments. |
| TinyDB | Each process starts with an empty database. Basic and API key challenges match, including 401 with a missing job ID. No user or key is created. |
| MongoDB | The original fails on missing `hug.falcon` in the oracle. Hug 3 lists, inserts with 201 and lists again against an in-memory collection. The private `_id` stays in storage. Return an explicit public `id` to expose it. |
| Request, response, class and generator middleware | Three requests match on hook order, status, selected headers and resource presence. The bad integer body differs. Hug 3 returns `n must be an integer.` without repeating the input. |
| Force HTTPS | Falcon 4 lacks the extension’s request protocol attribute. Hug 3 rejects this middleware at registration. Enforce TLS at the proxy and limit forwarded headers to trusted peers. |

53 of 60 observations match, including six local probes, a converter
comparison, eight local and HTTP version selections, and eleven requests covering versioned exception and 404 handlers. A seventh local probe records the variadic difference above and compares the handler call log.
The archived type suite counts as a single differing observation.
Hug 2 passes all 37 tests and Hug 3 passes 31. Six tests cover the following gaps.

* An inline dictionary with a third type argument is rejected instead of silently discarding it.
* Process-wide Marshmallow context hooks are unsupported. Keep context local to an operation.
* Three tests reuse the same converter route. In fresh processes the
  [declared messages](input-errors.md#give-each-converter-a-safe-correction)
  test passes, including multiple failures in one request. The other two
  expect exception text from application code. Public adapters substitute
  `Invalid value.` for undeclared messages.
* The two HTTP `args=` tests both register GET `/hello`. The second fails on
  duplicate registration in the full suite. A separate fresh-process probe
  runs that unchanged test and confirms both expected exceptions.

The remaining 13 Python files are package, helper or setup modules. The SMTP probe uses an in-memory outbox and
compares the recipient and message after cleanup. The socket example uses
a fixed datagram and UTC clock conversion. It checks the destination, payload,
timeout and send count. Neither fixture contacts a live service.

The archived invalid login returns 200. The compatibility client refuses
that public password input with 501. For SQLAlchemy user creation the
differential checks both endpoints with missing credentials and one
malformed Basic header per endpoint. All four 401 responses match,
including the body, content type and challenge. The user count remains
unchanged. Other malformed credentials can produce different messages
and challenge casing. Hug 3 keeps strict Base64 decoding, including
rejection of embedded non-alphabet characters before verification. The unchanged source delta is zero. Each legacy HTTP probe keeps its request
and uses the compatibility test helper. The selected dependency pins are
fixture dependencies, including Falcon, Pillow, Marshmallow and SQLAlchemy.
They are optional to the installed Hug 3 framework. The managed tutorial
adds local, HTTP, CLI, desktop, web, TUI and MCP registrations to one function.
The inventory example separates the ordinary implementation, HTTP registration,
typed stub, destination config and caller. Compare the line counts, imports and
interfaces in the generated report before drawing conclusions about port size.
For the two model probes, `examples/managed/ports.py` provides focused
ports using a scoped SQLite connection and explicit ISO text. They preserve
the two selected response bodies. The database demo creates a fresh
database per request. It does not implement the archived user management
endpoints. The managed tutorial is 21 lines. The inventory implementation
is 38 lines plus 9 lines of HTTP registration, a 5-line contract, a 5-line
config and an 11-line typed caller. Switching transports changes only config.
