# Describe a value once

The [shipping calculator](../examples/shipping/file.py) keeps the words beside
the types. The function still accepts ordinary numbers.

```python
from typing import Annotated


def calculate_shipping(
    weight: Annotated[float, "Packed weight in kilograms."],
    international: bool = False,
) -> Annotated[float, "Shipping cost in US dollars."]:
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)
```

The idea comes from [doctype](https://github.com/timothycrosley/doctype).
Hug already uses plain strings in `typing.Annotated` for command help.
That same convention works for an alias, a dataclass member or a result.

```python
from dataclasses import dataclass

PostalCode = Annotated[str, "Postal code, including any leading zeros."]


@dataclass
class Address:
    code: PostalCode
    notes: Annotated[list[str], "Directions for the courier."] | None = None
    _zone: str = "local"
```

Keep the description on the list for a list label. In input and result schemas
`list[PostalCode]` describes each item. Record inputs expand to public
leaves such as `address.code`. The constructor and its private defaults
stay in Python. The return annotation still determines which values fit.

## Which words appear

1. Explicit interface settings win where they apply. For example,
   `hug.Option(help="Mass in kg")` changes command help and a saved form
   hint changes that form. Two explicit CLI declarations still conflict.
2. Use one plain string per annotated value. Two strings, including a
   second string on an alias, are ambiguous. Live preparation rejects
   them. Static inspection does not choose between them.
3. With no shared description, a simple docstring can supply one line
   per name under `Args:` and one line under `Returns:`. Write these
   before examples. The function docstring itself remains public prose.
4. During adjacent stub inspection, a matching `.pyi` can document a
   missing scalar type it supplies. Source annotations and source prose
   take priority. Stubs do not authorize discovery or execution.

Keep shared prose printable and concise. Hug collapses whitespace and
omits descriptions longer than 4,096 UTF-8 bytes.

A missing description stays absent. A name, a `Literal` choice, an
unresolved string annotation and an arbitrary metadata object are never
substitutes for public prose. Keep secrets out of documentation. No
description changes who can call the function or see a field.

## Check an edit

From the checkout with the wheels installed, run the focused test. It
rebuilds the plans twice, once with the shipping text and once with
`Poids en kg.` and `Prix en $.`. Both take 10 kg to 12.50 and reject
`"bad"`. The static copy raises immediately if imported.

```sh
python -I -m unittest discover -s packages/tests -p test_prose.py
cd examples/shipping
hug inspect file.py:calculate_shipping --json --presentation
hug docs file.py:calculate_shipping
hug docs . --build "$(mktemp -d)/guide"
hug run file.py:calculate_shipping --help
hug run file.py:calculate_shipping 10
```

| Reader | Weight | Shipping cost |
| --- | --- | --- |
| `hug.describe` | input `help` | `return_description` and scalar result `help` |
| CLI and terminal form | help beside the name | Returns line |
| OpenAPI | parameter schema description | success description and response schema |
| MCP tools/list | input property description | wrapped result property description |
| Static inspection and agents | field `description` | `return_description` |
| Reference and search | parameter row | Returns paragraph |
| Flutter form and Studio form preview | field hint | result hint |

## Scope and integration

The audit found that command help and MCP already accepted strings in
some paths. Core scalar results retained help, but record results had no
scalar plan. JSON Schema discarded prose, and the static reader could
lose the control type. The new result description is independent of a
scalar reader. The same public field selection precedes schema annotation.
MCP time formats come from the declared type because prose is editable.

The static reader handles unambiguous typing imports, direct local aliases
and the record shapes it already understands. A dynamic expression, a
computed alias or an unsupported output tree can remain unresolved.
Static descriptions are evidence about declarations. Inspect registered
schemas separately for each audience. The Studio preview uses the shared
HTML renderer. Other Studio panels and physical clients have separate
coverage.

The [proposed HOPE amendments](contract-prose.patch) cover 304, 305,
314 and 317 at `30f647bc`. They do not change proposal status.
