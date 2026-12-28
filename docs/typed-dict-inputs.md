# Pass a JSON object to an installed function

Suppose an installed module named `ticketkit` has this Python declaration
in its source or stub.

```python
from typing import Required, TypedDict


class Order(TypedDict, total=False):
    count: Required[int]
    labels: list[str]
    note: str | None


def book(order: Order) -> Order:
    return order
```

From outside the package directory, review the origin and the keys first.
Only grant trust to a package whose imports and code you are willing to run.

```sh
hug inspect ticketkit.book
hug run ticketkit.book '{"count":2,"labels":["blue"]}' --trust-library
hug run ticketkit.book '{"count":true}' --trust-library
```

The first call passes a plain dictionary. The second fails before the
package is imported because a boolean cannot supply an integer. The shared
explorer uses one JSON control. With explicit library exposure, the local
service expects a native object such as `{"order":{"count":2}}`. Its public
OpenAPI and MCP schemas describe the object keys, required entries,
nullable values, list items and literal choices. Python checks the same
key definitions before calling the function.

## What the explorer checks

- The default is to require every key. `total=False` makes keys optional.
  `Required` and `NotRequired` override that choice per key. A nullable
  value allows JSON `null` and does not change whether the key is required.
- Values can use `str`, `int`, `float`, `bool`, string `Literal`, lists
  and nullable forms with `Optional` or `| None`. Numbers must be finite.
  Neither missing keys nor strings containing numbers are coerced.
- Only declared keys are accepted. The JSON editor rejects duplicate keys.
  The explorer checks the whole declaration, including optional fields,
  so hidden fields cannot silently disappear from validation.
- Use a direct class-style declaration with up to 64 public keys and at
  most eight levels of value nesting. Recognized functional declarations,
  generic or nested records, variadic records and fields requiring custom
  objects need a wrapper. Inheritance and dynamically defined types may
  remain unresolved. Check for the `typed_dict` entry in
  `hug inspect ticketkit.book --json` before relying on these checks.

Discovery reads syntax without calling the function, evaluating annotations
or constructing application objects. Direct Python calls retain their usual
behavior. The regression examples in `tests/test_typed_dict_inputs.py`
install temporary inline and stub-backed packages and exercise CLI and HTTP.
