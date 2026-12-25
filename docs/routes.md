# Check a proposed page address

An editor proposing a page at `/tasks` needs to know whether the
application already uses that address. Consider this module.

```python
import hug

@hug.get("/tasks")
def tasks():
    return []

hug.assets("/assets", directory="assets")
```

The GET handler already claims `/tasks`. Adding a page there would
conflict with it. The asset mount reserves `/assets` and everything
below it, including `/assets/tasks`. Neither claim covers `/tasks/new`.

## Put an identifier in the address

Save this in a separate `app.py` and run `hug dev app.py`.

```python
import hug


@hug.get("/books/{book_id}")
def book(book_id: int, copies: int = 1):
    return {"book": book_id, "copies": copies}


@hug.page("/shelf/{section}")
def shelf(section: str):
    return hug.heading(section)
```

Visit `/books/7?copies=2` to get `{"book":7,"copies":2}`. Visit
`/shelf/Poetry` for a page. Each placeholder takes a whole segment
and names a required public scalar input. Use a distinct ASCII name
starting with a letter. Strings, numbers, booleans, dates, times,
datetimes and string choices work. Use a query parameter for a list,
optional value or default. A string cannot be empty, a single or double
period, or contain a slash, backslash, percent sign or control character.
A plus sign stays a plus sign. Encode spaces as `%20`.

GET, streaming GET and page handlers take remaining inputs from the
query. A JSON POST uses a JSON object for the rest, even when it is
empty. Repeating a path field in another source fails before the handler
runs. Inspect registered JSON routes with `hug inspect --runtime app.py --openapi`.

Use a fixed address for a standalone `hug.ui`. Put a form on a page when
the address determines what it displays. Only the page builder receives
path arguments. A form action has its own inputs. Verify the actor and
resource again in the action before writing. Opening another resource
in the same session can invalidate an earlier form. Never put secrets
in a URL.

Run `hug check app.py` before launching. An incomplete segment like
`/books/id-{book_id}` produces `HUG-ROUTE-003`. A missing parameter
produces `HUG-ROUTE-004` when the signature is known. A pattern such as
`/books/{book_id}` also matches `/books/new`. Choose separate paths
instead of relying on registration order. GET and POST can share the
exact same pattern. Computed addresses require runtime review.

## Review in an editor

Use these functions from the Rust module `hug_author::routes`.

1. Pass a file label and the current Python buffer to `inspect(label, text)`.
   It returns direct registrations in source order without opening the
   file or importing the application. A label such as `app.py` appears in
   diagnostics. Line numbers start at one.
2. Use `check_page(path, &routes)` to validate the proposal and identify
   the first conflict. Show the developer the method, path and source
   line. Keep existing routes intact and let the developer choose another
   address.
3. Repeat the review if the buffer changes. For a trusted application,
   check the final registrations with `hug check --runtime app.py`. That
   step imports Python and can run module-level code.

`validate_path(path)` checks just the address. Start with `/` and use ASCII
letters, digits, underscores, hyphens, periods and slashes. Avoid repeated
slashes and the segments `.` and `..`. Case and a final slash matter.
New page proposals here take fixed paths only. Existing parameterized
registrations participate in conflict checks. Omit query strings.

## What the review can establish

| Declaration | Registration claim |
| --- | --- |
| `hug.get`, `hug.stream` | GET |
| `hug.post` | POST |
| `hug.ui`, `hug.page` | GET and POST, including the reservation for a read-only template page |
| `hug.assets` | GET at the prefix and below it |
| `hug.cli` | No HTTP claim |

Both direct decorators and bindings such as `hug.get("/tasks")(tasks)`
are recognized. A GET and a POST can share a path. A new page needs both
methods. The review checks a proposed page against the supplied claims.
It cannot validate the whole application or follow calls into other files.

A computed path, conditional registration or ambiguous route alias can
make ownership unknown. Treat an inspection error as a reason to stop
the proposal and review the source. A computed provider mapping leaves
`provider_declared` unknown even when the path is clear. A nonempty
provider mapping might supply a database connection. Review
[permissions](providers.md) independently for every read and write.
