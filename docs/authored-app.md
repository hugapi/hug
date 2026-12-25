# Compose a second app from existing Python

Copy `examples/board/board.py` into an empty directory. Save this as
`app.py` beside it. This local demo lets anyone who can reach either
page read the board. Anyone who can reach the first page can post.
Use fictional email addresses.

```python
import hug
from board import create_post, recent_posts


@hug.page("/")
def compose():
    editor = hug.form(create_post, clear_on_success=["text"])
    return hug.column(
        hug.heading("Compose"),
        editor,
        hug.table(recent_posts, columns=["text"], refresh_on=editor.success),
    )


@hug.page("/archive")
def archive():
    return hug.column(
        hug.heading("Archive"),
        hug.table(recent_posts, columns=["created", "text"]),
    )
```

From that directory, run these commands with Hug installed.

```sh
hug inspect --runtime app.py --json
hug dev app.py
```

Open the printed address, submit a message, then visit `/archive`. The
two pages share the SQLite database. The archive shows the timestamp
and message. It has no editor and omits the private email.

To link the two pages, add `hug.site(navigation=[("Compose", "/"), ("Archive", "/archive")])`
after the imports. See [site settings](site-authoring.md) to change colors,
type or spacing independently.

## Review the boundaries

* Python imports execute module-level code, including during runtime
  inspection. Only run these commands on code you trust.
* `board.py` already declares its own `/`. The worker serves registrations
  in the selected entry module. Importing the functions leaves that route
  and any worker lifespans in `board.py`. Register required resources in
  `app.py`. Each page reserves GET and POST, so adding a GET or POST on
  the same path in `app.py` causes a duplicate registration error.
* A new page is a new access decision. Reusing a Python function does
  not inherit a different route's authorization. Apply
  [request providers](providers.md) to **each** restricted page and enforce write
  permissions in the action. A protected form action can request
  `_actor`. For a private table, build a reader scoped to the verified
  actor. Selecting columns only decides what to display.

## Finish a placeholder action

A [typed draft](stubs.md) with a body of `raise NotImplementedError`
can already describe a form. A successful inspection or page load says
nothing about whether a submission will work. Keep the draft local. Edit
the action in the imported Python file to implement the write and any
required checks. With `hug dev` running, reload the page at the same address
to obtain a fresh form after the worker restarts. Submit once, then check
the saved result. Hug does not replay a failed submission.
