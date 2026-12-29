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
produces `HUG-ROUTE-004` when the signature is known. For JSON operations,
`/books/new` takes precedence over `/books/{book_id}` in either order.
That selection precedes method dispatch. A request for an unsupported
method on the fixed path gets 405 even if the broader path has a handler.
Fixed documentation paths also take precedence. Different methods can
share the same path spelling. Renamed captures and crossing patterns
such as `/books/{id}` and `/{section}/new` conflict. Pages, streams and
asset mounts retain exclusive matches. Computed addresses require runtime
review.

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

## Edit the book you opened

An editable field called `book_id` would let a visitor select a different
book from the one shown. Bind the identifier in Python instead. In this
example the application supplies `identify`, `require_editor` and `catalog`.

```python
from functools import partial

import hug


def rename(title: str, *, _book_id, _actor):
    catalog.rename_if_allowed(_actor, _book_id, title)


def history(*, _book_id, _actor):
    return catalog.edits_visible_to(_actor, _book_id)


@hug.page("/books/{book_id}", provide={"_actor": identify})
def edit(book_id: int, *, _actor):
    require_editor(_actor, book_id)
    editor = hug.form(partial(rename, _book_id=book_id), button="Save title")
    return hug.column(
        hug.heading(f"Book {book_id}"),
        editor,
        hug.table(
            partial(history, _book_id=book_id),
            columns=["title"],
            refresh_on=editor.success,
        ),
    )
```

The form sends only the new title and framework metadata. Both callbacks
receive the current actor and the identifier selected by the page.
The action must authorize that actor for the resource at commit time.
Each reader checks access separately. Neither a private name nor the
URL grants permission.

Use `functools.partial` with a module-level function. Bind one to sixteen
required private keyword-only identifiers. Each value must be an integer
in the signed 64-bit range or a nonempty printable string of at most
1,024 UTF-8 bytes. Keep credentials out of identifiers. Do not bind
`_actor`, framework names, public fields or positional arguments.

Hug copies the identifiers when building the form or table. A changed
identifier invalidates a previous submission even if the URL and key stay
the same. The worker also discards old feedback when the target changes.
Use a stable identifier here. If two editors can change the same record,
check a revision in the application's transaction. A valid form token
does not prevent a second editor from overwriting an earlier change.

## Link to a page from the middle of a layout

Use a link where someone needs the next step. Here, every visitor can
see the address of the return desk.

```python
import hug

@hug.page("/")
def checkout():
    return hug.column(
        hug.heading("Tool library"),
        hug.link("Return a tool", "/returns"),
    )

@hug.page("/returns")
def returns():
    return hug.column(
        hug.heading("Returns"),
        hug.text("Use the slot below the counter."),
        hug.link("Back to checkout", "/"),
    )
```

Run `hug dev app.py` and follow the links with Enter. A link works without
JavaScript and leaves unsaved input on the current page behind. A literal
path must name a fixed page in this application. API routes, standalone
forms, external URLs and query strings are excluded.

### Link to a particular book

When the address needs an identifier, pass the page function and its
named path arguments. Save this as a separate `app.py`.

```python
import hug


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Library"),
        hug.link("History", book, book_id=7),
        hug.link("Gardens", book, book_id=8),
    )


@hug.page("/books/{book_id}")
def book(book_id: int):
    return hug.column(hug.heading(f"Book {book_id}"), hug.link("Library", home))
```

Run `hug web app.py` and choose History. The address ends in `/books/7`.
Changing the route to `/catalog/{book_id}` updates the link without
editing `home`. An identifier such as `7` must match its declared type.
The string `"7"` fails. Pass the label and destination positionally so
even parameters named `label` or `path` can be supplied by keyword.

Use a single component page registration per target and supply all its
path fields. This form supports strings, string choices, integers,
finite floats and booleans. A query argument, ambiguous destination
or invalid value fails page construction. No destination runs while
the link is being constructed.

With `hug ui --native app.py`, each visited book keeps its own draft.
The window retains up to 100 distinct parameterized pages. Save your
work and reopen it to visit more. A public window can open only public
pages. For a protected application, start on a guarded root with
`hug ui --native --sign-in app.py`. Give each destination the same
`_actor` provider function. The window disables links to public pages
and to other providers. It never forwards your sign-in to another provider.

The protected window checks the account and page again on Back.
If access is denied, it hides every page and requires a fresh sign-in.
The [bound book editor](#edit-the-book-you-opened) also works in protected
desktop pages. A public desktop page cannot bind private identifiers.

A link reveals its label and destination to everyone viewing the source
page. The destination still checks its own provider on every request.
Use `hug.site` for links that should appear across the whole site.

## Show a local image

Put a photo at `public/desk.png` beside `app.py`. Use a directory that
contains only files intended for visitors. Mounting it makes supported
assets available by URL, including files never shown on a page.

```python
import hug

hug.assets("/assets", directory="public")

@hug.page("/")
def desk():
    return hug.column(
        hug.heading("Returns"),
        hug.image("/assets/desk.png", alt="Return slot below the counter"),
    )
```

Use the public URL, not a filesystem path. Supply a short description
that conveys what someone needs to know. Choose `alt=""` explicitly when
the picture is purely decorative. In a source preview you see a
placeholder. Only the running application serves the file.

Use PNG, JPEG, GIF or WebP with ordinary ASCII letters, digits, hyphens,
underscores and internal dots in path segments. The renderer checks the
registered prefix without opening the file. A missing photo returns 404
on its own request. Protecting the page does not make mounted files
private. Keep sensitive images out of the directory.
