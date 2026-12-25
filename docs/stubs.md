# Start with a form and write the function next

An editor can propose a new Python function from an ordered list of
inputs. Suppose you choose a required number called Weight, a checkbox
called International that defaults to false and a numeric result.
The proposed file contains one function.

```python
def calculate_shipping(
    *,
    weight: float,
    international: bool = False,
) -> float:
    raise NotImplementedError
```

The asterisk makes each argument keyword-only. You can arrange the fields
in display order even when a required input follows an optional one.
Calling the draft raises an exception until you write the body. Replace
the last line with your own rule, keeping the indentation.

```python
    return weight * (4.50 if international else 1.25)
```

Test the rule directly with `calculate_shipping(weight=10, international=True)`.
The example returns `45.0`. You decide which actions to expose, who can use
them and whether anything gets stored. The draft registers no routes.

## Editor integration

This is a Rust library for editor authors. In `hug_author::stubs`, call
`generate(name, fields)` to leave the result unspecified. Use
`generate_typed(name, fields, result)` for an explicitly chosen result.
The supported kinds are `Text`, `Integer`, `Float`, `Boolean` and `Strings`
for `list[str]`.

Each `Field` has a public Python `name`, a `kind`, a `nullable` flag and
a `default`. Keep omission separate from [nullability](nullable.md).

| Rust choice | Generated Python |
| --- | --- |
| Integer, nullable, no default | `discount: int \| None` |
| Integer, nullable, `Some(0.into())` | `discount: int \| None = 0` |
| Integer, nullable, `Some(serde_json::Value::Null)` | `discount: int \| None = None` |

Use ASCII names beginning with a letter. The generator checks Python
keywords, conflicting command flags and typed defaults. Lists cannot
have mutable defaults. Keep credentials out of names and values. A text
default appears literally in the file.

The generator parses the draft in memory without importing or writing it.
Show the complete `Stub.source` for review. Select the half-open UTF-8 byte
range `body.start..body.end` in that exact revision to replace the
placeholder. Convert the offsets if the editor counts UTF-16 units.
Require an explicit save to a new file and stop if it already exists.
Later edits belong to the developer.

For a dropdown, pass public text options to `generate_with_choices`.
The [tool loan example](stub-roundtrip.md) uses Python `Literal` and
checks a second edit through the form, CLI and JSON API.
