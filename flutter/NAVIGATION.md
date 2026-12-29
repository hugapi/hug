# Moving between Flutter pages

From the repository root, open the shipping example in a trusted local
session. Choose one host.

```sh
cd examples/shipping
hug ui --flutter app.py
hug web --flutter app.py
```

Type a weight, visit **Packing guide** and press **Back**. The original
draft remains in the window. To start with the guide, add
`--page /packing` before `app.py`. The app's Back control keeps the last
100 transitions. It does not change the browser address or history.

## Declare destinations

```python
import hug

hug.site(navigation=[("Home", "/"), ("Hours", "/hours")], accent="#245c90")


@hug.page("/hours")
def hours():
    return hug.column(hug.heading("Hours"), hug.text("Weekdays 9–5"))


@hug.page("/")
def home():
    return hug.column(hug.heading("Welcome"), hug.link("Opening hours", hours))
```

Use a fixed local path or a page function without arguments in `hug.link`.
A menu is optional. Flutter uses the validated site accent to seed its
light and dark palettes, respects high contrast, and treats fonts and
spacing as preferences. Font appearance depends on the client.

For public pages the first visit builds the page. Returning to a page reuses its controls,
drafts and results. Tables refresh on return. Wait for a submission to
finish before leaving. Close the window to end the desktop session, or
stop the local server to end the web session.

## Access and limits

Only declared links on the current page or menu can select another page.
The worker rejects stale view tokens, including submissions from a
previous visit. A menu controls presentation. Enforce access in Python.

The public menu accepts fixed, parameterless public component pages.
For a signed-in session use `hug ui --page /review --sign-in app.py`
or replace `ui` with `web`. A fixed inline link can open a different page
taking just `_actor` with the same provider. The client receives the
authored label and a temporary link identifier. Keep sensitive information
out of labels. Different providers and live peer notices require separate
sessions. Dynamic links remain unavailable.

Cancel to keep the current form or confirm leaving to discard drafts.
Each transition, including Back, rechecks access and builds a fresh view.
Only destinations are remembered. Changed identity or revoked access ends
the session. If the navigation reply is lost, reopen and sign in again.
Use `hug web --html app.py` for website routing and semantic HTML.

For maintainer checks, run `python -IB flutter/test_navigation.py` with
the matching installed core. In `flutter/`, run
`flutter --no-version-check test --no-pub test/site_navigation_test.dart`.

## Reviewed numeric page trial

The development launcher can open one public component page directly.
For example, save this in a disposable `books.py` file.

```python
import hug


@hug.page("/books/{book_id}")
def details(book_id: int):
    return hug.column(hug.heading("Book details"), hug.text(str(book_id)))
```

Run `hug library books --root . --json` for import-free inspection. Check
`numeric_pages` and review the source before using its `module_review`
value in place of `REV`. Choose one command for a trusted launch.

```sh
hug ui --project-review REV --page '/books/{book_id}' --page-param book_id=7 books.py
hug web --project-review REV --page '/books/{book_id}' --page-param book_id=7 books.py
```

The receipt checks source freshness. It grants no access and does not bind
the ID. Studio must review the file, route and exact value together each
time. Use public IDs only because command arguments may be visible locally.
The page receives an integer. This trial accepts a single final placeholder,
a synchronous factory with one required plain `int` argument and decimal
IDs from 0 through 2147483647 without signs or leading zeros.

The selected page opens alone. It does not add a navigation destination or
expose a new HTTP route. Provider-backed pages, HTML templates and computed
routes are outside this trial. Static inspection keeps computed text opaque.
Installed Linux and Chromium trials displayed 0 and 7 with one factory call
per launch. `test_reviewed_launch.py` covers invalid IDs, altered source,
protected bindings and repeated opens.

### Focus a reviewed numeric page location

For the example above, add `--focus-node 0.0` before `books.py` to focus
the heading. The root is 0 and each child index starts at zero. The computed
book ID at 0.1 remains opaque and cannot be selected. Review the exact
location alongside the ID. On a directly declared public form, optionally
select one of `--focus-field note`, `--focus-action` or `--focus-result`.
The route parameter is never an editable field.

The paired CLI reports a structural `focus` description on each numeric
page. Null entries preserve opaque child positions. The renderer checks
the address before import, then compares the live path, qualified form key
and public field names with the reviewed description before opening.
An unavailable target stops launch. Trusted imports and the page factory
may already have run when a live mismatch is detected. Focusing an action
does not submit it. Page authorization and registration rules still apply.

A protocol 28 tag alone does not establish support for this combination.
The CLI requires the renderer capability `REVIEWED_NUMERIC_FOCUS`. Before
launching, studio must also find the selected node in the CLI's static
description. This protects against mixing versions in either direction.

## Returning to a long result

In a native form, tab back to the submit button after revisiting the
inputs. Press **Ctrl+End** to reveal the last line of the response.
**Ctrl+Home** brings the button back into view. Neither key submits the
form again. In a text field these shortcuts still move the caret.
The browser keeps its own page scrolling shortcuts.
