# Distinguish an omitted input from an explicit null

A shipping quote might have a known discount of zero, or a discount that
still needs review. Save this example in `file.py`.

```python
def quote(discount: int | None, gift_wrap: bool | None = False):
    """Quote a parcel in cents or explain what is missing."""
    if discount is None:
        return "Check discount"
    if gift_wrap is None:
        return "Check gift wrap"
    return 950 - discount + (100 if gift_wrap else 0)
```

The annotation `int | None` allows a number or an explicit null. The lack
of a default makes `discount` required. The default on `gift_wrap` lets a
caller omit it. Hug passes Python's `None` for an explicit null, even when
the parameter has a non-null default.

| Command | Result |
| --- | --- |
| `hug run quote` | Missing required discount |
| `hug run quote --null-discount` | Check discount |
| `hug run quote --discount 0` | 950 |
| `hug run quote --discount 0 --gift-wrap` | 1050 |
| `hug run quote --discount 0 --no-gift-wrap` | 950 |
| `hug run quote --discount 0 --null-gift-wrap` | Check gift wrap |

Use a named option for each nullable parameter. A required `bool | None`
takes a value such as `--active false` or the flag `--null-active`.
A defaulted boolean uses the three flag forms shown above. Supplying both
a value and a null flag for the same parameter is an error.

## Try the form and JSON API

Run `hug web quote`. Enter 0 and submit. Select **Use null for Discount**
and submit again. The checkbox takes precedence and the control retains
its contents so you can switch back. For a parameter declared with
`= None`, the checkbox starts checked. Clear it to send a typed value.
A blank numeric field with its null checkbox cleared fails validation.

Run `hug serve quote` and POST `{"discount": 0}` to `/quote` for 950.
POST `{"discount": null}` for `"Check discount"`. The OpenAPI schema at
`/openapi.json` lists `discount` as required and allows both `integer`
and `null` for its value. JSON `null` and the text `"null"` are distinct.

## Supported inputs

Use one of `int`, `float`, `bool`, `str`, a string-valued `Literal` or
`Enum`, `list[str]`, `date`, `time` or `datetime` with `| None`. The
non-null values keep their usual validation and conversion rules.
An empty string, zero, false and an empty list are all values. Hug never
substitutes a default for them.

For an optional list, write `tag: list[str] | None = None`. A JSON client
can send `{"tag": []}` for an empty list or `{"tag": null}` for no list.
List elements still have to be strings. Mutable list defaults and unions
such as `int | float | None` are unsupported.

For Flutter choices such as `Literal["earlier", "later"] | None`, select
**Not set** in the menu to send `None`. A real option with the same name
keeps its label and the null option gains a number. An empty string remains
a separate choice. For an optional date, time or datetime, turn **Set**
off to send `None`. Turning it back on restores your draft.
