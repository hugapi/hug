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

The [native navigator](../python/hug/_desktop_navigation.py) retains a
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

## Access and exclusions

A public desktop window disables links to guarded pages. On the web,
visiting a guarded link checks the destination's current provider.
The [resource exercise](resource-edit/README.md) demonstrates the difference
between selecting a book and acquiring permission to edit it.

For a local access check run `hug dev research/resource-edit/books.py`
from the checkout. Set `BASE` to the printed origin without a trailing slash.

```sh
curl -i -H 'Authorization: Demo Ada' "$BASE/books/8"
curl -i -H 'Authorization: Demo Lin' "$BASE/books/8"
```

Expect 200 and 403 respectively. These fictional identities are for loopback
only. Stop the server with Ctrl+C.

Keep site menus fixed. Callable links exclude templates, API operations,
query routing and external URLs. Protected desktop navigation and native
resource-bound form actions remain separate work. Before enabling them,
check identity and eligibility again on Back, retire all cached pages on
identity change and reject a remapped writer before dispatch. A writer
must authorize the selected record again at commit time.

## Reproduce the checks

From the checkout with the wheel installed, run

```sh
for suite in page_links callable_links page_paths resource_partial desktop_navigation desktop_destinations desktop_signin
do
    python -IB -m unittest discover -s tests -p "test_${suite}.py" -v || exit 1
done
```

All 33 checks passed on Linux CPython 3.15 with PySide6 6.11.2 offscreen.
The [desktop checks](../tests/test_desktop_destinations.py) kept two book
drafts separate, submitted only the selected one and lowered the capacity
to two to test refusal. The [web checks](../tests/test_callable_links.py)
cover encoded Unicode, reserved characters, invalid bindings and revocation.
