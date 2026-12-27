# Group inputs with dataclasses

A shipping quote needs a parcel and a destination. Keep them as Python
objects so the same function can accept a parcel you already have.
Save this example in `file.py`.

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class Address:
    zip_code: str


@dataclass(frozen=True)
class Parcel:
    weight: int
    address: Address
    express: bool = True
    discount: int | None = 100
    _rate: int = 125


def quote(parcel: Parcel) -> str:
    """Calculate shipping in cents for a weight in whole kilograms."""
    destination = parcel.address.zip_code
    if parcel.discount is None:
        return f"Check discount for {destination}"
    cost = parcel.weight * parcel._rate
    if parcel.express:
        cost += 500
    return f"{cost - parcel.discount} cents to {destination}"
```

A direct Python call such as `quote(Parcel(2, Address("02139")))` returns
`650 cents to 02139`. The text field preserves the leading zero. The
underscore keeps the rate out of generated inputs. A Python caller can
still construct its own parcel.

## Use named options

Try `hug inspect quote --json` or `hug docs quote` before importing any
code. The signature still takes one `parcel: Parcel`. The inputs show
`parcel.weight`, `parcel.address.zip_code`, `parcel.express` and
`parcel.discount`. The generated project reference includes the CLI option
`--parcel.address.zip-code`. Only `quote` is a runnable target. The classes
describe its arguments.

```sh
hug run quote --help
hug run quote --parcel.weight 2 --parcel.address.zip-code 02139
hug run quote --parcel.weight 2 --parcel.address.zip-code 02139 --no-parcel.express
hug run quote --parcel.weight 2 --parcel.address.zip-code 02139 --null-parcel.discount
```

The three quotes print `650 cents to 02139`, `150 cents to 02139` and
`Check discount for 02139`. Dots separate the parameter and its fields.
Within a name, an underscore becomes a hyphen. The `--no-` and `--null-`
prefixes go before the entire path. Omit the discount to use 100, pass
`--parcel.discount 0` for zero or use the null flag to request review.

## Open the form

Run `hug web quote`. In the **Parcel** group enter 2 for Weight. In the
nested **Address** group enter 02139 for Zip Code. Leave Express checked
and Discount at 100. Submit to get `650 cents to 02139`. Uncheck Express
and enter 0 for Discount to get `250 cents to 02139`.

## Send nested JSON

Run `hug serve quote`. Send this body to `POST /quote` at the printed
address with `Content-Type: application/json`.

```json
{
  "parcel": {
    "weight": 2,
    "address": {"zip_code": "02139"},
    "express": false,
    "discount": 0
  }
}
```

The JSON result is `"250 cents to 02139"`. Keep the Python field names
and send an object at each level. Duplicate keys and dotted JSON keys
such as `"parcel.weight"` are rejected. A string such as `"2"` for weight fails
validation. Look for `parcel.weight` in the error response. Check
`/openapi.json` for the input schema.

## Choose a record shape

- Use a required dataclass parameter. For a nested dataclass such as
  `Address`, use a required field or its own zero-argument factory as
  shown below. Omit record instances as defaults, unions such as
  `Parcel | None` and recursive references.
- Only public constructor fields become inputs. Give private constructor
  fields defaults. Each record needs at least one public constructor field.
  Put public defaults on individual values. Keep generated values out
  of the constructor with `field(init=False, ...)`.
- Individual values can use the ordinary scalar types, [enums](enums.md),
  [local dates and times](temporal.md) and [lists of strings](string-lists.md).
  A [nullable value](nullable.md) can appear inside a required record.
- The worker imports the trusted module to inspect and construct these
  classes. Keep construction free of writes and external calls. Choose
  the result separately. This function returns only a short message.

Keep an input plan within 512 expanded fields, 512 nested records and
16 record levels. These initial limits bound the work of expanding
repeated types. Dataclass initializers must accept all public fields and
also work when callers omit defaulted fields. Hug checks the call shape
without invoking the constructor. Python can execute annotation code
during trusted runtime inspection, including deferred annotations in
Python 3.14 and later. Use source-only commands on unfamiliar projects.

## Reset one field on a page

Add this to the example and run `hug dev file.py`. After a successful
quote, enter the next destination. The weight stays in place.

```py
import hug


@hug.page("/")
def home():
    return hug.form(
        quote,
        clear_on_success=["parcel.address.zip_code"],
        focus_on_success="parcel.address.zip_code",
    )
```

Use the Python field names, including underscores, for each step.
Choose a public input such as the ZIP code. A record group such as
`parcel.address` has no single control to focus or clear. Hug checks
the exact path when it builds the page. In this example, `hug check file.py
--strict` can check both paths without importing the file. A misspelling
such as `parcel.address.zip` produces a correction with the public paths.

## What source inspection can infer

Use `from dataclasses import dataclass` and define each public record
before its first use in the same module. Keep any explicit `__all__`
consistent with those public names. The initial subset covers plain
`@dataclass` definitions with optional literal `frozen` and `slots` settings,
required nested records and fields of type `str`, `int`, `float` or `bool`,
including `| None`. A direct `from datetime import datetime`, string
`Literal` choices and supported numeric `Annotated` bounds also work.
Declare simple type aliases above the class. Private fields need
defaults and stay out of the paths.

For example, put these two functions and their shared type in a new
module and run `hug ui .` or `hug web .`.

```python
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal

import hug

Member = Literal["Alex", "Sam"]
Minutes = Annotated[int, hug.Range(ge=0)]


@dataclass
class Activity:
    name: str
    added_by: Member
    added_on: datetime
    minutes: Minutes = 0


_entries: list[Activity] = []


def create_activity(activity: Activity):
    _entries.append(activity)


def activities() -> list[Activity]:
    return _entries
```

Submit **Create Activity**. The **Activities** table shows the new row
first. It follows dataclass field order, omits private fields and shows
ten records at a time. On narrow screens each row becomes a card.
Closing the process discards this in-memory collection.

For an automatic timestamp, import `field` from `dataclasses` and
replace `added_on: datetime` with the following line.

```python
    added_on: datetime = field(init=False, default_factory=datetime.now)
```

Python assigns the time when constructing the record. It appears only
in the table. The same behavior works with `field(init=False)` and a
final `__post_init__(self)` method containing the single assignment
`self.added_on = datetime.now()`. Use the class from
`from datetime import datetime` for the annotation.

If a local Flutter app fails to load, look for a hint such as
`file.py:5 [HUG-RECORD-001]`. It points to the first recognized record
issue in the selected module. For all source findings, run
`hug check --strict file.py` with your module's filename. This diagnostic
step reads Python source without importing it or retrying the failed app.
Use `Member = Literal[...]` to define a type alias. A colon alone leaves
the name unassigned (`HUG-RECORD-001`). Spell the element type exactly
as declared in `list[Activity]` (`002`). For timestamps, put the type
before the equals sign and the clock in the factory (`003`). Check for
a missing import or misspelled field type (`004`). These checks cover
simple local declarations. Dynamic annotations may still need review.

## Give each submission fresh defaults

Save this in a separate file and run `hug inspect submit`. The inputs
are `task.title`, `task.tags` and `task.details.station`. The day and
initial state are generated outputs.

```python
from dataclasses import dataclass, field
from datetime import date


@dataclass
class Details:
    station: str = "Bench"


@dataclass
class Task:
    title: str
    tags: list[str] = field(default_factory=list)
    details: Details = field(default_factory=Details)
    day: date = field(init=False, default_factory=date.today)
    state: str = field(init=False, default="Ready")


def submit(task: Task) -> Task:
    return task
```

Run `hug run submit --task.title Frame`. Omission gives each submission
its own empty list and a new `Details` instance. To override both defaults,
add `--task.tags oak --task.tags trim --task.details.station Lathe`.
For JSON, send an object at each record level, for example
`{"task":{"title":"Frame","details":{}}}`. A missing list uses its
factory. An explicit empty array stays empty.

The supported public input factories are the built-in `list` for
`list[str]` or lists of simple records, and the nested dataclass itself
when all its inputs have defaults. Keep other calculations in Python. Use a generated
`init=False` field for a value such as today's date. Source inspection
and preview never call the factory. Only successful input validation
reaches construction. Use the same class with SQLite if the details
belong to this task and change with it.

## Save one record with its parts

Try this in a fresh folder as `file.py`. A batch has one station,
several steps and a few tags. The station name is a snapshot of where
work began. Editing a later batch will never rename an earlier station.

```python
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated

import hug


@dataclass
class Station:
    name: str
    opened: datetime = field(init=False, default_factory=lambda: datetime.now(UTC))


@dataclass
class Step:
    task: str
    minutes: Annotated[int, hug.Range(ge=0)]


@dataclass
class Batch:
    station: Station
    steps: list[Step]
    tags: list[str] = field(default_factory=list)


_batches = hug.store.sqlite("workshop.sqlite3").collection("batches", Batch)


def save(batch: Batch) -> int:
    return _batches.add(batch)


def minutes(entry: int) -> int:
    item = _batches.get(entry)
    return sum(step.minutes for step in item.record.steps)
```

```sh
hug run save --batch.station.name Bench --batch.steps '[{"task":"Cut","minutes":7},{"task":"Fit","minutes":5}]' --batch.tags oak
hug run minutes 1
```

Expect ID 1 and then 12 minutes from a separate process. For a form,
open `hug ui .` or `hug web .`. Leave out the tags to get an empty list.
The timestamp is generated once. Restoring a snapshot bypasses constructors,
default factories and predicates. The database includes private fields too.
Review which values your reader returns.

Correct a complete part using the revision you actually saw. In this
disposable local example, run from the same directory.

```python
from file import _batches, Step

seen = _batches.get(1)
steps = seen.record.steps
steps[0] = Step("Cut", 8)
saved = _batches.update(seen.id, seen.revision, steps=steps)
print(saved.revision)
```

Editing the list alone changes a local copy. After the update, expect
revision 2 and a total of 13. If another writer saved first, the update
raises `hug.store.Conflict`. Read the changed batch and review the correction
again. Nested scalar bounds and declared rules run on writes. A storage rule failure
in a public nested field points to its dotted name, and one in a list
points to the list. Keep predicates free of effects. A form and a later
write each check their own inputs.

- Store up to four dataclass levels counting the outer record. A list
  holds up to 128 strings or 32 records containing only scalar fields.
  Repeated rows preserve order. Recursive types and lists of lists are
  unsupported.
- Filter, sort and export top-level scalar fields. Select specific values
  for table columns, such as `item.row(station=item.record.station.name)`.
  For a shared, independently editable station, use a top-level
  [reference](related-records.md) instead. Embedded records cannot
  contain references.
- To add a new embedded field to an existing collection, make it nullable
  with a `None` default and [review the migration](workshop-backup.md).
  To change an existing nested schema, transform and verify a separate
  copy. If any nested class uses `@hug.require`, review its rules and
  pass `check_requirements=True` to `migrate` to run them on existing rows.

## Enter multiple records at once

Use a list parameter when one action should receive all the rows in
order. Put this in a new file and open `hug ui prepare` or `hug web prepare`.

```python
from dataclasses import dataclass
from typing import Annotated, Literal

import hug


@dataclass
class Step:
    title: str
    station: Literal["Bench", "Lathe"] = "Bench"
    minutes: Annotated[int, hug.Range(ge=0)] = 0


def prepare(steps: list[Step]) -> int:
    return sum(step.minutes for step in steps)
```

In Flutter, add two rows. Enter 5 and 7 minutes and submit to get 12.
A negative value in the second row points to `steps[1].minutes`. Hug
checks every scalar and the declared row preconditions before constructing
any rows or invoking `prepare`. Keep predicates and constructors free of
side effects. Direct Python calls still take ordinary `Step` instances.

Use one named option on the command line. Values inside the array use
JSON types, including numbers without quotes.

```bash
hug run prepare --steps '[{"title":"Cut","minutes":5},{"title":"Fit","minutes":7}]'
```

A semantic HTML form uses a labeled JSON text area for that same array.
An HTTP POST takes a JSON object such as
`{"steps":[{"title":"Cut","minutes":5}]}`. GET query parameters do not
carry arrays of objects. Public fields with defaults may be omitted.
A required list accepts `[]`. Inside another dataclass, use
`steps: list[Step] = field(default_factory=list)` for an optional empty
collection. Omitting it calls the built-in factory when Python constructs
the parent.

Use at most 32 rows per list and 16 public scalar inputs per row. A row
can contain dates, choices, booleans and nullable scalars. Keep uploads,
references, nested records, other collections and sensitive inputs out
of rows. Generated fields stay outside the constructor. A single operation
can have up to 16 such lists. The transport's overall request limit still
applies.

## Show a calculation without asking for it

A workshop needs the total for a batch. The person entering it already
knows the number of pieces and the unit cost in cents. Use Python's
`field(init=False)` to leave the total out of the form.

```python
from dataclasses import dataclass, field


@dataclass
class Batch:
    pieces: int
    unit: int
    total: int = field(init=False)

    def __post_init__(self):
        self.total = self.pieces * self.unit


_batches: list[Batch] = []


def record(batch: Batch):
    _batches.append(batch)


def recent() -> list[Batch]:
    return _batches
```

Save this in an empty folder as `file.py`. Try `hug inspect file.py --data`,
then `hug ui .` or `hug web .`. Enter 6 pieces at 7 cents and press Record.
The table should show 42 cents. Opening the form does not calculate a
sample total. Python computes it during construction, just as for
`Batch(6, 7)`. Hug checks the declared result types when displaying the
record. An integer field containing a boolean fails that check.

Source inspection recognizes direct assignments in `__post_init__(self)`
to declared `int`, `float`, `str` and `bool` fields with `init=False`, as well as
the timestamp pattern above. It can follow simple arithmetic, comparisons
and strings such as `f"Total {self.total}"` using public fields already set.
Keep each assignment separate. Other calls, control flow, shadowed names
or unresolved annotations can leave the automatic form unavailable.
An unrelated `@property` does not create a column. Hug never calls a getter
to fill one. Avoid using a descriptor with the same name as a field.

A stored total is a snapshot. Loading or correcting a saved record does
not rerun its constructor. If a correction changes the quantity, explicitly
update the total in the same write, or derive it in a separate result
record. Use `check_update` when a mismatch must prevent a write.

## When tables refresh

In a plain local Flutter app, a parameterless function returning a
module list directly can be displayed alongside a form taking that same
record type. The app reads a snapshot of the list on opening, on manual
refresh and after a matching form succeeds. It does not call the function
to read the list. The app applies the declared public result checks.
A failed read never resubmits the form. If you declare a custom rule such
as `@hug.ensure` on the reader, its check needs a real invocation. The
reader stays an explicit action until you authorize reads with
`hug.refresh`. No predicate runs just to open a passive list.

A function that filters, calls a database, runs other code or takes
parameters stays an explicit action unless you opt into `hug.refresh` below. Its `list[Activity]` result still
uses a table after submission. Use an authored [reactive
page](2.-message-board.md) to connect more complex reads and writes.

Plain local Flutter forms preserve
wall-clock times without adding an offset. Use a timezone-aware datetime
when storing or publishing a timestamp.

The live worker supports additional Python shapes. With imported classes,
inheritance, custom methods, computed defaults, ambiguous bindings or an
unsupported field, the source tools keep the whole parameter unresolved.
They also limit repeated expansion across a module. On trusted code use
the runtime inspection of a registered app to verify its actual inputs.

## Keep the same writer when moving to SQLite

A directly returned list is passive. Reading a database runs code. In a
trusted local Flutter module, make the read decision explicit with one line.

```python
from dataclasses import dataclass, field
from datetime import UTC, datetime

import hug


@dataclass
class Note:
    subject: str
    created: datetime = field(init=False, default_factory=lambda: datetime.now(UTC))


_notes = hug.store.sqlite("notes.sqlite3").collection("notes", Note)


def add(note: Note):
    _notes.add(note)


def recent() -> list[Note]:
    return list(_notes.recent().items)


hug.refresh(recent, after=add)
```

Run `hug ui .` or `hug web .`. The selected reader can run on display,
on refresh and after a successful add. Only link a function that is safe
to read repeatedly. Neither static inspection nor opening an inert preview
runs it. Launching either function by itself does not run the other.
Direct Python calls stay independent.

Return at most 100 records from a linked list reader. The collection
returns the latest 20 by default. For two writers, use
`hug.refresh(recent, after=(add, correct))`. Multiple readers can follow
one writer. Never use a reader as a writer in another connection.

To filter the records workshop, replace its `recent` function and keep
`hug.refresh(recent, after=record)`. No page setup is needed.

```python
def recent(*, station: Literal["All", "Bench", "Lathe"] = "All") -> list[Task]:
    where = {} if station == "All" else {"station": station}
    return list(_tasks.recent(where=where).items)
```

Each optional keyword-only string Literal becomes a filter. The initial
read uses its declared default. Apply a choice to change the view. Saving
another task refreshes the applied station. An unapplied choice remains a
draft. The worker rejects other values before calling the reader. For
arbitrary search inputs or dates, use a separate function returning the
same list and submit it deliberately. A filter is never an access check.

Start with `hug.store.memory()` for a disposable session. Choosing a file
persists subsequent writes. Existing in-memory entries are separate.
For explicit authority and row corrections use a [page](2.-message-board.md).
Try a [two-person workshop](workshop-team.md) in separate browser profiles.

### Browse older entries without a page function

Development build `474d2192` adds this to the automatic Flutter app.
The earlier `a1de8d6c` beta uses the bounded list above. In the records
example replace the existing reader and its refresh declaration together.

```python
def recent(cursor=None, limit=5, *, station: Literal["All", "Bench", "Lathe"] = "All") -> hug.Page[Task]:
    where = {} if station == "All" else {"station": station}
    return _tasks.recent(cursor, limit, where=where)


hug.refresh(recent, after=record)
```

Open the whole module with `hug ui .` or `hug web .`. Save six entries,
then choose **Older**. The reader gets a continuation for that filter.
The client receives a temporary handle. Neither cursor nor limit becomes
an editable field. Applying a filter starts over. Saving from an older
page returns to the newest matching entries and retains pending choices.

Keep the reader and at least one linked writer visible together. Declare
the dataclass earlier in the same file. Use plain `cursor=None` and an
integer literal limit from 1 to 100. Return a bounded `hug.Page`. A
return annotation alone never opts application code into automatic reads.

## Inspect a record workflow without creating an entry

With the SQLite example saved as `file.py`, start with
`hug inspect file.py --data`. The source report shows the `note.subject`
input, both visible columns of `list[Note]`, and the refresh after `add`.
The `created` column is output only because of `init=False`. No timestamp,
database or Python interpreter is needed for this check.

- Use `hug inspect add` for one function. For a bare input such as
  `greeting(name)`, explicit selection accepts raw text and the Python type
  stays unknown. An unsupported annotation still needs attention.
- Use `hug check file.py --strict` after renaming a writer. For a known
  record reader, `HUG-REFRESH-001` flags unresolved direct connections.
  A computed connection may need a runtime review.
- On trusted code, run `hug inspect --runtime file.py recent --data`.
  Importing the module runs its top-level code and resolving annotations
  can run Python. Hug builds the plan without calling handlers, providers,
  record factories or predicates. This command also works for a named
  function without a registration. For pages and streams use
  `hug inspect --runtime file.py` to review the registrations.

Add `--json` to either data report to see structured evidence.
Source input kinds describe controls such as `number`. Runtime kinds
describe the binder, for example `int`. Inspect `items` for repeated
inputs and `requirement` for conditional rules. An `after` list describes
explicit refresh declarations, so it can be empty for a passive list.
Display columns give presentation hints. Check actual publication,
permissions and effects separately. Keep using plain `--json` without
`--data` for snapshots consumed by `hug diff`.
