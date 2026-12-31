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

- `hug web quote` opens a browser form with `ground` selected.
  For the same choice on the desktop, install `hug[app]` and run `hug ui quote`.
- `hug serve quote` accepts `POST /quote` with `{"speed":"next-day"}`.
  The OpenAPI request schema lists the values in declaration order.
- `hug run quote --speed EXPRESS` fails before calling `quote`. All three
  interfaces match exact, case-sensitive **values**. Member names and
  custom `_missing_` conversions cannot add alternative spellings.

Use a nonempty `Enum` with plain string values, including `StrEnum`. Aliases
share one choice. Every choice is public. A Python default must be a member
of the declared enum. For a registered command, set a CLI-specific default
with a string such as `@hug.cli(defaults={"speed": "next-day"})`.

## Check equality and identity

In `examples/fidelity/scalars.py`, compare `equal` and `identical`.

```python
@hug.example(speed="fast").returns(True)
def equal(speed: Speed) -> bool:
    return speed == Speed.FAST


@hug.example(speed=Speed.FAST).returns(True)
def identical(speed: Speed) -> bool:
    return speed is Speed.FAST
```

When `Speed` is a `StrEnum`, both checks pass across the seven adapters.
The first direct Python call receives a string. Its equality comparison
works, but `speed is Speed.FAST` would be false. A plain `Enum` normally
also compares unequal to a string. Explicit members preserve identity
for Python and send the declared string value to typed adapters. Aliases
resolve to the same member. No coercion is applied to plain Python calls.

Run `hug check --examples scalars.py` for the informational
`HUG-EXAMPLE-004` note. The [interface plan](fixtures.md) identifies the
case and parameter by number. Existing raw examples and companion JSON
keep their meaning. To require member identity in every check, replace
only the intended decorator input with the public member.

## Reuse the same choices on records

Try this in a fresh directory. Save it as `tasks.py`.

```python
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

import hug


class Station(StrEnum):
    BENCH = "bench"
    LATHE = "lathe"
    SPINDLE = LATHE


@dataclass
class Task:
    station: Station = Station.SPINDLE
    status: Literal["ready", "done"] = "ready"


tasks = hug.store.sqlite("records.sqlite3").collection("tasks", Task)


def record(task: Task):
    return tasks.add(task)


def recent() -> list[Task]:
    return list(tasks.recent().items)
```

Run `hug inspect record` before importing anything. The station choices are
`bench` and `lathe`. The alias `SPINDLE` selects `lathe`. Use `hug ui .` or
`hug web .` to submit a task. Invoke **Recent** to read the saved rows.
Try the same round trip in the terminal.

```sh
hug run record --task.station bench --task.status done
hug run recent
```

The writer receives `Station.BENCH`. Reading from the collection restores
that member. An annotated result such as `Station` or `list[Task]` sends its
declared string value. Returning a bare string in place of a declared
member fails the output check. A result schema describes the string
without disclosing the full set of possible values. For an unannotated
function returning a single member, return `.value` explicitly.

Static discovery recognizes an earlier public class in the same file
using `Enum`, `StrEnum` or `str, Enum` from Python's `enum` module. Use
public member names and single string literals. An alias may refer to an
earlier member or repeat its exact value. A simple type alias such as
`Place = Station` works too. Decorators, methods, computed members, hidden
choices and ambiguous names leave the control unresolved. Inspection
never executes the class body.

## Change the available choices

Use `tasks.count(where={"station": Station.BENCH})` for an exact match.
For an optional selection use `station: Station | None = None`. Both
collection writes and reads check declared values. Use plain strings for
string `Literal` fields and actual members for enum fields.

Renaming a member while keeping its string value preserves stored data.
So do reordering choices and adding aliases. To add a distinct value,
stop writers and update the declaration, then check the migration.

```sh
python -c 'from tasks import tasks; print(tasks.plan_migration())'
```

Look for the field whose choices you expanded. After reviewing the plan
use `tasks.migrate(backup="previous.sqlite3")` from a Python session with
`from tasks import tasks`. The migration verifies existing rows, preserves
IDs and revisions, and rejects incompatible changes. Removing a choice,
changing its value or converting an unrestricted string to an enum
requires an explicit transformation on a copy. See the
[workshop recovery exercise](workshop-team.md#export-add-a-field-and-rehearse-recovery).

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
