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
change the time. Use `hug web pickup` in a browser or `hug ui pickup` on the desktop.
Both Flutter hosts support typed input and picker buttons.

For JSON, run `hug serve pickup` and POST the following to `/pickup`.

```json
{"day": "2028-02-29", "at": "14:15:03.125"}
```

The handler receives Python objects. The result is the string
`"2028-02-29T14:15:03.125"` because the function explicitly calls
`isoformat`. A declared `date` or local `time` return value also serializes as ISO text.
Use an aware `datetime` to publish a specific instant.

## Input rules

Use the exact classes from Python's `datetime` module. CLI arguments and
JSON strings use the same spelling. Semantic HTML forms use browser controls.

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
daylight saving transitions. CLI and form inputs reject offsets.
Registered HTTP operations also accept ISO datetimes with `Z` or an explicit
offset such as `+05:30` and up to six fractional digits. A typed HTTP
return preserves the offset or leaves a local value naive.
Use a separate explicit policy if the application needs a unique instant.

Declare defaults in Python using the exact annotated class. Keep them local,
with millisecond precision and the default `fold=0`, so the form can represent
them without losing information.

Omit a defaulted CLI flag or JSON key to use its Python default. An empty
string or JSON `null` is invalid. OpenAPI uses the `date` format for dates
and patterns for local times and datetimes. Hug checks calendar validity
before calling the handler. For example, `2027-02-29` fails with
`invalid_date` even though its spelling matches the expected date shape.

## Describe a duration once

```python
from dataclasses import dataclass
from typing import Annotated

import hug

Minutes = Annotated[int, hug.Duration("minutes")]


@hug.requires_positive("minutes", field="alarm", message="Set a duration first.")
@dataclass
class Timer:
    minutes: Minutes = 0
    alarm: bool = False


def describe(timer: Timer) -> str:
    return f"{timer.minutes} minutes, alarm requested = {timer.alarm}"
```

Try `hug ui describe`. Use a whole count of minutes or declare
`hug.Duration("seconds")` for seconds. Zero is valid. Python receives an
integer in the declared unit. Flutter offers an optional duration editor.
The switch becomes available with a positive count. If you set it and then
change the count to zero, you can turn the switch off or adjust the count.
The worker checks the rule independently before constructing the record.
Direct Python construction stays unchanged. No reminder is scheduled.

For generated instants use `field(init=False, default_factory=lambda:
datetime.now(UTC))` with `from datetime import UTC, datetime`. When the
offset matters, store the aware instant and choose the display zone in
application code. See [dataclass records](records.md).

## From a local form to a stored instant

Choose a zone explicitly. A naive form value by itself cannot identify
an instant when clocks turn back. This workshop uses the workshop's
zone for both operators. Python needs local time-zone data for ZoneInfo.

```python
from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import hug

shop = ZoneInfo("America/Los_Angeles")


def next_check(started: datetime, occurrence: Literal["earlier", "later"] | None = None):
    """Calculate the first inspection after a shift starts."""
    try:
        start = hug.schedule.instant(started, zone=shop, occurrence=occurrence)
    except ValueError as error:
        raise hug.InputError("started", str(error)) from None
    due = hug.schedule.next_due(start, every=timedelta(hours=2), after=start)
    return due.astimezone(shop).isoformat()
```

Try `2026-11-01T01:15`. Choose **earlier** or **later** to resolve the
repeated time. The first inspection falls at 02:15 or 03:15 local time,
respectively. A skipped time such as `2026-03-08T02:15` always needs
correction. `instant` returns an aware UTC datetime for storage. Store
the zone name separately if future local calendar rules matter.

For two date controls use `first: date` and `last: date`. Query a workshop
collection with a timezone-aware `started` field like this.

```python
bounds = hug.schedule.date_range(first, last, zone=shop)
page = sessions.recent(between={"started": bounds}, order_by="started")
```

Both selected days are included. The upper bound is the next local
midnight, excluded. A local day can last 23 or 25 hours. Choose explicit
boundaries if either midnight is skipped or repeated. For local calendar
grouping, return times converted with `.astimezone(shop)` in a public
display record. The calendar uses the date in each displayed timestamp.

`next_due` returns the first scheduled instant **strictly after** its
`after` argument. Pass the original anchor and a later observation time
to skip missed intervals without drift. To show an overdue check, keep
its outstanding due time until someone acknowledges it. For a daily
wall-clock appointment resolve each local date separately. A repeating
24-hour interval follows elapsed time across clock changes.

These helpers perform arithmetic when called. They never wake a sleeping
phone, send alerts, retry a missed action or ask for permissions. Reliable
background reminders need an OS scheduler or a separately managed service.

## A timeline and calendar in the private beta

Run `hug-try schedule` in a current beta terminal. This creates a fresh
folder with two files. Review `file.py` for booking and storage and
`hug.layout.toml` for the display. In a source checkout copy these two
files from `examples/workshop_schedule` into an empty folder instead.
Use fictional equipment.

1. Start `hug ui .`. Schedule **Saw** for `2026-11-01T01:30` without
   selecting an occurrence. In Los Angeles that time occurs twice. Pick
   **earlier** and submit. The agenda refreshes once.
2. Change the equipment to **Drill**, select **later** and submit again.
   The clock reads 01:30 in both rows. The offsets differ by an hour.
   Try `2026-03-08T02:15`. The skipped time cannot be booked.
3. Enter `2026-11-01` as both dates in **During**. Submit to see both
   inspections together. This is an explicit query. Rerun it after adding
   another booking. Each view shows the first twenty matching rows ordered
   by due time. An overdue check stays in the agenda.
4. Close the application and run `hug web .`. It reads the same local
   database. Inspect the instants with `hug run agenda` or run
   `hug run during 2026-11-01 2026-11-01`.
5. Open `hug design .` and try another view of Agenda. The named fields
   belong to the Python result. The layout chooses how to display them.
   The **upcoming** clock compares instants while the app is running.
   It never schedules a notification.

The form interprets entered wall times in the workshop zone, even on a
device set to another zone. **Use now** copies the device's wall time.
For this exercise type the specified times directly.

## Compose a form

Use `hug inspect file.py:pickup --surface` for an import-free
`hug.surface/1` preview. Date, time and datetime fields use the controls
`date`, `time` and `datetime-local`. Python defaults stay in Python.
Leaving an optional non-nullable input blank omits the argument. For a
nullable field, choose the default, a value or an explicit None where
available. Studio can edit labels and hints without changing these types.

The Bloom visit planner in the source tree (`examples/unique/bloom`)
shows the public composition API, explicit route binding and local Flutter
client. Browser controls depend on the host. The Flutter clock picker edits
hours and minutes. Type seconds or milliseconds in the field. Confirming
the same minute retains that precision. Selecting another minute resets
the seconds. Cancelling a picker leaves the previous text intact.
