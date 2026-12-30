# Bind HTTP inputs

Install Hug with Pydantic 2.12 or newer in the supported 2.x series. Save this
as `shop.py` and run `hug serve shop.py`. PUT JSON such as
`{"price": 12}` to `/items/3?preview=yes`.

```python
import hug
from pydantic import BaseModel

app = hug.Group(infer_inputs=True, validation_status=422)


class Item(BaseModel):
    price: float


@app.put("/items/{item_id}")
def update(item_id: int, item: Item, preview: bool = False):
    return {"id": item_id, "price": item.price, "preview": preview}


hug.mount(app)
```

Hug normally takes named POST, PUT and PATCH fields from the request body.
This keeps values out of URLs unless you choose query parameters. Set
`infer_inputs=True` to choose sources by type. Avoid putting sensitive
values in query strings. Set `validation_status=422` independently for
location-aware errors. Each option applies to routes declared directly
on that group. Including a group preserves its input contract.
Use `app.openapi()` to inspect the result.

* With inference, on ordinary POST, PUT and PATCH operations, scalar arguments outside the
  path come from the query. A single unassigned record or list takes the
  entire JSON body. Multiple body arguments use named properties.
  Use `inputs={"item": "embedded"}` for a single named property.
* Explicit `inputs` work with or without inference. Use `"body"` for a whole
  JSON value, `"query"`, `"cookie"` or `"header"` for a named source
  (header underscores become hyphens), or a pair such as
  `("header", "X-Store")` for an alias. Mark all URL-encoded fields
  with `"form"` or use one flat form model. A whole JSON model rejects
  URL-encoded input. Strict header and cookie models reject unexpected
  fields. Host and Content-Length are transport metadata for this check.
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
