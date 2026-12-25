# Share a form between two pages

A tool library records notes at the service desk and the returns counter.
Both pages use the same form. Each page chooses a title and supplies the
current staff member. The service desk also shows a separate inventory.

Save this as `app.py` in an empty directory and run `hug dev app.py`.
Use fictional data on loopback. The demo accepts a caller-supplied
`Authorization: Demo Ada` header and appends each successful note to
`notes.jsonl` in the working directory. Anyone can send that header.
Replace the demo provider with your own identity and access checks
before using the pattern with real data.

```python
import json
from pathlib import Path

import hug


def identify(request) -> str:
    if request.authorization != "Demo Ada" or Path("revoked").exists():
        raise PermissionError
    return "Ada"


def save_note(item: str, note: str, *, _actor: str):
    record = {"item": item, "note": note, "staff": _actor}
    with Path("notes.jsonl").open("a", encoding="utf-8") as stream:
        print(json.dumps(record), file=stream)


def note_form(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.form(
            save_note,
            key="note",
            button="Save & continue",
            clear_on_success=["note"],
            focus_on_success="note",
        ),
    )


def inventory():
    return [{"item": "Drill", "internal": "pending review"}]


def stock_list():
    return hug.column(
        hug.heading("On the shelf", level=2),
        hug.table(inventory, key="stock", columns=["item"]),
    )


@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(
        hug.heading("Service desk"),
        note_form(title="Tools & repairs"),
        stock_list(),
        key="desk",
    )


@hug.page("/returns", provide={"_actor": identify})
def returns(*, _actor):
    return hug.column(
        hug.heading("Returns"),
        note_form(title="Return notes"),
        key="returns",
    )
```

Send the demo header on each request. For example, substitute the local
URL printed by Hug in the following command.

```sh
curl -H 'Authorization: Demo Ada' "$HUG_URL/desk"
```

In a browser configured to send the header, save a note on either page.
The item stays filled. The note clears and receives focus. Create an
empty `revoked` file alongside `app.py` and submit again. The provider
now refuses the request, even from an already open form.

## What the shared section owns

The form helper owns its caption, local key, writer and success behavior.
The page group supplies the prefix. The rendered keys are `desk.note`
and `returns.note`. They identify placements. Only the provider supplies
`_actor`. The separate table at `desk.stock` shows just the selected
column. There is no automatic refresh connection between the two helpers.

If a form action or table reader takes `_actor`, declare it as a required
parameter that accepts a keyword. A default could silently stand in for
a missing identity. Hug rejects defaulted and positional-only `_actor`
parameters on these controls. Without a provider, the page containing
a required `_actor` control returns 403 and does not run the action.

For an inspectable shared form, use a module-level helper that returns a
column with one heading and one explicitly keyed form. Use a fixed
heading or a required keyword-only `title: str` with literal values.
Place it once per page. A static preview can show the heading, public
field labels and caption without running Python. It cannot submit the
form, load inventory or establish that the current user has access.

If you change the writer, [repair a renamed input on both pages](shared-repair.md).
