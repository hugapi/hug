# Accept more than one value

Save this in `file.py`. The function takes a required list of strings and
returns the values in the same order.

```python
def collect(tag: list[str]) -> list[str]:
    """Show the tags exactly as entered."""
    return tag
```

Repeat the option once for each item.

```sh
hug run collect --tag red --tag "blue,green" --tag "" --tag red
```

The function receives `["red", "blue,green", "", "red"]`. Commas stay inside
an item. Hug preserves duplicate values, empty strings and input order.
Omitting `--tag` gives a required-field error. Use `--tag ""` for one empty
string. To collect the literal tag `--help`, use `--tag=--help`. Writing
`--tag --help` leaves the tag missing and stops before calling `collect`.

## Edit the list in a browser

Run `hug ui --web collect`. Enter a tag in the first row and use Add to make a
second row. Add and Remove work without JavaScript. They update the form
and keep the other inputs in that form. Only submitting Collect calls the
function.

On a page with several forms, the optional script replaces only the edited
form and preserves drafts in other forms. With scripts off, the full page
reloads and unsaved changes in other forms can be lost.

With the native extra, `hug ui collect` opens the same exercise in a
desktop window. In either form, remove all rows and submit to send `[]`.
Leave one row blank to send `[""]`.

## Use JSON or a query string

Run `hug serve collect`. POST a single JSON object to `/collect`.

```json
{"tag": ["red", "blue,green", "", "red"]}
```

A required key can hold an empty array. `{"tag": []}` is valid. Omitting
the key is an error. A single string, `null` or an array containing a
number fails with `invalid_string_list` before the function runs. The
OpenAPI request schema declares an array of strings.

For an authored GET route, register the function in a separate module.
Save this as `app.py` beside `file.py`.

```python
import hug
from file import collect

hug.get("/tags")(collect)
```

Start `hug dev app.py` and visit `/tags?tag=red&tag=blue%2Cgreen&tag=&tag=red`
on its local address. Each occurrence provides another item. A CLI command
or query with zero occurrences omits the field. Use the form or JSON when
you need an empty list.

Each list accepts up to 128 strings. A plain `list[str]` needs a value.
For an optional list, write [`tag: list[str] | None = None`](nullable.md).
Mutable list defaults are unsupported.
Repeating an option or query key for a scalar field remains an error.
