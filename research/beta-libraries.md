# Calling standard library functions from the private beta

The active Linux launcher reported Hug `6258079f`, Studio `7859bf1f`,
protocol 28 and CPython 3.12.16. All four libraries worked with
explicit scalar inputs. **A numeric series needs an adapter.** The
signature of `statistics.mean(data)` alone cannot tell someone how to
enter several numbers.

These checks used the installed `start hug` command from disposable
working directories with temporary home, cache and configuration paths.
There were no files in the project after the direct form tests. No
owner projects, installations or active versions were changed.

## Reproduce a deliberate call

Run these Bash commands from an empty scratch directory. Check the
[static catalog](../docs/library-api.md) and origin first. The trusted
inspection imports code with your permissions. It does not submit a form.

```bash
beta="$HOME/Projects/hug-beta/start"
"$beta" status
"$beta" hug library calendar.isleap --only --json
"$beta" hug library calendar.isleap --inspect --trust-library
"$beta" hug web --no-open calendar.isleap --trust-library --type year=int
```

Open the printed loopback URL, enter a year and submit. Stop the server
with Ctrl+C between examples. Repeat inspection with each target before
using the corresponding arguments after `"$beta" hug web --no-open`.

| Target and explicit approval | Input | Observed result |
| --- | --- | --- |
| `calendar.isleap --trust-library --type year=int` | `2024`, separately `1900` | `true`, `false` |
| `math.sqrt --trust-library --type x=float` | `81` | `9.0` |
| `statistics.mode --trust-library --type data=str` | `banana` | `a`, the most common character |
| `colorsys.rgb_to_hsv --trust-library --type r=float --type g=float --type b=float` | `1`, `0`, `0` | `[0.0, 1.0, 1.0]` |

Each submission returned HTTP 200 through a real Chromium 161 form with
JavaScript disabled. Browser traffic was restricted to the printed origin.
The source catalog suggested an integer year and floating-point channels.
It left `statistics` inputs unknown. Here `math` is a file-backed
extension without a stub. [Trusted inspection](../docs/library-inspection.md)
reported the required positional-only `x` with unknown type. Embedded
`math` needs a different origin selection. These observations cover the
web interface on this build. They do not establish desktop behavior.

## Where the user needs guidance

- `hug run calendar.isleap 2024` looked for a local module and stopped.
  When dotted lookup fails, suggest `hug library calendar.isleap --only`
  and explain that `hug run` expects a local target. Keep the approval
  step for importing an external module.
- Both `hug web` and `hug ui` rejected `--type 'data=list[float]'` before
  launching. Choosing `data=str` for `statistics.mean` allowed the form
  to open, but `2,4,6` produced HTTP 500. Choosing `str` passes one string,
  including its commas. The same choice is useful for `statistics.mode`.
  State this next to the type chooser and show a wrapper for numeric
  series. Avoid guessing a delimiter, accepting automatic conversions or
  changing a function's input based on its name.
- `math.sqrt(-1)` also produced HTTP 500. Both failures showed the generic
  instruction to check the terminal and verify effects before submitting
  again. Keep exception details private. A wrapper can state specific
  domain constraints and provide a [safe correction](../docs/input-errors.md).

## A working numeric series today

A scratch form passing three explicit float fields to
`mean([a, b, c])` gave `4.0` for `2, 4, 6`. For variable-length input,
the ordinary function interface accepts repeated `list[str]` values.
Save this separately in a new `file.py` to choose whole numbers explicitly.

```python
from statistics import mean

import hug


def average(values: list[str]):
    """Average whole numbers."""
    try:
        return mean(int(value) for value in values)
    except ValueError:
        raise hug.InputError("values", "Enter one whole number per item.") from None
```

```bash
"$beta" hug run average --values 2 --values 4 --values 6
"$beta" hug run average --values 2 --values 5
"$beta" hug run average --values 2 --values oops
```

The first two calls returned `4` and `3.5`. The last exited 2 with
`values (input_error): Enter one whole number per item.`
A useful next test for direct numeric collection support would require
that same clear correction, preserve item order and confirm that no
handler runs when a single item fails conversion.
