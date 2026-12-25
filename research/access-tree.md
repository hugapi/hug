# What reaches the accessibility tree

HOPE 311 calls for error association, a single success announcement and
the same behavior after replacing one control. The [browser checks](../browser_tests/test_access_tree.py)
use a locally installed wheel, disposable projects and keyboard input.
Chromium exposes its computed tree via the DevTools protocol. The optional
[Linux reader](access-tree.py) queries Firefox through AT-SPI, the native
accessibility interface used by assistive technology.

## A false error after a successful save

Firefox exposed an empty native `required` control as both required and
invalid on initial load and again when the board cleared and refocused
Text. This happened even with `novalidate`, no visible error and no
`aria-invalid` attribute. Adding `aria-invalid="false"` did not clear
that platform state in an isolated textarea comparison.

Hug already validates these forms on the server. The renderer now keeps
the visible required marker, sets `aria-required="true"` and marks a
field invalid on an actual validation error. This changes native
`:required` matching and the browser's missing-value validity flag.
Application code should keep relying on server validation.

## Reproduce

Follow the [browser setup](../browser_tests/README.md) with Playwright
1.66.1. Run from the checkout with the installed wheel's scripts directory
first on `PATH`. The default check uses Chromium and needs no desktop tools.

```sh
python -IB -m unittest discover -s browser_tests -p test_access_tree.py -v
```

The opt-in Linux check needs Playwright Firefox, `dbus-daemon`,
`/usr/libexec/at-spi2-registryd` and a trusted system Python with
`pyatspi` and GLib. Point the browser path at the existing installation
because the test gives Firefox a temporary home.

```sh
PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}" \
  HUG_BROWSER=firefox HUG_ATSPI_PYTHON=/usr/bin/python3 \
  python -IB -m unittest discover -s browser_tests -p test_access_tree.py -v
```

Check that all three tests ran. Firefox without the explicit reader and
WebKit skip this suite. Each native case starts a dedicated local bus and
registry, disconnects from display sessions and uses in-memory settings.
The helper checks the temporary bus address before loading AT-SPI.
No speech output, external accounts or real user data are involved.

## Results and limits

On Linux x86-64, CPython 3.12 and the 3.0.0a2 development wheel, both
backends passed the following checks.

| Workflow | Observed behavior |
| --- | --- |
| Shipping without scripts | Weight starts required and valid. An empty submission focuses the summary. The field exposes the invalid state and a description relation to “Weight is required.” |
| Tracker without credentials | HTTP 403 exposes an Access required heading and a keyboard-focusable recovery link. No editable field or table remains. |
| Board before and after editing | The original single-line control without scripts and the enhanced five-row textarea with a custom accent submit the same public names and values. CLI help is byte-identical. The saved row appears under Created and Text. The reset textarea has focus and remains required without an invalid state. |

Chromium exposes one polite status region. The initial Firefox probe
occasionally missed events during registration. The reader now waits for
a platform focus event before submission and can repeat the Tab movement
to the button. It submits only once. Five consecutive runs of the edited
board observed a single “Saved.” insertion in the polite status region
through 500 ms after that event. This window catches immediate duplicates.
A separate local
probe of eleven empty controls found no premature invalid states in
either engine. Firefox exposed required on all eleven. Chromium's protocol
omitted the required property on file, select and date/time controls
with both native and ARIA marking.

These results do not establish what a person hears. For a hands-on trial,
use a screen reader to reach the rejected Weight field by keyboard and
confirm the correction is understandable. Save one post, count spoken
confirmations, then begin a second draft. Check that the empty reset
field is announced without an error and refreshing rows do not interrupt
typing. Record browser, operating system, reader and version. Also check
the required state on file, select and date/time controls.
