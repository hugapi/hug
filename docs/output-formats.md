# First-class output formats

Run `examples/output_formats/invoice.py` with core alone.
Run `examples/output_formats/shop.py` with `hug[http]` for
a group override, an explicit formatter and the OpenAPI response schema.
`examples/output_formats/tools.py` serves the invoice over MCP stdio.

## Extension authors

Install a provider explicitly into a group before mounting it. The extension
imports its own dependency. Hug never searches for or imports providers.

```python
def install(app):
    @app.format(Measurement, to="structured", opaque=True)
    def units(value: Measurement) -> int:
        return int(value.units)
```

Use `opaque=True` only for a trusted adapter of an otherwise opaque foreign
value. This **explicitly gives that converter the original exact instance**.
Subclasses are refused. Validate dtype, size, shape and finiteness in the
provider as appropriate. A public dataclass, TypedDict, collection or Hug
component cannot opt out of projection this way. Declare a concrete return
type such as `int`, `float` or `list[float]`. Hug checks and projects that
result again. A converter should be pure and must never authorize an action.

Use `@app.format(Measurement, to="json", opaque=True)` for a serializer
override and `@hug.override(handler, Measurement, to="text", opaque=True)`
for an individual handler. Exercise the provider without a transport using
`hug.present(handler, value, group=app, to="json")`. Registration returns
the original converter. Duplicate keys fail before any part of a multi-type
registration takes effect.

## Start with a Python function

```python
from dataclasses import dataclass
from decimal import Decimal
import hug

@dataclass
class Money:
    amount: Decimal
    currency: str

@dataclass
class Invoice:
    total: Money
    _margin: Money

@hug.output_format(Money, to="structured")
def _amount(value: Money) -> str:
    return f"{value.amount} {value.currency}"

@hug.output_format(to="text")
def _display(value: Money) -> str:
    return f"{value.currency} {value.amount}"

def bill() -> Invoice:
    return Invoice(Money(Decimal("19.90"), "USD"), Money(Decimal("8.71"), "USD"))

invoice = bill()
assert isinstance(hug.local(bill)().total, Money)
assert hug.present(bill, invoice) == {"total": "19.90 USD"}
assert hug.present(bill, invoice, to="text") == {"total": "USD 19.90"}
```

The input annotation selects the domain type. A record converter receives
a detached attribute view of its declared public fields. No methods, private
fields or extra subclass fields are available. Use field access, never
`isinstance` or methods on this view. Decimal fields retain exact finite
values. Enums supply their public string value. TypedDicts supply selected
keys. Declare a supported public return type. A second projection checks
it, including required fields, bounds and private names. A failed conversion
withholds the answer. Check the outcome of a write before trying again.

## Choose a representation

- Python and `hug.local` return the domain value. `hug.present` formats an
  existing answer without calling the function again. Use `to="csv"` to
  supply public cells to the standard library CSV writer.
- `hug.Command(bill, result="print").main([])` prints a human view.
  A command with declared formats also accepts `--json` unless already
  claimed. `hug.Command(bill, output="json")` selects JSON directly.
- HTTP defaults to JSON, including plain strings. Undeclared top-level
  semantic content defaults to `text/plain; charset=utf-8`. A nested heading
  does not change the outer media type. A top-level text converter offers a
  second representation. Accept quality, specificity and exclusions choose
  between them. An unsupported offer returns 406. The full host also supports
  explicit `Negotiation` suffix mappings, which win over Accept.
- MCP can send both human text and structured content from one invocation.
  Clients read non-object results under `result`. An empty list still has
  an item schema from the annotation.
- Terminal, desktop and web forms prefer `ui`, then `text`. A portable
  heading, image or link has a plain fallback. An image uses its alternative
  text. Return a deliberately public URL field if clients need a URL.
  No table reader, linked action or network request runs to produce fallback text.

## Scope a change

```python
app = hug.Group()

@app.format(Money, to="json")
def _number(value: Money) -> str:
    return str(value.amount)

app.get("/bill")(bill)
app.get("/label", output=lambda public: "Total " + public["total"])(bill)
schema = app.openapi()["paths"]["/bill"]["get"]["responses"]["200"]
assert schema["content"]["application/json"]["schema"]["properties"]["total"] == {"type": "string"}
```

Choose explicit route output before a full-host module
`default_output_format`, and both before automatic representation selection.
An explicit callable takes public data. In standalone HTTP it returns text.
The full host also accepts response envelopes. Existing selected fields,
response models, alternate statuses, downloads and streaming contracts keep
their own validation. Use a separate handler when a narrower view is required.

For a selected representation, resolve the exact declared type. For untyped
values, walk the runtime class's Python MRO from nearest to farthest.
A representation-specific choice overrides a neutral `structured` default.
Within a representation the nearest scope wins, from the function's defining
module through outer and inner groups to the handler. At each scope an
interface-specific declaration wins over a shared one. For example,
`@hug.override(bill, Money, to="text", interface="mcp")` changes the tool
description of money without changing CLI output. Other interface names are
`cli`, `http`, `tui`, `desktop` and `web`. Finish declarations before mounting.
Keep converters private by naming convention. Static tools recognize direct
formatter decorators as setup and never execute them.

## Migrate from Hug 2

```python
@hug.output_format.json_convert(Money)
def _json(value: Money) -> str:
    return f"{value.amount} {value.currency}"
```

This is shorthand for `@hug.output_format(Money, to="json")`.
Pass several types when they share a public representation. Registration
is atomic and module-local. Importing a different application's converter
does not change the current one. Use explicit installation for a shared
provider. Unlike 2.7.3, the return annotation is required, duplicates are
errors, and Hug never probes `__native_types__`, `__preconvert__` or arbitrary
iterators. Migrate those hooks to explicit public functions. The callable
module works with both `import hug` and `import hug.output_format`.
With hug-dev, `html`, `text`, `json`, `pretty_json`, `file`, `png_image`,
`mp4_video`, `content_type` and `Negotiation` remain HTTP helpers.
Use `json.dumps(hug.present(bill, invoice))` for standalone serialization.
