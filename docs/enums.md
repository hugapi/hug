# Use a Python enum as an input

Save this as `file.py` in an empty directory.

```python
from enum import Enum


class Speed(Enum):
    STANDARD = "ground"
    EXPRESS = "next-day"


def quote(speed: Speed = Speed.STANDARD):
    """Quote a delivery in cents."""
    return 950 if speed is Speed.EXPRESS else 350
```

Run `hug run quote --speed next-day` to get `950`. Omit the option to get
`350`. The Python function receives a `Speed` member, just as it does when
you call `quote(Speed.EXPRESS)` directly.

- `hug ui --web quote` opens a browser form with `ground` selected.
  For the same choice on the desktop, install `hug[native]` and run `hug ui quote`.
- `hug serve quote` accepts `POST /quote` with `{"speed":"next-day"}`.
  The OpenAPI request schema lists the values in declaration order.
- `hug run quote --speed EXPRESS` fails before calling `quote`. All three
  interfaces match exact, case-sensitive **values**. Member names and
  custom `_missing_` conversions cannot add alternative spellings.

Use a nonempty `Enum` with plain string values, including `StrEnum`. Aliases
share one choice. Every choice is public. A Python default must be a member
of the declared enum. For a registered command, set a CLI-specific default
with a string such as `@hug.cli(defaults={"speed": "next-day"})`.

This support covers runtime inputs. Return a member's `.value` or `.name`
when you want string output. Static inspection leaves user-defined enum
types unresolved and never imports the module to discover their choices.

## Offer line endings in a browser

Browsers normalize line breaks when submitting forms. A choice containing
a carriage return (CR) or line feed (LF) could arrive as a different value.
Hug refuses these choices in web forms, including those declared with
`Literal`. Use names for the options and translate them in Python.

```python
from typing import Literal


def join_lines(first: str, second: str, ending: Literal["lf", "crlf"] = "lf"):
    separator = "\r\n" if ending == "crlf" else "\n"
    return first + separator + second
```

The restriction applies to browser choices. Ordinary multiline text,
CLI arguments, native controls and JSON keep their existing behavior.
For a literal space or tab, the form shows `(space)` or `(\t)` and
submits the original character. A numeric suffix distinguishes a generated
caption from a choice with the same name.
