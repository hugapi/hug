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

The first visit builds the page. Returning to a page reuses its controls,
drafts and results. Tables refresh on return. Wait for a submission to
finish before leaving. Close the window to end the desktop session, or
stop the local server to end the web session.

## Access and limits

Only declared links on the current page or menu can select another page.
The worker rejects stale view tokens, including submissions from a
previous visit. A menu controls presentation. Enforce access in Python.

This Flutter path supports public, fixed, parameterless component pages.
Protected destinations and dynamic links are unavailable in this menu.
Start a supported protected page separately with
`hug ui --flutter --page /review --sign-in app.py`. Signed-in pages remain
isolated. The worker never forwards a credential through navigation.
Use `hug web --html app.py` for website routing and semantic HTML.

For maintainer checks, run `python -IB flutter/test_navigation.py` with
the matching installed core. In `flutter/`, run
`flutter --no-version-check test --no-pub test/site_navigation_test.dart`.
