# Hug 3 · ordinary Python, native tools

Early development branch. Build from this checkout using the
[contributor instructions](CONTRIBUTING.md). Published Hug 2 packages
do not include these commands.

Save this as `file.py` in an empty directory.

```python
def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)
```

Run these in that directory with the development wheel installed.

```sh
hug inspect calculate_shipping
hug run calculate_shipping 10 --international
hug ui calculate_shipping
```

The command prints `45.0`. In the browser enter 10, submit, then check
International and submit again. Expect 12.5 and 45.0. Use
`hug ui --no-open calculate_shipping` to print the local URL without opening
a browser. Stop it with Ctrl+C. Name a specific file with `file.py:calculate_shipping`.

Static inspection and `hug docs calculate_shipping` read source without
importing it. The run, serve and ui commands load real project code. Use trusted files
and non-sensitive test data. The current form is for local development.
Each submission invokes the function. Do not use it for consequential writes.

## Try the same function over HTTP

Run `hug serve calculate_shipping`. Copy the printed loopback URL into a
second terminal, replacing the example port.

```sh
url=http://127.0.0.1:54321
curl "$url/openapi.json"
curl "$url/calculate-shipping" --json '{"weight":10,"international":true}'
```

Only the selected function gets a POST endpoint. Any process on this
machine can call it. Stop the server before editing.

Replace the function with [the express version](examples/express/file.py).
Restart the server to see the new enum in OpenAPI. Try adding
`"speed":"express"` to the request. Expect `53.0`. The same edit adds a
dropdown in `hug ui` and a flag in `hug run calculate_shipping --help`.

[Architecture](ARCHITECTURE.md) · [Roadmap](ROADMAP.md) ·
[Evidence and gaps](IMPLEMENTATION_STATUS.md) · [Measurements](BENCHMARKS.md)

## Check a file offline

```sh
hug list
hug inspect file.py --json
hug check file.py
hug check --strict --json file.py
```

These commands run without a Python interpreter. Check reports syntax
errors, duplicate definitions and export problems. It also recognizes
direct Hug route and form declarations in source, even though authored
apps are still in development. It cannot verify live permissions or imports.
Strict mode fails on unresolved findings as well as errors.

## Decide what a result exposes

```python
from dataclasses import dataclass


@dataclass
class Employee:
    name: str
    _payroll_id: int


def directory() -> list[Employee]:
    return [Employee("Ada", 42)]
```

Try `hug run directory`. Expect `[{"name":"Ada"}]`. Private names stay out
of generated results, including nested dictionary keys. Declaring a base
dataclass also keeps additional subclass fields out. Public names such
as `salary` on the declared class **are included**. Choose the return
shape carefully. Filtering fields does not decide who can see a record.

## Put a test in the docstring

Add these lines after a blank line inside the original shipping docstring.

```pycon
>>> calculate_shipping(10)
12.5
>>> calculate_shipping(10, international=True)
45.0
```

Run `hug test calculate_shipping` on trusted files. It imports the module
and executes only examples in the selected function's docstring. Exit codes
are 0 for passing examples, 1 for failures and 2 for no runnable examples.

## Share a script with requirements

Install the development checkout with `python -m pip install '.[scripts]'`
to enable checks against installed versions. Ordinary functions need
no extra. A file can declare its own requirements at the top.

```python
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///

from PIL import ImageColor


def red_channel(color: str) -> int:
    """Return the red component of a named color."""
    return ImageColor.getrgb(color)[0]
```

`hug inspect red_channel` works without Pillow. `hug run red_channel red`
checks the selected environment before importing the file. In an environment
with Pillow the answer is 255. Hug never installs script dependencies.
Set `HUG_PYTHON` to a prepared Python executable containing the matching
Hug wheel. Direct URLs and dependency extras are unsupported. Hug reports
an unclosed script block as an error to avoid launching with missing requirements.
