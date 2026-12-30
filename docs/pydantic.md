# Use Pydantic models over HTTP

Install `python -m pip install 'pydantic>=2.12,<3'` alongside Hug in the
application environment. Hug needs no Pydantic installation for ordinary
functions. Save this example in `app.py` and run `hug dev app.py`.

```python
import hug
from pydantic import BaseModel, Field

class Line(BaseModel):
    sku: str
    units: int = Field(gt=0)

class Order(BaseModel):
    lines: list[Line] = Field(min_length=1)

class Receipt(BaseModel):
    units: int
    cost: int = Field(exclude=True)

app = hug.Group()

@app.post("/orders", status=201)
@app.post("/imports", status=201, inputs={"order": ("body", "")})
def create(order: Order) -> Receipt:
    units = sum(line.units for line in order.lines)
    return Receipt(units=units, cost=units * 5)

hug.mount(app)
```

Send either request with `Content-Type: application/json`. Both return
HTTP 201 and `{"units":2}`. Open `/docs` to try each one.

| Route | JSON body |
| --- | --- |
| `POST /orders` uses the parameter name by default | `{"order":{"lines":[{"sku":"A","units":2}]}}` |
| `POST /imports` takes the whole body | `{"lines":[{"sku":"A","units":2}]}` |

Use the second form for clients that already send a model directly.
The empty string in `("body", "")` means there is no enclosing key. Only
one argument can take the whole body. Put other public arguments in the
path or map them explicitly, for example
`inputs={"order": ("body", ""), "preview": ("query", "dry_run")}` for
a function that also accepts `preview: bool`. Headers and cookies work
the same way. Private providers still control access.

POST, PUT and PATCH accept a model, a list of models or a scalar list.
With `inputs={"parts": ("body", "")}`, a parameter `parts: list[int]`
accepts a JSON array such as `[2, 3]`. A nullable annotation also accepts
JSON `null`. The request still needs a JSON body, even with a Python
default of `None`. For PATCH, use `model_fields_set` to distinguish an
omitted model field from an explicit null. Direct Python callers pass
model instances as usual.

## Reuse filters across routes

GET, HEAD, DELETE and OPTIONS can bind one flat Pydantic model from its
query fields. Repeat a key to supply a list. For example,
`/orders?take=4&tags=large&tags=blue` supplies two tags.

```python
from pydantic import PositiveInt

class Filters(BaseModel):
    limit: PositiveInt = Field(alias="take", default=10, description="Maximum rows")
    tags: list[str] = Field(default_factory=list)

@app.get("/orders")
def find(filters: Filters) -> list[str]:
    return filters.tags[:filters.limit]
```

Use `inputs={"filters": ("query", "")}` to accept the same filters on
a POST, PUT or PATCH with a separate JSON body. Choose field names distinct
from other arguments. Use JSON bodies for nested models. Hug checks the
query text types first, then Pydantic applies model defaults and validators.
Corrections for malformed, duplicate or out-of-range values use the alias
`take`. Query aliases such as `filter-limit` work too. On a plain function
parameter, use `inputs={"limit": ("query", "take")}` to declare its public
name. A Pydantic `Field(alias=...)` on a plain parameter fails during planning.

OpenAPI shows short public filter descriptions, numeric and boolean defaults,
and text defaults already present in a declared set of choices. Free-form
text, key-like and excluded field defaults stay private. Planning and
documentation never call a default factory.

Ordinary list parameters also support explicit aliases. For example,
`inputs={"colors": ("header", "X-Color")}` binds repeated `X-Color`
headers or a comma-separated line to `colors: list[str]`, in order.
Choose values without embedded commas. Middleware and request checks see
the combined field through `request.get_header("X-Color")`. Use single
values for authorization, cookies, request routing and framing headers.
Repeated scalar headers and duplicate cookie values remain invalid.

## Validation and public output

Hug rejects duplicate and dotted JSON keys. Pydantic validates nested
fields and rejects undeclared inputs. Try zero units to get HTTP 400
before the handler runs. Each invalid model reports up to 64 corrections in
`errors`. Each has a `field` such as `order.lines[0].units`, a public
`message` and a stable `code` of `model_missing`, `model_extra`,
`model_type`, `model_constraint` or `model_invalid`. Paths stop at the last
known property when a caller sends an unknown key. Raw inputs, undeclared
keys and private validator messages stay out of these corrections.

You can also use `PositiveInt`, numeric bounds (`gt`, `ge`, `lt`, `le`)
and text lengths (`min_length`, `max_length`) on ordinary parameters and
results. Hug compiles these constraints into the same checks and OpenAPI
schemas as `hug.Range` and `hug.Length`. For other Pydantic validators,
use a request model. Unsupported scalar constraints fail during planning.

Recursive models use local OpenAPI references. Structured JSON also
supports root models, typed dictionaries such as `dict[str, int]`, sets,
unions, integer literals, durations and lists of constrained items.
Use Pydantic 2.12 or later in the 2.x series for these inputs.
For union responses, Hug chooses the nearest declared class in Python's method resolution order. A dictionary
returned under a union response model must have a unique most specific
projection. If two matching field sets are incomparable, Hug withholds the
ambiguous response. A discriminator such as a literal tag avoids ambiguity.

Hug reports independent model corrections together when no provider or
custom converter needs to run. The generated 400 schema describes field
corrections and a general error for early decoding failures.

For a flat model parameter named `page`, declare
`inputs={"page": ("header", "page")}` or `inputs={"page": ("cookie", "page")}`.
Each field supplies its own wire name. Header underscores become hyphens.
A single flat Pydantic body model also accepts URL-encoded form fields.
Repeat list fields up to the documented limit. A query list can have at
most 128 values. A POST with only path, query, header or cookie arguments
can omit the request body.

OpenAPI includes the
request shape and common constraints. Custom validators and coercion can
differ from the schema. JSON body model defaults and arbitrary schema metadata
stay out of the document.

Declare a response type. Hug projects its stored public fields recursively
and honors `include=` and field exclusions. It omits computed fields,
subclass additions, extras and fields with conditional exclusions.
Use Python field names in `include=`. The response and its OpenAPI schema
use `serialization_alias` when set, including aliases declared with
`Field(alias="itemId")`. Projection checks stored values without running
getters, Pydantic serializers or custom validators. An output exclusion
does not hide a request field.

Use `response_model=` to publish a different record from the one returned
by the function. Match the target's Python field names in a dataclass,
Pydantic model or plain dictionary. Each selected field must be present
and match its declared output type. An invalid result fails with HTTP 500.
Alternate statuses continue to use their own declared response types.

```python
class PublicItem(BaseModel):
    item_id: PositiveInt = Field(serialization_alias="itemId")

@app.get("/item", response_model=PublicItem)
def item() -> dict[str, int]:
    return {"item_id": 7, "cost": 23}
```

The client receives `{"itemId": 7}`. A direct Python call still returns both keys.
