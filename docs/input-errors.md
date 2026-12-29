# Tell someone how to correct an input

A weight can be a valid number and still be too small to ship. Raise
`hug.InputError` when you know which input to change and can explain the
correction safely. Save this function in `file.py`.

```python
import hug


def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    if weight <= 0:
        raise hug.InputError("weight", "Enter a weight greater than zero.")
    return weight * (4.50 if international else 1.25)
```

Run `hug web calculate_shipping`, enter zero and select International.
The form keeps the entries and links the correction to Weight. Change
Weight to 10 and submit again to see 45.0.

**Check inputs before making changes.** Hug parses a number before calling
this function. A rejection raised inside the function means it has already
started. Hug cannot undo a charge, a database write or a sent message.
A retry is a new call. Never signal an input error after a side effect.

## Give each converter a safe correction

A reusable converter can declare a fixed message for every failure or
choose one by exception type.

```python
@hug.type(error_text="Enter a whole number.")
def count(value):
    return int(value)


@hug.type(exception_handlers={KeyError: "Choose small or large."})
def size(value):
    return {"small": 1, "large": 2}[value]


@hug.get("/boxes")
def boxes(quantity: count, capacity: size):
    return quantity * capacity
```

With both inputs invalid, the HTTP caller gets a 400 with one correction
per field. Independent wire converters run once each, so keep them free of
side effects. The handler never runs on failure. An undeclared converter
exception gives the caller `Invalid value.` Keep private data out of
declared strings. The same message limits apply to every correction.
If a rewrite returns an exception or its text fails the limits, Hug uses a
safe `error_text=` on the parameter’s outermost converter when available.
For example, a fallback on an inner converter wrapped in `Nullable` does
not apply to the wrapper. Without a safe outer fallback, Hug returns
`Invalid value.` Direct calls to the converter keep the original rewrite.

CLI fixtures can check any failing field. MCP names each field when several
need correction. A directive cleanup hook can still read the first correction
through `exception.field` and `exception.message` on `hug.InputError`.

Native binding can reject a request before these converters run. Providers,
reference checks and explicit exception propagation retain their first-error
behavior. Direct Python calls have their own exception semantics.

## Choose a field and a message

Use the public Python input name, such as `weight`, even if the screen
label or command flag looks different. For a nested [record](records.md)
use the full public path, such as `parcel.weight`. Give one nonblank,
printable line of at most 512 characters. Write a message that you would
show to anyone using the interface. Keep raw input, exception details,
filenames and private account information out of it.

Hug recognizes the exact `hug.InputError` class. Subclasses, unknown or
private fields, and invalid messages follow the ordinary exception path.
An ordinary `ValueError` never becomes public field feedback automatically.
A direct Python call raises the exception as usual. It is a subclass of
`ValueError` with `field` and `message` attributes.

## Try the other interfaces

- `hug run calculate_shipping 0` reports `weight (input_error)` and the
  message on standard error. The exit status is 2.
- `hug serve calculate_shipping` accepts JSON at `/calculate-shipping`.
  Posting `{"weight": 0}` returns HTTP 400 with the following body.

```json
{"errors":[{"field":"weight","code":"input_error","message":"Enter a weight greater than zero."}]}
```

- A browser form returns HTTP 400 and marks the field invalid. This applies
  to standalone and composed forms. Clears, focus changes and refresh events
  wait for a successful submission. A full page render may still read data.

For a [file input](file-input.md), choose the file again after a correction.
The form keeps the other entries and leaves the picker empty.

## Protect the boundary

A JSON route with `provide=` keeps failures inside the protected call
private. This includes an `InputError` raised by the action itself. The
caller receives a generic server error. On a composed page, the identity
provider runs separately. A permitted visitor can receive a correction
from the submitted form action. A denied visitor cannot. Keep authorization
checks in place and use `PermissionError` for access denial.

Use corrections in the action's input checks. Providers, cleanup, page
factories, table readers, templates and stream producers are outside this
field-feedback workflow. Check ordinary application logs when debugging
unexpected failures. Local exception traces can contain sensitive details.

## Keep domain code independent

In `examples/csv_tool`, run `hug web spreadsheet_to_csv` and paste an
unfinished quoted cell such as `"Oak`. Close the quote and submit again.
The converter in `file.py` uses only the standard library and raises
`InvalidCSV`, a specific `ValueError`. The browser wrapper in `app.py`
translates only that known failure into public guidance.

```python
try:
    return convert_csv(text, source=source, target=target, trim=trim)
except InvalidCSV:
    raise hug.InputError(
        "text", "Check the quotation marks and cell lengths in the pasted rows."
    ) from None
```

Try choosing semicolon input and tab output. Paste `001;"Oak` and submit.
The form keeps both selections, points to the unfinished text, and lets
you add the closing quote without retyping the rows. The wrapper accepts
only the three named delimiters for each choice. Without overrides it
converts tab-separated input to comma-separated output.

Calling `convert_csv` directly still gives the original diagnostic,
including the row number. Other exceptions keep their normal behavior.

## When the input is valid but the app is busy

Use `raise hug.Busy()` in a handler only if you know the operation has
made no changes. For example, a writer can decline when it cannot acquire
a slot **before** opening its transaction.

```python
def reserve(title: str):
    if not writer_slot.acquire(blocking=False):
        raise hug.Busy()
    try:
        return save(title)
    finally:
        writer_slot.release()
```

Here the application supplies a semaphore and a save function. The
semaphore controls one process. It gives no guarantee across workers.

The browser receives HTTP 503 with a form-level explanation. Hug keeps
ordinary fields. Select files again. Without JavaScript, the server returns
the affected form and skips table reads. An enhanced form leaves existing
rows in place. A JSON client receives code `busy`. The CLI exits with status 75. No
automatic retry occurs.

A timeout or lost response may follow a successful write. Check the
outcome before trying again. Never convert a general storage error,
cleanup failure or uncertain result to `Busy`.
