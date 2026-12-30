# Bind HTTP inputs

Install Hug with Pydantic 2.12 or newer in the supported 2.x series. Save this
as `shop.py` and run `hug serve shop.py`. PUT JSON such as
`{"price": 12}` to `/items/3?preview=yes`.

```python
import hug
from pydantic import BaseModel

app = hug.Group(validation_status=422)


class Item(BaseModel):
    price: float


@app.put("/items/{item_id}", inputs={"preview": "query"})
def update(item_id: int, item: Item, preview: bool = False):
    return {"id": item_id, "price": item.price, "preview": preview}


hug.mount(app)
```

Hug gathers ordinary POST, PUT and PATCH arguments by name. A query
string can supply some or all of them. Use a JSON object or URL-encoded
form for the rest. For example, this handler accepts `POST /sum/1?a=2`
with either `{"b": 3}` or a form containing `b=3`. It also accepts
`POST /sum/1?a=2&b=3` with no body.

```python
@hug.post("/sum/{n}")
def add(n: int, a: int, b: int):
    return n + a + b
```

Path values cannot be overridden. Supplying the same argument in two
locations fails even if the values agree. Repeated keys within a query
or form are for lists only. JSON values retain their JSON types.
OpenAPI shows the canonical body shape for generated clients.
Use `app.openapi()` to inspect it. For a whole document the request body
also declares `x-hug-parameter`. Typed `hug.use` clients use that name
to verify the Python argument and send its value without an envelope.
On PATCH a model default of `hug.UNSET` distinguishes an omitted document
from a supplied object. Use `"embedded"` for omission of a named property.

* A single remaining model takes the entire JSON object. Flat Pydantic
  models also accept form fields. Use `inputs={"item": "embedded"}` for
  a named JSON property or `inputs={"item": "body"}` for a whole JSON-only
  model or list. With multiple body arguments use named properties.
* For values that should never appear in URLs, restrict the input.
  `inputs={"note": "json"}` requires a named JSON property.
  `"form"` selects URL-encoded form input and `"query"` selects the query.
  Headers and cookies always require explicit declarations. Use `"header"`
  (underscores become hyphens), `"cookie"` or an alias such as
  `("header", "X-Store")`. Strict header and cookie models reject
  unexpected fields except transport metadata Host and Content-Length.
* Scalar boolean text accepts common spellings including yes, off, 1 and 0.
  An alternate trailing slash redirects with 307 when the route exists.
  Use Pydantic Field constraints such as `pattern` for validated strings.
* Binding failures normally return 400 and an errors array. With
  `validation_status=422` they return 422 with a `detail` list containing `loc`, `type`
  and `msg`. Hug omits rejected values, which may contain private data.
  Messages can differ. Malformed requests, unsupported media and size
  violations can still produce 400, 415 and 413. Application errors keep
  their own contracts.
* Set `max_body_size` on the group or override it on a body route. The
  default is 65,536 bytes. Use [uploads](http-uploads.md) for multipart
  fields. Named bytes and lists of bytes
  also accept file parts. The special `body: bytes` stays raw.
* Use `summary` and `description` for operation documentation. For a
  Pydantic response_model, choose top-level public names with
  `response_model_include` or `response_model_exclude`. Use
  `response_model_exclude_unset=True` to omit unset fields.

Test without a listening socket. For forms use `client.post(path, data=values)`
and for multipart use `files={"file": ("example.txt", b"abc", "text/plain")}`.
A list of pairs preserves repeated names.

```python
with hug.TestClient(app) as client:
    assert client.put("/items/3?preview=yes", json={"price": 12}).json() == {
        "id": 3, "price": 12, "preview": True
    }
    assert client.put("/items/3", json={}).status_code == 422
```

## Port application behavior explicitly

Use [providers](providers.md) for request resources and client overrides.
In the repository, `tests/test_http_parity.py` shows bearer authorization,
a request-owned SQLite transaction, cleanup and a stream override.
The example in `examples/inventory/mounted.py` combines CORS, authorization,
multipart input, response headers, a sub-application and [lifespan](lifespan.md).
See also [responses](http-responses.md), [streams](streams.md)
and [ASGI applications](asgi.md).
