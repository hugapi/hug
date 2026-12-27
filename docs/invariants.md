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

## Know what runs

The Hug binder checks scalar bounds on CLI, JSON and form submissions.
The result projector enforces Range and Length on declared scalars.
An ordinary Python call and a direct Python assertion keep ordinary Python
semantics. Use interface fixtures to test the Hug boundary. Static inspection
understands direct literal bounds and simple earlier public aliases in the
same module. It cannot verify computed metadata or a Python predicate.
OpenAPI represents scalar limits. It cannot express arbitrary predicates.
These examples check specific cases and do not prove the application correct.
