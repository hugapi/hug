# Accept local dates and times

A shop can schedule a pickup in local time. Save this in `file.py`.

```python
from datetime import date, datetime, time

def pickup(day: date, /, *, at: time = time(9, 30)) -> str:
    """Show the local pickup date and time."""
    return datetime.combine(day, at).isoformat(timespec="milliseconds")
```

Run `hug run pickup 2028-02-29` for the usual slot. It prints
`2028-02-29T09:30:00.000`. Try `hug run pickup 2028-02-29 --at 14:15` to
change the time. Run `hug ui --web pickup` for the browser's date and
time pickers. With the native extra, `hug ui pickup` opens a desktop
window where you type the date and time using the same formats as the CLI.

For JSON, run `hug serve pickup` and POST the following to `/pickup`.

```json
{"day": "2028-02-29", "at": "14:15:03.125"}
```

The handler receives Python objects. The result is the string
`"2028-02-29T14:15:03.125"` because the function explicitly calls
`isoformat`. Return a string when you want to publish a date or time.
Input conversion does not add automatic result serialization.

## Input rules

Use the exact classes from Python's `datetime` module. CLI arguments and
JSON strings use the same spelling. The form uses native browser controls.

| Annotation | Accepted examples | HTML input | Error code |
| --- | --- | --- | --- |
| `date` | `2028-02-29` | `date` | `invalid_date` |
| `time` | `09:30`, `09:30:05`, `09:30:05.125` | `time` | `invalid_time` |
| `datetime` | `2028-02-29T09:30`, `2028-02-29T09:30:05.1` | `datetime-local` | `invalid_datetime` |

Use year 0001 through 9999, a two-digit month and day, and a 24-hour clock
with two-digit hours and minutes. Use an uppercase `T` between date and
time. Seconds are optional. A fraction needs seconds and one to three digits
after the decimal point. Both time controls use a step of 0.001 seconds.

These are local clock readings. Hug does not choose a time zone or resolve
daylight saving transitions. Inputs with `Z` or UTC offsets are rejected.
Use a separate explicit policy if the application needs a unique instant.

Declare defaults in Python using the exact annotated class. Keep them local,
with millisecond precision and the default `fold=0`, so the form can represent
them without losing information.

Omit a defaulted CLI flag or JSON key to use its Python default. An empty
string or JSON `null` is invalid. OpenAPI uses the `date` format for dates
and patterns for local times and datetimes. Hug checks calendar validity
before calling the handler. For example, `2027-02-29` fails with
`invalid_date` even though its spelling matches the expected date shape.
