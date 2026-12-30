# Declare an input rule and a result guarantee

In the private beta, choose a type with a rule using Python's
`typing.Annotated`. This spelling is experimental. HOPE 332 defines
the behavior and leaves the Python spelling open.

```python
from typing import Annotated

import hug

Nonnegative = Annotated[float, hug.Range(ge=0)]


@hug.example(weight=0).named("Empty").returns(0)
@hug.example(weight=10).named("Domestic").returns(12.5)
@hug.example(weight=10, international=True).named("International").returns(45)
def quote_shipping(weight: Nonnegative, international: bool = False) -> Nonnegative:
    """Quote a parcel by weight in kilograms."""
    return weight * (4.50 if international else 1.25)
```

Save as file.py. In the supplied invariants project you can also use
`hug test quote_shipping --interfaces` to replay the disposable cases
in the companion file. Run these commands one at a time.

```bash
hug inspect quote_shipping --examples
hug docs quote_shipping
hug run quote_shipping 0
hug run quote_shipping -1
hug ui quote_shipping
hug web quote_shipping
hug test quote_shipping --example International
```

The expected prices are independent examples. Try loading one in the
form, then submit it. Change 4.50 to 5.00 and the International example
will fail even though the result still satisfies the rule.

## Try a stricter rule

Save `hug inspect quote_shipping --json > before.json`. Change `ge=0`
to `gt=0` in a disposable copy. Both the input and the return annotation
use this alias. Run `hug check file.py` to find the example that needs
review. Keep its original expectation while deciding whether to change
the rule. Save a second snapshot and review both offline.

```bash
hug inspect quote_shipping --json > after.json
hug diff before.json after.json
```

Restore `ge=0`. Replace the return expression with `-123.0`, then run
`hug run quote_shipping 10`. The implementation failed its guarantee
after the call. The adapter withholds the result. This cannot undo a write.
Check the outcome before trying again.

## Pick the smallest rule

- `Annotated[int, hug.Range(gt=0, le=100)]` accepts 1 through 100.
  Use `ge` and `le` to include a boundary or `gt` and `lt` to exclude it.
  Floats must always be finite. A plain float still accepts negative values.
- `Annotated[str, hug.Length(max=120)]` allows empty text. Add `min=1`
  to require at least one Unicode code point. Spaces count.
  Use `Annotated[str, hug.NonEmpty()]` for a nonblank input.
- Choose one Range or Length per scalar. Put `| None` outside Annotated
  for a nullable input. Use `= None` to allow omission as well.
- Use an ordinary Python function for a relationship between inputs.
  A predicate takes its arguments by matching public parameter names.

```python
def _ordered(start, end):
    return start <= end


@hug.require(_ordered, field="end", message="End must be at or after start.")
def span(start: int, end: int) -> int:
    return end - start
```

A Hug submission binds inputs and defaults before checking this synchronous
predicate. False marks the named field. An exception or a non-boolean answer
is an implementation failure. Use this for public scalar operations and form
actions. Keep authorization and transactional checks separate. Avoid effects
in predicates. Static tools and live field validation never call them.

## Require a value conditionally or order two dates

Try `examples/workshop_rules/file.py` in an empty folder. One rule ties
a handoff note to a status choice. A second allows the job to finish on
its first day or later.

```python
from dataclasses import dataclass
from datetime import date
from typing import Literal

import hug


@hug.required_if("status", equals="Done", field="handoff", message="Leave a handoff note.")
@hug.not_before("started", field="finished", message="Check the finish date.")
@dataclass
class Job:
    title: str
    started: date
    status: Literal["Open", "Done"] = "Open"
    finished: date | None = None
    handoff: str = ""
```

In that folder run `hug ui save` or `hug web save`. Submit a job marked
Done without a handoff. Enter a note and try an earlier finish. Neither
submission writes a job. Change the finish to the start date and save.
Use `hug run recent` to read the local SQLite file after closing the app.

- For a non-null boolean trigger, omit `equals`. For example,
  `@hug.required_if("flagged", field="note", message="Add a note.")`
  checks the note when `flagged` is true. For a non-null string choice
  use its exact public value. The target accepts ordinary text or a
  nullable scalar. Null and blank text fail the active rule. Zero and
  False count as values. To make an input omittable, still give it a
  default such as `""` or `None`.
- `not_before` compares two dates, two local times on the same day or
  two datetimes. A nullable end may remain unset. The start must be
  non-null. Dates can span days. For midnight crossings, use datetimes
  instead of times. Local form datetimes have no time zone. Stored
  datetimes require an offset and compare by instant.
- Use one built-in dependency per target. A custom `hug.require`
  predicate can check additional conditions. Both spellings work on
  a function or above `@dataclass`.

Source inspection shows verified field relationships under
`requirement` in `hug inspect save --json`. Application messages and
predicate code stay out of this static projection. An unresolved
`HUG-RULE-001` means the declaration needs review. Source inspection
cannot certify behavior. Flutter hints assist input. The CLI, HTTP POST
and submitted forms check the converted values and defaults before
invoking a handler. OpenAPI describes the individual inputs only.

Direct Python calls and constructors keep their ordinary behavior.
`Job("Desk", date.today(), status="Done")` constructs an object. A
collection registered with this record class independently refuses
to save it without a handoff. The store checks the proposed record on
insert and correction, including unchanged fields. Rules on a function
apply at its interface and do not automatically carry into storage.
Changing a decorator does not retroactively validate existing rows or
change rules in a running older process.

## Reuse a relationship on a record

Place the same decorator **above** `@dataclass`. Name the public constructor
fields the check needs. Use a short correction you can show to any caller.

```python
from dataclasses import dataclass
import hug


def _timed(minutes, alarm):
    return not alarm or minutes > 0


@hug.require(_timed, field="alarm", message="Set minutes before enabling an alarm.")
@dataclass
class Job:
    minutes: int = 0
    alarm: bool = False


def schedule(job: Job):
    return job.minutes
```

Try `hug run schedule --job.alarm`, then add `--job.minutes 10`.
In a form the refusal belongs to `job.alarm`. The CLI, HTTP and form
adapters check converted values and omitted defaults before calling any
record constructor or handler. Use scalar fields, including nullable
ones. An exception or a non-boolean return is an implementation failure.
Opening a form and checking an individual input never evaluate the rule.
For registered functions, `hug inspect --runtime file.py --json` reports
the dotted dependencies while keeping predicate code and corrections private.

Direct Python construction and ordinary calls stay unchanged.
If you explicitly bind `Job` to a collection, the store independently
checks each new insert and proposed correction under the write lock.
An operation that accepts a record and stores it crosses both boundaries,
so the predicate can run twice. Keep it free of side effects. A stale
revision, an exact replay, a read or a delete does not run the rule.
Existing rows are not retroactively checked when you add a rule.
For a [field addition](2.-message-board.md#add-a-field-to-an-existing-collection),
review the rules first and pass `check_requirements=True` to `migrate`
to check every backfilled record. A failed check rolls back the change.

## Check a relationship after a handler returns

You can check the public result against selected inputs. For example, an
invoice with no fees must charge exactly the quoted unit price times the
quantity.

```python
import hug


def _correct_total(result, quantity, unit_price):
    return result == quantity * unit_price


@hug.ensure(_correct_total)
def total(quantity: int, unit_price: int = 5) -> int:
    return quantity * unit_price
```

Try `hug run total 3`. Then introduce an error by adding one to the
return value. Hug withholds the incorrect total. It does not retry the
handler or ask the caller to correct valid input.

Use a synchronous Python predicate with a named `result` and only the
public scalar inputs you need. A handler using this decorator must reserve
the name `result`. Plain text, numbers and booleans include their converted
defaults. Leave actors, sensitive inputs, records, lists, references and
custom conversions out of the predicate signature. Each predicate gets a
separate copy of the public result after projection and scalar checks.
A returned record is a dictionary of its exposed fields.

Return exactly `True` for success. `False` signals a broken guarantee.
An exception or any other value means the check could not complete.
Use this on form actions and non-streaming operations. Direct Python calls
stay unchanged. Source inspection, preview and input validation never run
the check. Runtime inspection of registered functions lists the dependencies.
Even identical names in two snapshots warrant code review because the
predicate itself may have changed.

Keep checks free of effects. The handler may already have saved changes.
Verify the stored state before repeating an action. For a rule that must
prevent a write, check it inside the transaction, for instance with
`check_update` on a collection. If the action succeeds and a linked reader
then fails, refresh just the reader.

## Know what runs

The Hug binder checks scalar bounds on CLI, JSON and form submissions.
The result projector enforces Range and Length on declared scalars.
An ordinary Python call and a direct Python assertion keep ordinary Python
semantics. [Managed Python calls](managed.md#add-a-managed-python-call)
apply input and output predicates, including those declared on a bound
method. Use interface fixtures to test the Hug boundary. Static inspection
understands direct literal bounds and simple earlier public aliases in the
same module. It also recognizes direct, unshadowed imports of Pydantic’s
positive, negative, nonpositive and nonnegative integer and float types.
Literal numeric and text-length arguments in `Annotated[int, Field(gt=0)]`
and its text equivalents are checked without importing Pydantic.
Static inspection cannot verify computed metadata or a Python predicate.
OpenAPI represents scalar limits. It cannot express arbitrary predicates.
These examples check specific cases and do not prove the application correct.
