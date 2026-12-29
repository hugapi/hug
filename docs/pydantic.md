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

POST, PUT and PATCH accept a model or a list of models. A whole-body
`list[Line]` accepts a JSON array. A nullable annotation also accepts
JSON `null`. The request still needs a JSON body, even with a Python
default of `None`. For PATCH, use `model_fields_set` to distinguish an
omitted model field from an explicit null. Direct Python callers pass
model instances as usual.

## Validation and public output

Hug rejects duplicate and dotted JSON keys. Pydantic validates nested
fields and rejects undeclared inputs. Try zero units to get HTTP 400
before the handler runs. Corrections use the Python argument path
`order.lines[0].units` in both forms. Raw inputs and validator exception
messages stay out of that correction.

Use named fields and nonrecursive request models. OpenAPI includes the
request shape and common constraints. Custom validators and coercion can
differ from the schema. Model defaults and arbitrary schema metadata
stay out of the document.

Declare a response type. Hug projects its stored public fields recursively
and honors `include=` and field exclusions. It omits computed fields,
subclass additions, extras and fields with conditional exclusions.
Projection uses Python names and bypasses Pydantic serializers and
aliases. It checks the declared Hug output shape without rerunning
Pydantic validators. An output exclusion does not hide a request field.
Use separate input and output types when their public fields differ.
