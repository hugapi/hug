# Inspect one trusted library function

Start in an empty directory with Hug installed in the active environment.
[Static browsing](library-api.md) can show a compiled function as unverified
when no matching stub describes its inputs.

**Inspection imports code with your permissions.** Check the library,
project and interpreter first. Hug doesn't call the selected function, but
module initialization and signature lookup can read or change data.
Opening a form starts another worker and requires separate approval.

## Check from a terminal

These checks work without a display. To see which modules your CPython
build embeds, check the selected interpreter before running it. You can
set `HUG_PYTHON` to its absolute path (`python.exe` on Windows).

```sh
hug library --builtins --trust-interpreter
```

This starts Python in an empty directory with `-I -S -B` and reads
`sys.builtin_module_names`. It skips site configuration and project code.
The output includes the selected executable path, version and public
ASCII module names. Add `--json` for a machine-readable list in `modules`.
The probe allows three seconds and 64 KiB of output. It grants no
permission to inspect, open or call a function.

If `math` appears, skip to the built-in commands below. Otherwise check
the file-backed extension.

```sh
hug library math.sqrt --inspect --trust-library --json
```

```json
{
  "version": 1,
  "status": "inspected",
  "target": "math.sqrt",
  "origin": "math.sqrt",
  "kind": "stdlib",
  "fields": [
    {"name": "x", "binding": "positional_only", "required": true, "annotation": null}
  ]
}
```

Without `--json`, Hug prints a short description. Here `x` is required and
positional. Its type is unknown. To accept floating-point inputs directly,
run the following and open the printed URL on the same machine.

```sh
hug web --no-open math.sqrt --trust-library --type x=float
```

## Inspect interactively

For a file-backed extension, either interface lets you review before import.

- **Browser** — Run `hug web --no-open math.sqrt` and follow the printed URL.
  Choose **Trust and inspect signature**. In the new tab set **Type for x**
  to `float`, choose **Trust and open form in a new tab**, then **Open the form**.
- **Desktop** — With `hug[native]` and a display, run `hug ui math.sqrt`.
  Tab through the details, press Space to trust the inspection, then Tab
  and Space on **Inspect signature**. Review the result, Tab to the type
  selector and choose `float` with the arrow keys. Approve the import again
  and activate **Open form**. Escape cancels a pending inspection or launch.

Enter `81` and submit for `9.0`. Stop a web session with Ctrl+C.

## When math is built into the interpreter

Request the built-in origin explicitly. A module name alone cannot
establish which functions have a usable signature.
Static browsing only sees files, so it may find no match or show a
project's `math.py`. Never rely on a matching name to choose between them.
Use `--builtin` without a directory or review ID.

```sh
hug library math.sqrt --builtin --inspect --trust-library --json
hug web --no-open math.sqrt --builtin --trust-library --type x=float
```

Hug verifies the built-in loader and module identity, refuses file-backed
substitutes and reports `kind` as `builtin`. Replace `hug web --no-open`
with `hug ui` for the native form.
For a function with two positional inputs, inspect `math.pow` first. On
an interpreter with built-in math, use the commands below. Submit 2 and
5 to get 32. Each option names a public input in the live signature.

```sh
hug library math.pow --builtin --inspect --trust-library --json
hug ui math.pow --builtin --trust-library --type x=float --type y=float
```

## Read the result

- `target` preserves the chosen public name. `origin` identifies the defining
  function, which can differ for an alias or re-export.
- Fields follow signature order. Bindings are `positional_only`,
  `positional_or_keyword` or `keyword_only`. An optional field has a default.
  The receipt omits default values, docstrings and return annotations.
- A recognized scalar annotation is `str`, `int`, `float` or `bool`. A missing
  or unsupported annotation appears as `null`. A later binding can still
  fail if your type choice conflicts with a declaration or default.
- The worker suppresses ordinary import output and exception details.
  Unavailable signatures, private or sensitive parameters, variadic inputs,
  registrations and more than 32 parameters can prevent inspection. A
  failed inspection exits with status 2 and no JSON result.

The CLI stops waiting after ten seconds and accepts at most 64 KiB of
inspection output. If inspection times out, check module initialization
and interpreter shutdown before trying again. Stopping the worker cannot
undo effects of an import.

## Average three numbers

[Choose a scalar type](#inspect-interactively) when one field supplies one
value. `statistics.mean(data)` expects a sequence of numbers. Choosing
`str` for `data` would pass the characters of a string. Give each number
its own field instead. Save this wrapper as `file.py` in an empty directory.

```python
from statistics import mean


def average(first: float, second: float, third: float) -> float:
    return mean([first, second, third])
```

Run `hug run average 2 4 6` for `4.0`, or open `hug ui average` and enter
the same numbers. For a variable number of entries, see
[repeated text inputs](string-lists.md) and convert each item explicitly.

## Save a compiled function on a page

```python
from math import sqrt

import hug

square_root = hug.library.bind(sqrt, x=float)


@hug.page("/")
def home():
    return hug.form(square_root)
```

Save as `app.py` and run `hug ui app.py` or `hug web --no-open app.py`.
Hug passes the input positionally to `sqrt`. A negative number triggers
a generic error. To explain domain rules, write a Python function with
an explicit input error.

Editors should keep the receipt with the interpreter, root and catalog
revision. Review changes before saving or running. Never repeat an import
just because a file was opened.

To check the origin before inspection, use `hug library MODULE.FUNCTION
--root DIRECTORY --json` and keep the selected entry's `review` value.
Pass the same target and directory with `--inspect --trust-library
--library-review ID`. Hug compares that value with a fresh catalog before
starting the worker. This catches changed origins and stale selections.
The identifier grants no permission and cannot prevent concurrent writes
during import.
