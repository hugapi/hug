# Upgrading to hug 2.7

## Falcon compatibility

hug accepts Falcon 2, 3, and 4. Upgrading hug can also upgrade Falcon. Applications
that call Falcon directly should use keyword arguments for HTTP errors, for example
`hug.HTTPBadRequest(title="Invalid request", description="Expected a name")`.
Use `response.data` for bytes. Falcon 4 removed `response.body`. The default
CORS policy from 2.6.2 is unchanged.

## Requests and routing

Route parameters take precedence over query parameters and JSON fields. The
`body` argument always receives the whole parsed payload, including a field
literally named `body`. By default, other JSON fields still override same-named
query parameters. Use `unpack_body=False` to keep those sources separate.

```python
import hug

@hug.post("/orders/{order_id}", unpack_body=False)
def submit(order_id, body, preview=False):
    return {"order": order_id, "payload": body, "preview": preview}
```

Send JSON arrays with `requests.post(url, json={"ips": ["127.0.0.1"]})`.
Form encoding cannot distinguish a single value from a one-element list.
Use `hug.types.multiple` for fields that should always be lists.
Malformed JSON now returns 400. Use `parse_body="raw"` to receive bytes.
With `parse_body=False`, read `request.bounded_stream` yourself.

Falcon's legacy query parsing treats unescaped commas as separators. To keep
JSON or other comma-containing strings intact, set
`api.http.auto_parse_qs_csv = False` before building the server. Use
`hug.types.DelimitedList[int](split_repeated=True)` on individual fields
to flatten repeated and encoded values such as `n=1%2C2&n=3,4`.

Use object decorators on **both** the class and its methods. Class properties
are no longer evaluated while discovering decorated methods.

```python
@hug.object.urls(prefixes="/api")
class Reports:
    @hug.object.get("/reports")
    def list_reports(self):
        return []
```

Prefixes and suffixes add aliases. Use `include_base=False` together with a
prefix or suffix to omit the original URL. An extended API now merges each
method's versions instead of replacing the whole method.

## Type hints and error handlers

Generic annotations such as `List[str]`, `Union[int, str]` and `Optional[int]`
describe values. They do not validate, coerce, or convert errors. Use an explicit
hug converter when you need conversion. A validator that declares `context`
receives the request context. Other callables, including `dict`, receive only
the supplied value. A validator raising `TypeError` runs once.

Exception handlers may request `body` for an already parsed request. A typed
`exception` parameter receives the original object. A custom `@hug.not_found()`
handler can use `exception=None` to distinguish a raised HTTPNotFound from
an unmatched URL. A directive can request another directive by annotation.
Circular dependencies raise ValueError.

## Documentation and testing

The default documentation is part of hug's 404 response. Register an explicit
route for a 200 response. OpenAPI generation covers public HTTP routes, explicit
versions, basic annotated parameters, and common JSON bodies. Review the
generated document before publishing, especially for custom converters,
authentication, alternative media types, and response schemas.

```python
api = hug.API(__name__)

@hug.get("/openapi.json", private=True)
def specification():
    return api.http.openapi(title="Reports", version="1.0.0")

@hug.get("/documentation", private=True)
def documentation():
    return api.http.documentation()
```

Here `private=True` excludes a route from documentation. It does not restrict
access. Publish these endpoints only if intended. For tests that share a fixed
set of routes, construct `client = hug.test.Client(api)` once and call
`client.get("/reports")`. Rebuild the client after registering new routes.

The wheel contains typing stubs for common decorators and test calls.
When ujson 5+ is installed, hug can use it for parsing. Output involving hug's
custom converters still uses the standard library to preserve decimal strings.
Set `HUG_USE_UJSON=0` before importing hug to use the standard library throughout.

## Logging and CLI

```python
import logging

logger = logging.getLogger("reports")
logger.setLevel(logging.INFO)
logger.addHandler(logging.StreamHandler())
api.http.add_middleware(hug.middleware.LogMiddleware(logger, exclude_methods=["GET"]))
```

The development server writes its own access log independently. Set your
formatter on the logger's handler for structured application logs. A function
parameter named `output` is ordinary command input. Configure the formatter on
the decorator, for example `@hug.cli(output=hug.output_format.pretty_json)`.
