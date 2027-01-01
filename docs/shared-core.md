# The shared core

`hug` says what a Python function means. An interface such as `hug-cli` offers
the function to someone. An application installs the core and the interfaces it
ships, and nothing else. This describes Stage 1 of `SHARED_CORE_GOAL.md`. The
packages are in `packages/` and are not published. Today's full package keeps
its own copies until Stage 2.

## Write a function once

```python
from typing import Annotated
import hug

@hug.example(item="tea", units=2).returns(6)
@hug.require(lambda units: units != 13, field="units", message="Not thirteen.")
@hug.ensure(lambda result: result < 1000)
def quote(item: str, *, units: Annotated[int, hug.Range(ge=1)] = 1) -> int:
    """Price an order."""
    return len(item) * units
```

`quote("tea", units=13)` is still an ordinary call without checks.
`hug.local(quote)("tea", units=13)` raises `hug.InputError` before the function
runs. A broken promise about the result raises `hug.GuaranteeError`, and the
result is withheld. Values keep their type: `"2"` is not an integer unless you
ask for that with `hug.local(quote, text=True)`.

The core accepts bool, int, float, str, Path, date, time, datetime, Literal, an
optional value, a list of these, and `**options: Unpack[TypedDict]`. It refuses
anything else when it reads the function, and so it refuses async functions and
constraints of other libraries that it cannot check. It never ignores them.
A result may have any other type, such as a record. Then only `hug.ensure` checks
it. Put `hug.local` above every other decorator, because Hug calls the function
itself and would skip them.

## Offer it as a command

```python
main = hug.Command(quote, result="print").main
```

Point an entry point at `orders:main`. A required input such as `item` can be
given by position or as `--item`. Each rule appears in `--help`, and breaking one
exits with status 2. `hug.Group` puts several commands behind one name.

Reading a live function takes about 25 ms. Save the command to avoid that:

```sh
python -m hug save orders:main launch_orders.py
python -m hug save orders:main launch_orders.py --check
```

Then point the entry point at `launch_orders:main`. Keep that module beside your
package and not inside it, because importing anything in a package imports the
package first. Help, the version and mistakes then never import the application.

Run the `--check` line where you run tests. It fails when the file is out of
date, and it is part of using a saved command:

- **The function is always checked.** If its parameters, types, rules, options or
  policy changed, the command warns and runs live instead.
- **The `hug.Command` or `hug.Group` is checked only if it was made while the
  function was imported.** If it is in a module of its own, which starts faster,
  only `--check` sees that it has other settings, runs another function or is
  gone.
- **Help and the accepted words stay old** until you save again.

`hug save` replaces a file only if it wrote it.

## Write another interface

```python
prepared = hug.prepare(quote)
prepared.description                     # plain data that JSON can hold
prepared.call({"item": "tea"}, "json")   # or "text", or "python"
```

`description` has the inputs with their types, defaults, limits and choices, the
rules, the examples and the result. A ready-made rule is explained in full. A
custom one shows its message and says that it is checked only when the function
is called. The default of an input with a sensitive name is left out. `markers`
holds whatever `Annotated` said that the core does not understand, which is how
an interface gets its own options. Refuse a marker that you do not know. Those on
the result are under `return`. `hug.Command` raises ImportError, not
AttributeError, when hug-cli is missing, so look for a name in `hug.__all__` and
not with `hasattr`. The complete example in
`examples/outside_interface` uses public names only.

## What belongs in the core

Something enters when at least two interfaces need it, and when it says what is
meant and not how it looks. Everything below was designed for Stage 1. Only what
a command needs has moved.

| Meaning | Needed by | State |
| --- | --- | --- |
| Inputs, types, defaults, limits, choices | All | In the core |
| Rules, guarantees and examples | All | In the core |
| InputError, Busy, withheld results | All | In the core |
| Sensitive names | All | In the core |
| Records, lists of records, files, streams | HTTP, MCP, terminal, storage | Stage 3. An input or result of its own kind, with the same rules on its fields |
| Headings, text, tables, images, links, pages of results | CLI, HTTP, MCP, terminal | Stage 3. Plain data with a fallback in text. No layout |
| Whether a call reads, changes or deletes, and needs confirmation | CLI, HTTP, MCP, terminal | Stage 3. Stated once by the author and never guessed. Unstated stays unstated |
| Permission | HTTP, MCP, terminal | Stage 3. One check before inputs are read, False or an error means no |
| Values the host supplies, such as the signed-in person | HTTP, MCP, terminal | Stage 3. Left out of the description of inputs |
| Progress | CLI, MCP, terminal | Stage 3 |
| Flags, sections, exit status | CLI only | Stays in hug-cli |
| Routes, status codes, login, styling, storage | One interface | Stays out |

Textarea, for example, is a form control. Its meaning is long text, so the core
would say that and a form would choose the control.

## Two implementations of the rules

Programs that run a function use this Python code. Tools that read source without
importing it, and the native server, use Rust. `tests/corpus` and
`tests/test_core_rules.py` hold them to the same answers. Add cases there before
adding a rule.
