# One reader, two pages

A tool library shows the same inventory at checkout and returns. Staff see
only their own tasks in the queue and on the repair desk. Each pair shares
a Python helper. The page owns access and the reader selects records. The
table key identifies the controls in that page's URL.

Save this as `app.py` in an empty directory and run `hug dev app.py` with
a development wheel installed. Use fictional data on loopback only. Anyone
can supply the two demo headers. The `revoked` file simulates lost access.

```python
from pathlib import Path
from typing import Literal

import hug


def inventory(*, category: Literal["all", "tools"] = "all"):
    items = ["Guidebook", "Drill", "Hammer"]
    if category == "tools":
        items = items[1:]
    return [{"item": item, "cost": "internal cost"} for item in items]


def availability():
    return hug.column(
        hug.heading("Available now", level=2),
        hug.table(inventory, key="stock", columns=["item"],
                  filters=["category"], page_size=1),
    )


@hug.page("/library")
def library():
    return hug.column(hug.heading("Library"), availability())


@hug.page("/returns")
def returns():
    return hug.column(hug.heading("Returns"), availability())


def identify(request) -> str:
    user = {"Demo Ada": "Ada", "Demo Lin": "Lin"}.get(request.authorization)
    if not user or Path("revoked").exists():
        raise PermissionError
    return user


def tasks(*, _actor: str, status: Literal["open", "done"] = "open"):
    jobs = {"Ada": ["Drill", "Pump"], "Lin": ["Hammer", "Saw"]}
    if _actor not in jobs:
        raise PermissionError
    return [
        {"task": f"{item} {status}", "_owner": _actor, "notes": "internal notes"}
        for item in jobs[_actor]
    ]


def assigned(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.table(tasks, key="work", columns=["task"],
                  filters=["status"], page_size=1),
    )


@hug.page("/queue", provide={"_actor": identify})
def queue(*, _actor):
    return hug.column(hug.heading("Queue"), assigned(title="Your tasks"))


@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(hug.heading("Repair desk"), assigned(title="Repairs"))
```

1. Open `/library`, choose **tools**, apply and follow **Older**. Expect
   Hammer. Open `/returns` in a second tab. Expect Guidebook and the
   default filter. Each URL carries its own filter and cursor.
2. Visit `/queue` with `Authorization: Demo Ada` and `/desk` with
   `Authorization: Demo Lin`. Expect the drill and hammer respectively.
   Changing a heading leaves the provider, table key and columns intact.
3. Create an empty `revoked` file beside `app.py`, then refresh a guarded
   table. The new request must fail. Revocation cannot erase content
   already delivered to a browser.

`columns` also excludes the ordinary public fields `cost` and `notes`.
The private `_owner` field cannot be selected. The key `work` can appear
on each page. Calling `assigned` twice in the same unkeyed group would
claim that key twice and fail before either reader runs.

## Evidence

The [installed tests](../tests/test_table_sections.py) and
[browser tests](../browser_tests/test_table_sections.py) load the listing
above into temporary projects. Run from the checkout after completing
[browser setup](../browser_tests/README.md).

```sh
python -IB -m unittest discover -s tests -p test_table_sections.py -v
for engine in chromium firefox webkit; do
    HUG_BROWSER=$engine python -IB -m unittest discover -s browser_tests -p test_table_sections.py -v
done
```

On Linux with CPython 3.12 and Playwright 1.66.1, all five server tests
and two browser tests per engine passed against development wheel
`bbf7498b7e2c278f84fbc4df10295dcc244d81bc37fc65054a8163306805271e`.
The browser cases run with scripts disabled and enabled. They exercise
two public tabs and separate guarded contexts. The server checks include
an edit to the queue heading during development reload, a duplicate key
with a separate table, and a marker inside the reader to detect invocation
after denial.

An independent local check with the [source catalog](table-sections.md)
found both helpers with two uses each. Only the guarded projection
exposed the queue and desk layouts. Source inspection alone cannot verify
the records a reader will return.
