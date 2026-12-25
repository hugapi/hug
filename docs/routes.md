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

Run `hug check app.py` before launching the application. For example,
`@hug.page("/hello/{person}")` produces `HUG-ROUTE-003` at the path.
Choose a fixed address such as `/hello`. For a GET handler, accept
`person: str` as a query parameter and visit `/hello?person=Ada`.
Computed addresses remain unresolved until runtime.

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
Route parameters and query strings are outside this grammar.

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
