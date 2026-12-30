# Decide where a Python function runs

The inventory example in `examples/inventory_client` keeps the call site stable.
Copy that directory to a disposable folder and run `python shop.py` there with
the Hug wheel installed. Product 42 starts with 12 units. Each successful
reservation writes to a SQLite database beside the example. Use a separate
shared database for distributed workers. This is a private demonstration
without customer authentication.

```python
from typing import TYPE_CHECKING
import hug

if TYPE_CHECKING:
    import catalog as inventory
else:
    inventory = hug.use("inventory", config="services.toml")

print(inventory.get_product(42))
print(inventory.reserve(42, quantity=3))
```

The external `catalog.pyi` supplies
both editor completion and runtime signatures. No server module is required
on a remote client. The installed test runs mypy on the good example and
checks diagnostics for a string product, a positional quantity and assignment
of a count to a string. Dynamic configuration alone cannot tell a static
analyzer which module it represents. Keep the type-only import. Both
`import hug.use` and `from hug.use import HTTP` retain normal module identity.

## Change services.toml

Choose **one** of these tables. The explicit config path wins, then the
`HUG_SERVICES` environment variable, then `~/.config/hug/services.toml`.
File paths in the table are relative to that file. Explicit `interface=`
wins over the table. Treat config as trusted code. Local imports the
configured module. MCP launches the selected script in a Python subprocess.
Missing config, unknown transports and incompatible capabilities fail.
No destination falls back to a local call.

```toml
[services.inventory]
transport = "local"
module = "api"
group = "routes"
interface = "catalog.pyi"
```

Local goes through the HTTP router, requirements, providers and public
response projection. Use `with hug.use.Local(api.routes) as inventory:`
to keep the application open between calls. A raw function call can have
different authority. Supply HTTP credentials separately via `headers=`.
A service protected by HTTP identity needs equivalent explicit permission
at any other destination. Execution workers and MCP have their own trust
boundaries and cannot forward an HTTP credential.

For a loopback host run `python -m uvicorn api:app --host 127.0.0.1 --port 8080 --lifespan on --no-proxy-headers` beside the example.

```toml
[services.inventory]
transport = "http"
interface = "catalog.pyi"
url = "http://127.0.0.1:8080"
timeout = 10
```

For private Unix execution start a server per operation from a folder containing
only inventory.py. Use an absolute private directory owned by your account,
mode 0700, with short socket paths. For example run
`hug serve reserve --socket "$HOME/run/reserve.sock"` and
`hug serve get_product --socket "$HOME/run/get_product.sock"` separately.
Adjust the path in the table to that directory.

```toml
[services.inventory]
transport = "socket"
interface = "catalog.pyi"
socket = "run"
```

For local stdio install the optional MCP SDK. Each synchronous operation
opens a fresh session, checks the listed tool, calls once and closes.
The default deadline is 15 seconds. Use `asyncio.to_thread` in async code
or `await hug.use.MCP(session).request("get_product", product=42)` with an
initialized session.

```toml
[services.inventory]
transport = "mcp"
interface = "catalog.pyi"
script = "inventory.py"
```

The AWS adapter requires an existing reviewed deployment, an explicit profile,
account, region and function mapping. The following values describe the
**offline fixture only**. The fixture replaces the AWS SDK client and uses
the existing version-pinned Lambda adapter and local execution dispatcher.
It makes no AWS calls. The SQLite demo cannot persist across Lambdas.

```toml
[services.inventory]
transport = "aws"
interface = "catalog.pyi"
account = "000000000000"
profile = "offline"
region = "us-west-2"
functions = {get_product = "get_product", reserve = "reserve"}
```

## Raw sockets

For a raw TCP or UDP endpoint, use
`hug.use.Socket((host, port), proto="udp", pool=4, timeout=5)`.
Read bytes with `client.request(message).data.read()`. This contract has no
HTTP status, typed method discovery or automatic retry. An explicit pool
bounds simultaneous exchanges, with zero selecting one slot and a maximum
of 256. Each exchange opens and closes its own socket. Waiting for a slot
can time out before sending. Once transmission begins, a timeout leaves
the outcome unknown. The timeout applies separately to admission and socket
operations and must be positive and at most 300 seconds. Use
`client.settimeout(seconds)` to change it. Path-based execution sockets
retain their fixed protocol and reject pool and timeout options.

## Share a record contract

Run this from `examples/inventory_client` with Hug installed. The server
uses dataclasses in `receipts.py`.
The client only needs `receipts.pyi`,
which declares the projected dictionaries using `from typing import TypedDict`.
The private warehouse field stays on the server.

```python
from decimal import Decimal
from uuid import UUID
import hug
import receipts

routes = hug.Group()
routes.post("/quote")(receipts.quote)
with hug.use.Local(routes, interface="receipts.pyi") as client:
    line = {"item": UUID(int=1), "price": Decimal("3.20"), "quantity": 2}
    receipt = client.quote([line])
    assert receipt == {"lines": [line], "total": Decimal("6.40")}
```

Serve the same routes and use `hug.use.HTTP(url, interface="receipts.pyi")`,
or select a named MCP service with `script="receipts.py"` and
`interface="receipts.pyi"`. Keep the call unchanged. For static checking,
use `import receipts as client` in a `TYPE_CHECKING` branch as in
`shop.py`.

Declare each record before referring to it. If a server dataclass gives
`quantity` a default, separate its input and output in the stub.

```python
from typing import NotRequired, TypedDict

class Input(TypedDict):
    name: str
    quantity: NotRequired[int]

class Output(TypedDict):
    name: str
    quantity: int

def order(items: list[Input]) -> list[Output]: ...
```

Calling `client.order([{"name": "tea"}])` leaves the quantity to the server.
Sending zero overrides the default. Sending `None` fails before discovery.
You can also use `class Input(TypedDict, total=False)` and mark the name
as `Required[str]` with `Required` imported from `typing`. These contracts
check which fields may be omitted. They do not pin the server's default value.
Supply a value explicitly when its exact value matters.

Check the published `required` list for each object. For a required nested
record whose fields all have defaults, send `{}` for that record even if
the Python constructor has a factory for it. A list with
`field(default_factory=list)` can be omitted when its schema permits it.
Input timestamps use local wall time. An integer default on a float input
must fit a signed 64-bit integer and be exactly representable as a float.
Python keeps that integer on omission. Use a float literal such as `2.0`
when the same field is projected as a strict float result.

### Distinguish omission from null

For a dataclass with `quantity: int | None = 2`, declare the input field
as `quantity: NotRequired[int | None]`. If the response always includes
the key, declare the result field as `quantity: int | None`.

| Input sent to the server | Python value |
| --- | --- |
| `{}` | `2` from the dataclass default |
| `{"quantity": None}` | `None` |
| `{"quantity": 0}` | `0` |

Local, HTTP and named MCP accept `T | None` or `Optional[T]` imported from
`typing` for scalar fields and lists of scalars in JSON bodies. Keep
input dataclasses and lists of records non-null. A result can also be
a nullable record or a nullable list of records. A nullable list still
requires valid items. For optional HTTP queries, declare `page: int | None = None`.
Passing `None` omits that query key. A repeated query needs at least one
item when supplied. An empty list raises `ValueError` before dispatch.
Query parameters and path segments cannot carry JSON null.

Use public fields, exact dictionaries and named JSON body arguments. Results can also be
records or lists of records. Closed schemas must agree on required keys,
scalar formats and supported list bounds. Recursive types,
field constraints and arbitrary model construction need a separate client.
The client accepts input record lists of up to 32 rows even when a schema
permits 128. The result limit is 128 rows per list. Each record contract
allows 512 expanded nodes and 16 levels of nesting. A value has a traversal
budget of 65,536 steps including list entries. Keep larger transfers paged.
A malformed success response fails after submission. Check the effects
before retrying. Execution sockets and AWS still require scalar operations.

## Share string choices and model inputs

A client with the route definitions can use the same enum members as the
handler. Omit the argument to leave a value unchanged.

```python
from enum import Enum
from typing import Literal
import hug

class Role(Enum):
    VIEW = "view"
    EDIT = "edit"

routes = hug.Group()

@routes.patch("/role")
def assign(role: Role = hug.UNSET) -> Literal["keep", "view", "edit"]:
    return "keep" if role is hug.UNSET else role.value

client = hug.use.Local(routes)
assert client.assign() == "keep"
assert client.assign(Role.EDIT) == "edit"
```

Local, HTTP and named MCP clients compare the full set of choices before
calling the operation. The order may differ. Contracts support 1 to 128
distinct strings. In a POST stub, import `Literal` from `typing` and write
`def choose(mode: Literal["low", "high"]) -> Literal["low", "high"]: ...`.
Pass strings for literals and enum members for enum annotations. A client
bound only to the OpenAPI document takes strings for either declaration.

For a named POST or PATCH body field annotated with a Pydantic 2.12 model,
pass an instance of that exact class to the route-based client. It copies
explicitly supplied fields and leaves defaults to the server. It never
calls model serializers. Use public, unaliased fields with plain str, int,
bool, float or string choices. Exclusions, nested models, custom constraints
and model result reconstruction need a separate contract. Use a public
`TypedDict` for projected records. Execution sockets and AWS require their
scalar contracts.

## Pass paths as values

Local, HTTP and named MCP accept an explicit path contract. For example,
use this stub for a POST operation that changes a filename extension.

```python
from pathlib import Path

def rename_copy(location: Path) -> Path: ...
```

Calling `client.rename_copy(Path("draft.txt"))` sends the spelling
`"draft.txt"`. A result of `"draft.bak"` becomes `Path("draft.bak")`.
Both sides must agree on platform path syntax. The client rejects NUL
characters and results whose spelling would change during construction.
Omit path defaults. OpenAPI describes a path as ordinary text, so clients
built from the description alone keep strings. No file is uploaded or
opened by this conversion. The application decides which paths it may use.

## Contracts and failures

* Select clients directly with `hug.use.Local(api.routes)`,
  `hug.use.HTTP(url, interface=inventory)`, `hug.use.Socket(path)`,
  `hug.use.MCP("inventory")` or `hug.use.AWS("inventory")`. The last two
  select matching named config. An execution socket without a supplied
  interface describes the requested operation on first attribute access.
* A registered module or group supplies its explicit HTTP signatures.
  Local discovery checks only the requested method. Passing `interface=`
  checks every declared operation. Local and HTTP support GET, DELETE,
  POST and PUT with a declared JSON result.
  Local and HTTP clients also accept [PATCH signatures](first-class.md)
  with named JSON fields. Leave a `hug.UNSET` parameter out of a call
  or pass the sentinel to omit its key. Pass `None` only if the annotation
  permits null. An empty array, zero and false are explicit values.
  A described PATCH operation also uses `hug.UNSET` for optional fields
  without JSON defaults. Raw `client.patch` calls take JSON values directly,
  so leave unchanged keys out of those requests.
  A plain module with an explicit `__all__` or an external function
  stub maps each operation to POST /name. Stub parsing uses the AST and
  literal defaults. Arbitrary imports, executable statements, decorators,
  overloads, variadics, unions of multiple non-null types and model reconstruction are unsupported.
  The checked return types are str, bool, finite float and signed 64-bit int.
  Local, HTTP and named MCP also support
  `from uuid import UUID` and `from decimal import Decimal` in a stub.
  They encode these values as text and reconstruct typed results after
  checking the schema format. Constructor calls such as `Decimal("1.20")`
  cannot be parameter defaults in these import-free stubs. For top-level
  native defaults, use the registered routes as the interface, for example
  `hug.use.HTTP(url, interface=routes)`. For defaulted fields inside a
  record, use `NotRequired` as shown above.

  Local, HTTP and named MCP calls can import
  `date`, `time` and `datetime` from `datetime` in a stub. Inputs use calendar
  dates or local wall clocks with millisecond precision. An offset or a fold
  on a clock input is rejected before dispatch. Return timezone-aware
  timestamps to identify instants. Contract comparison uses the native
  calendar input schema, so a different pattern stops a write before submission.
  Local, HTTP and named MCP also accept required `list[int]`, `list[str]`,
  `list[bool]` and `list[float]` parameters and results. For example, use
  `def adjust(values: list[int]) -> list[int]: ...` in a client stub.
  An explicit stub can also declare a homogeneous tuple of those scalars,
  such as `def reverse(values: tuple[int, ...]) -> tuple[int, ...]: ...`.
  Call it with `client.reverse((1, 2))` to receive `(2, 1)`. The transport
  carries an array. A client generated from OpenAPI alone uses lists because
  the document cannot distinguish a tuple from a list.
  The typed client accepts at most 128 entries in either direction. It copies
  inputs before discovery and checks each element. An empty JSON array is
  valid. Repeated query fields need at least one element. A result beyond
  the client limit raises after execution, so check effects before retrying.
  Unix execution and AWS require scalar contracts.
  Ordinary Python argument binding applies before transport. Richer clients
  need explicit adapters. Use distinct Python names and avoid service method
  names such as get and request.
* Local compiles the live public description. HTTP reads /openapi.json before
  each typed call. Set `description=` to another local path or a trusted
  document. A document snapshot cannot detect subsequent deployment changes.
  HTTP and MCP check public shapes and required fields. Neither protocol
  pins the server between discovery and submission. Unix and AWS also check
  the execution contract and pin a generation for submission. A matching
  shape cannot prove identical business behavior.
* For HTTP style calls `service.get("/items/{id}", url_params={"id":42})`
  and `service.post("/reserve", product=42, quantity=3)` return data,
  status_code and headers. Set `version=2` for /v2 paths. The typed version
  selector requires matching versioned module registrations. Other transports
  use their own generation or tool contract. For a trusted OpenAPI description
  `service.operation(document, operation_id)` creates a keyword-only
  request returning the same response envelope. It checks the destination
  description before each call and refuses a mismatched version or path
  parameter location. GET and DELETE accept path and query fields. POST,
  PUT and PATCH accept path fields, named query fields and JSON bodies. Inputs support scalars, bounded lists and closed JSON records.
  Record and dynamic responses retain their projected JSON shape. A change to
  the operation or shared components requires a fresh description. A server
  without public discovery needs a trusted `HTTP(description=document)`
  snapshot, which cannot detect later changes.
* Typed calls return a checked value for the declared success status, including 201.
  For 204 and 205, declare a `None` result. Catch `hug.use.ServiceError`
  and inspect `exc.response` for service errors. MCP does not supply HTTP
  headers or exact failure codes. Tool errors map to 400. Transport failure
  before discovery can raise an OS or contract error. A timeout or lost reply
  after submission may leave a committed write. Treat `OutcomeUnknown`,
  server errors and malformed results as requiring an outcome check. No
  automatic write retries or redirect following. HTTP timeouts apply to socket
  operations. Execution uses its existing fixed transport limits.

## Select a mounted version

Keep the group prefix in the contract. Pass the server origin as the HTTP
destination when the group itself owns the mount.

```python
import hug

catalog = hug.Group(prefix="/shop")


@catalog.get("/stock/{item}", versions=range(1, 3))
def stock(item: int, version: hug.directives.api_version) -> int:
    return item * version


source = hug.use.Local(catalog, version=2)
assert source.stock(6) == 12
document = hug.openapi(catalog)
read = source.operation(document, "get_shop_v2_stock_item")
assert read(item=9).data == 18
```

When that group is served at the origin, replace the destination with
`hug.use.HTTP(origin, interface=catalog, version=2)`. Both typed methods
use the exact described path `/shop/v2/stock/{item}`. A selector mismatch
stops the call before submission. Older descriptions without
`x-hug-version` support only a leading `/vN/` selector. Raw `get` and
`post` still prepend `/vN` to their argument. For a raw mounted request
use a client without a version and supply the complete path.

## Measure a switch

Run `python -I tools/hug2/measure.py` with the installed wheel, Uvicorn, MCP
and botocore. It times two reads and three reservations per destination in
disposable databases. One Linux run measured median milliseconds of 18.77
local, 17.81 HTTP, 17.76 Unix, 337.39 MCP and 16.68 with the offline AWS
fixture. The 30-byte JSON request took about 2.7 microseconds to encode
and decode in isolation. This tiny sample includes SQLite writes, discovery
and process startup where applicable. It does not estimate cloud latency
or predict sustained throughput.

## Select an installed backend

A trusted service table can select named hooks from a distribution.
The community wheel exercise in `tools/check_community.py` runs this example.

```toml
[services.test]
transport = "extension"
distribution = "meter-demo"
backend = "meter"
contract = "meter"
config_hook = "meter"

[services.test.options]
factor = 3
```

Call `hug.use("test", config="services.toml").scale(14)` to get 42.
The distribution declares a backend factory, an interface hook targeting a
Hug group, and a config hook. The optional config hook accepts the options
as keyword arguments and returns keyword arguments for the factory. The
factory returns a Hug service client, such as `hug.use.Local(routes)`.
Only the selected contract's operations are installed on the public client.
Alternatively supply a reviewed `interface` stub path in place of `contract`.
Hug validates calls and responses through the existing client contract.
Header forwarding is unavailable for extension destinations. The service
selection imports trusted package code. Missing or disabled hooks fail
without choosing another destination.

A backend factory configures an existing typed transport. Use Local or
HTTP for HTTP contracts, an execution Socket for Unix services, a named
MCP client for stdio, or a configured AWS client. Raw sockets and SDK
sessions lack the required typed operations. Use a context manager to
share a Local application lifespan across calls. For a versioned Local or
HTTP contract, set the service table's `version` to the same nonnegative
integer the factory passes to the client. A factory does not implement a
new wire protocol.
