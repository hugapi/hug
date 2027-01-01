# First-class output formats

Run [invoice.py](../examples/output_formats/invoice.py) with core alone.
Run [shop.py](../examples/output_formats/shop.py) with `hug[http]` for
a group override, an explicit formatter and the OpenAPI response schema.
[tools.py](../examples/output_formats/tools.py) serves the invoice over MCP stdio.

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
