# Explore an application API

Run `hug dev app.py` from `examples/inventory`. Open the printed loopback
address to try Swagger UI. The JavaScript and styles ship with Hug.
The browser caches the versioned assets locally. The HTML and embedded
schema stay uncached. No public CDN or external validator is needed.
To follow this example in Hug's own explorer, append `/docs` to the address. Filter for Stock and expand PUT. Use item
7, enter `Bearer demo` in the authorization field and set the JSON body to
`{"stock": 5}`. Choose **Send request**. Expect 201 for the first write
and 200 for a replacement. Expand GET and use the same item and demo
authorization to see the public result. DELETE returns 204. The next GET
returns a typed 404. Restarting this example clears its process-local data.

**Opening the page never submits a request to an operation.** Sending uses
your browser session and can change data. No redirects are followed. The preview shows up to
65,536 UTF-16 code units. **Stop waiting** closes the browser request. It
cannot undo a write. Check the outcome before sending again. The browser
controls cookies. The cURL and Python HTTPX snippets omit browser cookies
and redact entered headers and declared query API keys. Query keys still
travel in the request URL. Review query and body values before
sharing. Use the read-only reference at `/redoc` for a walkthrough without
send controls. Both pages use Hug's own local assets and need JavaScript.

## Configure the home page and unknown URLs

An API group defaults to `root="swagger"` and `not_found="swagger"`.
Browser GET requests that prefer HTML see Swagger UI at an unclaimed
`/`. Unknown paths show the same controls with a visible 404 message and
HTTP status 404. Visiting the page never calls your operations. Use
**Try it out** and **Execute** to send a request.

With an ASGI mount prefix such as `/tools`, both `/tools` and `/tools/`
reach the application root.

A module's `@hug.not_found()` handler on ASGI or TestClient handles
actual misses. It leaves a successful home page or root redirect intact.
Registered routes take precedence, including their method restrictions.
A handler returning 404 keeps its response. Existing ASGI fallback handlers
also take precedence. Ordinary API requests without an HTML preference
keep their original unmatched response by default.

Choose the two defaults independently on the root group.

```python
app = hug.Group(root="swagger", not_found="openapi")
```

| Value | Unclaimed root | Unknown GET path |
| --- | --- | --- |
| `"swagger"` | Interactive Swagger UI | Swagger UI with a 404 banner |
| `"openapi"` | OpenAPI JSON | OpenAPI JSON with status 404 |
| `"docs"` or `"redoc"` | Redirect to the configured page | Link to the configured page |
| A fixed path like `"/help"` | Redirect inside the application | Link to the local page |
| `None` | No default | No default |

The redirects, links and Swagger UI only apply to browser GET requests.
JSON and explicit static responses also apply to programmatic GET requests.
For a custom home page and error body, supply trusted static content.

```python
app = hug.Group(
    root=hug.output_format.html("<h1>Warehouse</h1>"),
    not_found=hug.output_format.json({"error": "Unknown warehouse operation"}),
)
```

A static response supplies only the body and media type. Hug sets the
status to 200 or 404. For dynamic behavior register `@app.get("/")` or
use the existing `@hug.not_found()` hook on the ASGI module.
Setting `docs_url=None` disables the default Swagger fallback too.
The `"openapi"` option requires an enabled JSON route. `docs=False`
disables all documentation defaults on that group.

## Choose what to publish

```python
import hug

app = hug.Group(title="Warehouse", version="1.0", docs_url="/explore",
                redoc_url=None, openapi_url="/spec.json")

@app.put("/items/{sku}", status=201, operation_id="save_stock", tags=["Stock"])
@hug.example(sku=7, stock=5)
def save(sku: int, stock: int) -> int:
    """Preview a stock update without storing it."""
    return stock

hug.mount(app)
```

The default group paths are `/openapi.json`, `/docs` and `/redoc`. Set
an individual URL to `None` to remove that route. The HTML pages embed the
schema even when the JSON route is disabled. Set `docs=False` on the
mounted root group to disable all three, both automatic browser fallbacks
and the Swagger assets. Paths must be fixed and must
avoid other registered routes. Direct module decorators alone do not add
documentation routes. Local `hug dev` also offers Swagger UI for direct
module API declarations at otherwise unmatched browser URLs. A single
function served with `hug serve` uses its own one-operation schema.
When mounting multiple groups, groups mounted with
`docs=False` stay out of the served document. They remain callable. A
single parent group's settings apply to all operations copied by `include`.

Use `hug.openapi(app)` in Python to obtain an independent OpenAPI 3.1
document even with serving disabled. Use
`hug inspect --runtime app.py --openapi > inventory.json` to export the
registered HTTP operations of a trusted module, including routes outside
mounted groups. Both resolve live annotations without running handlers,
providers or examples. Imports themselves can execute code.

Review published docstrings, tags, defaults and examples. Public
dataclass fields follow the response projection. Use `responses={404:
Problem}` to describe an alternate response record. Use `security={"Staff":
{"type": "http", "scheme": "bearer"}}` to describe an authorization header.
The provider must still check access. For [built-in requirements](providers.md#check-access-across-a-group),
Hug derives the scheme and requested OAuth2 scopes from the checks.
A protected operation's path and description remain public in the documentation.

For [Pydantic requests](pydantic.md), the default body wraps each
argument by name. Use `inputs={"order": ("body", "")}` for a model or
list at the root of the JSON document. OpenAPI follows this selection.

Operation names default to the method and normalized path. Set an explicit
`operation_id` to retain client names across path changes or resolve a
collision. Use `@hug.example` for public scalar inputs. With no authored
example, the explorer suggests editable sample values that may need
correction. It does not run validators to generate these suggestions.

For `dict[str, T]`, the result schema describes each value and excludes
keys starting with `_`. A fixed tuple becomes a JSON array with a length
and a schema for each position (`prefixItems`). A variable-length tuple
uses one item schema. Check client support for OpenAPI 3.1 before relying
on positional types. Public string `Literal` and enum outputs list their
wire values, including choices a particular request might never return.
Example inputs are public. Test expectations and exception cases stay
out of the document.

The schema describes declared statuses, typed bodies, known HTTP failures
and timeouts. It cannot predict undeclared dynamic status codes, response
headers, media-type changes or arbitrary dictionary keys. File responses
default to binary downloads. [Streams](streams.md) use `application/x-ndjson`
or `text/event-stream` with an `x-hug-item-schema` for each projected
JSON value. Client support for this extension varies.

## Publish reusable schemas and examples

Declare `schemas={"Stock": Stock}` on the root group to name a public
response record. Operations returning that complete shape refer to
`#/components/schemas/Stock`. A narrower `include=` keeps its own schema.
Naming a type publishes its complete public shape even if no operation
uses it. You can also supply a JSON Schema object by name for an outbound
contract. Review component names and fields before publishing.

On a JSON operation, `request_examples={"small": {"count": 2}}` and
`response_examples={"sample": {"accepted": 2}}` publish named values for
the request and primary response. These examples are public data and
never invoke a handler. Use `openapi_extra={"x-owner": "warehouse"}` on
a group or operation for application extensions. The `x-hug-` namespace
and generated operation fields are reserved.

Use `webhooks={"updated": path_item}` on a group or
`callbacks={"updated": {"{$request.body#/url}": path_item}}` on an operation.
Supply an OpenAPI Path Item object with the outbound method and its
responses. These declarations describe outgoing requests. Your application
owns delivery and access checks. Validate your assembled document with a
3.1 validator, including custom schemas, extension data and references.

For [mounted apps](asgi.md#mount-inventory-under-an-existing-app), use the
served schema and its `servers` entry. File controls send multipart or
raw bytes. The snippets use `upload.bin` as a local placeholder.
[OAuth2 scopes](providers.md#check-access-across-a-group) appear on the
operation. Paste an existing Bearer authorization value to try a request.
The explorer does not issue credentials.

## Generate and exercise clients

Use a disposable environment with the Hug wheel installed and its scripts
on PATH. From the repository root, install the optional verification tools.

```sh
python -m pip install openapi-spec-validator==0.9.0 openapi-python-client==0.30.0
python -I tools/check_openapi_clients.py
```

For TypeScript as well, use Node 22 and a disposable npm prefix.

```sh
prefix=$(mktemp -d)
npm install --prefix "$prefix" --ignore-scripts openapi-typescript@7.10.1 openapi-fetch@0.15.0 typescript@5.9.3
python -I tools/check_openapi_clients.py --typescript "$prefix"
```

The check copies the inventory example, starts a loopback server, validates
the served schema and generates clients in a temporary directory. A second
generated Python client sends small, spooled and over-limit
[multipart requests](http-uploads.md) to a native listener. The
TypeScript check compiles the request code in strict mode before calling
the service. To keep a client for your own trusted export, run either
generator directly in a new output directory.

```sh
openapi-python-client generate --path inventory.json
"$prefix/node_modules/.bin/openapi-typescript" inventory.json -o inventory.d.ts
```

For repeated headers, `openapi-python-client` 0.30 skips operations with
array-valued header parameters. Generate from a separate copy instead.

```python
import json
from pathlib import Path
import hug

document = json.loads(Path("inventory.json").read_text())
client_spec = hug.openapi_for_python_client(document)
Path("client.json").write_text(json.dumps(client_spec))
```

Run `openapi-python-client generate --path client.json` and pass a header
such as `x_color="red,green,blue"`. Hug splits the string on commas.
The original schema keeps its array types. The copy stores each original
header schema under `x-hug-array-schema`.

Use the generated Python package's client or pass the generated TypeScript
`paths` type to `createClient<paths>` from `openapi-fetch`. The inventory
exercise in `tools/check_openapi_clients.py` shows both calls.
