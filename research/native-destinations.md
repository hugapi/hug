# Open the same book on desktop and web

With the [native extra](../docs/installation.md#add-just-the-features-you-use)
installed, save this as `app.py` in an empty directory.

```python
import hug

titles = {7: "Local History", 8: "Modern Gardens"}


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Library"),
        hug.link("History", book, book_id=7),
        hug.link("Gardens", book, book_id=8),
        hug.link("Help", "/help"),
    )


@hug.page("/help")
def help_page():
    return hug.text("Return books at the front desk.")


@hug.page("/books/{book_id}")
def book(book_id: int):
    return hug.heading(titles.get(book_id, "Unknown book"))
```

Run `hug ui --native app.py`. Choose History, Back, then Gardens. Expect
Local History followed by Modern Gardens. Close the window and run
`hug dev app.py`. Follow the same links in the browser. Their addresses
end in `/books/7` and `/books/8`. Change the registration to
`/titles/{book_id}`, restart and repeat without editing either link.

## What the author controls

The first two link arguments are positional. Names such as `label` and
`path` are available for path values. Keep ordinary fixed links like Help.
For a parameterized page use the registered function and all of its path
arguments. A literal `"/books/7"` still fails the fixed-link check.

The [page adapter](../python/hug/_pages.py) requires one component page
registered for that exact callable in the selected application. The
[Rust address builder](../crates/hug-python/src/address.rs) checks that
each value survives a round trip through the route's input plan. Resolving
a link does not visit the page or invoke its provider. Web links disclose
the label and destination to the viewer. Keep credentials out of paths.

The native navigator (`7d29a570:python/hug/_desktop_navigation.py`) retains a
widget per canonical address. It passes the validated values directly
to Python. The application controls the displayed heading and window title.
Argument values stay out of link widget identifiers. Returning to the same
address restores its draft even when the link lists arguments in another
order. Pending writes block navigation and normal close. Hidden tables
stop polling, drop old rows and reload on return.

Back keeps 100 transitions. A window retains at most 100 distinct
parameterized pages. At capacity, opening a new one shows guidance and
leaves existing drafts untouched. Fixed destinations and previously
visited pages still work. Save drafts before closing the window.

## Sign in and revisit a draft

Copy [books.py](resource-edit/books.py) to an empty directory. Save the
following as `desk.py` beside it. Register the imported editor in this
application explicitly. Both pages use the same provider.

```python
import hug
from books import edit, identify

hug.page("/books/{book_id}", provide={"_actor": identify})(edit)


@hug.page("/", provide={"_actor": identify})
def desk(*, _actor):
    return hug.column(
        hug.heading(f"Desk for {_actor}"),
        hug.link("History", edit, book_id=7),
        hug.link("Gardens", edit, book_id=8),
    )
```

Run `hug ui --native --sign-in desk.py`. Enter the fictional value
`Demo Ada`. Type a draft for History, go Back and type another for
Gardens. Return to History and check that the first draft survived.
Save it. The [editor](resource-edit/books.py) checks permission under
the same lock as the update. Closing this example discards its in-memory
catalog. Run it again as `Demo Lin` and open Gardens. Expect **Access
required** and no remaining page controls.

A signed-in window disables public destinations and pages using a different
provider. A public window disables guarded links. A protected visit checks
the current page and destination before displaying it, including on Back.
On a permitted return, current headings and text replace old captions while
drafts remain. A changed identity, lost access or changed control bindings
retire the entire session at the next check. **Protected page** is the
default window title. An explicit title on the root overrides it.

On the web, each destination checks its own provider. The [resource
exercise](resource-edit/README.md) covers both accounts and scoped writes.

For a local access check run `hug dev research/resource-edit/books.py`
from the checkout. Set `BASE` to the printed origin without a trailing slash.

```sh
curl -i -H 'Authorization: Demo Ada' "$BASE/books/8"
curl -i -H 'Authorization: Demo Lin' "$BASE/books/8"
```

Expect 200 and 403 respectively. These fictional identities are for loopback
only. Stop the server with Ctrl+C.

Keep site menus fixed. Callable links exclude templates, API operations,
query routing and external URLs. The protected example uses a separate
action per book. The writer must authorize the selected record again at
commit time.

## Opening a public page

When a link opens a new public destination, a worker evaluates the page
factory and prepares its bindings. Qt renders the returned description
on the window thread. Keep Qt widget operations out of page factories
and open thread-bound resources in the thread that uses them. A cached
public visit reuses the widget and its draft immediately. The initial
public root still runs during window construction, before navigation.

In an offscreen trial, the home page linked to eight distinct book IDs.
Each book factory slept for 100 ms before returning a heading. We queued
a zero-delay Qt timer immediately before each click, pumped events with
a 1 ms sleep until the new title and timer were observed, then went Back.
Median timer delay fell from 101.3 ms to 0.3 ms. Median time to the new
title stayed around 102.5 ms. These figures describe waiting on a
simulated read. CPU-heavy Python, widget construction and painting
can still affect responsiveness.

The navigation tests (`7d29a570:tests/test_desktop_navigation.py`) hold the
factory until a Qt timer releases it. They verify that another link and
a write cannot compete with the pending visit, failure preserves the
draft for retry, and closing the window discards a late result.
Closing does not interrupt a running Python callback.

## Responsiveness during access checks

The navigator (`7d29a570:python/hug/_desktop_navigation.py`) disables the panel
and prepares a protected transition in a worker. The Qt thread updates the
widgets when the result arrives. This keeps account checks on both pages
and prevents a second visit from racing the first.

A local Linux offscreen probe queued a zero-delay Qt timer immediately
before each of eight alternating History and Back clicks on cached pages.
With a 50 ms sleep in each provider call and 25 ms in each page factory,
median timer delay fell from 151.2 ms on the synchronous prototype to
0.3 ms with background checks. The transition still took about 153 ms.
These synthetic timings measure event processing during navigation.
They exclude sign-in, initial page construction and rendering on a display.
The regression test uses an event barrier instead of a timing threshold.
Only a Qt timer can release the delayed factory, on both first entry and
a cached revisit. It also attempts a competing click while blocked.

## Reproduce the checks

From the checkout with the wheel installed, run

```sh
for suite in page_links callable_links page_paths resource_partial \
    desktop_navigation desktop_destinations desktop_signin desktop_protected_navigation
do
    python -IB -m unittest discover -s tests -p "test_${suite}.py" -v || exit 1
done
```

All 40 checks passed on Linux CPython 3.15 with PySide6 6.11.2 offscreen.
The desktop checks (`7d29a570:tests/test_desktop_destinations.py`) kept two book
drafts separate, submitted only the selected one and lowered the capacity
to two to test refusal. The [web checks](../tests/test_callable_links.py)
cover encoded Unicode, reserved characters, invalid bindings and revocation.
The protected CLI checks (`7d29a570:tests/test_desktop_protected_navigation.py`)
verify refreshed captions, no credential forwarding, denial on first visit
and revocation on Back. The denied cached input received no Qt show event.
