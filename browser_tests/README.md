# Browser checks

Activate an isolated environment with the Hug 3 wheel installed. Run the
following commands from the repository root with that environment's scripts
directory first on `PATH`. CI reuses the Ubuntu Python 3.12 wheel after the
regular test suite.

```sh
python -m pip install --only-binary=":all:" playwright==1.66.1
python -m playwright install --only-shell chromium
python -I -m unittest discover -s browser_tests -v
```

These checks explicitly select `hug web --html` for semantic browser forms.
The default test browser is Chromium. To exercise the other engines, run these
additional commands in a POSIX shell. The same `HUG_BROWSER` choice applies
to the disposable browser checks in `hug test --interfaces`. Only
`chromium`, `firefox` and `webkit` are accepted.

```sh
python -m playwright install firefox webkit
HUG_BROWSER=firefox python -I -m unittest discover -s browser_tests -v
HUG_BROWSER=webkit python -I -m unittest discover -s browser_tests -v
```

Installation downloads the browser. On a fresh Linux runner, CI adds
`--with-deps` to install the required system libraries. Once installed,
the tests use temporary projects, local files and loopback servers.
The documentation test puts the selected browser offline and checks the
exported site over `file://` with JavaScript enabled and disabled.

The suite also exercises board sessions, retries, permission revocation
and browser fixtures run by `hug test --interfaces`. The shipping tests
check keyboard navigation, submission, errors and recovery with JavaScript
disabled at 320 and 960 CSS pixels. The narrow layout is checked for overflow
under forced colors and double-size text. The second edit adds a select
control and a default-true checkbox, then checks focus and result visibility
in a 320 × 568 viewport.

Set `HUG_SCREENSHOTS` to a directory outside the checkout to save full-page
shipping screenshots. Manual screen reader review is still needed.

To include offline accessibility checks, set `HUG_AXE_JS` to the absolute
path of a trusted local copy of `axe-core@4.10.3/axe.min.js`. The tests
load this file into the disposable browser and verify its version. Without
it the focus, landmark and keyboard regressions still run. Check any
incomplete findings manually, including content outside the viewport.

Run the [two-page shipping tutorial](../docs/shipping-site.md) in isolation
with the installed wheel and optional axe file.

```sh
python -IB -m unittest discover -s browser_tests -p test_accessibility.py -k shipping_site -v
```

The test launches `hug web --html --no-open app.py` from a clean copy of the
two shipping files. It uses the keyboard to visit the packing guide, return to the
calculator, submit a missing weight and correct it via the summary link.
It checks that the field exposes the same correction to assistive technology,
the international choice survives, and the corrected quote is 45.0.
It repeats the flow with scripts disabled and author styles switched
off after navigation. Axe scans the styled pages, errors and result.
The error check also doubles the root font size at a 320 CSS pixel
viewport. After a native navigation the visible result has the status
role. After a partial update only the persistent live region carries a
short success notice. Check browser zoom and actual speech manually.

## Synthetic preview checks

Run the keyboard and privacy checks independently with the same installed
wheel and engine settings.

```sh
python -I -m unittest discover -s browser_tests -p test_inert_preview.py -v
```

At 320 CSS pixels, Tab through the configured order, edit the example
email, multiline text and list item, press Enter, select a delivery method
by initial and toggle the checkbox. Run this with scripts enabled and
disabled. The test records page requests, blocks destinations outside the
preview URL and expects one GET. It also checks for empty cookies and
local storage, unchanged project files and absence of markers for imports,
default evaluation and writes. A separate check breaks a setting by naming
a private field, verifies the old content disappears and activates the
recovery link from the keyboard after repairing the file.

Both tests passed separately on the three engines below using the Hug CLI
from wheel `c2abceeeed148820691c6a2e5f74076f9eafc65aa49ac7155cd3953b749ac2f4`.
These checks use clean browser contexts. They do not cover extensions,
saved autofill profiles or browser history on a user's machine.

## Local compatibility run

Linux x86-64, CPython 3.12.16, Playwright 1.66.1, Jinja2 and offline
axe-core 4.10.3. The tested Hug 3.0.0a2 wheel had SHA-256
`f0649189ce634fb76934ea4c8cf19639b17cba36fb9cfda82a47b183107b59dc`.
The WebKit WPE build used temporary ICU 74, libjpeg-turbo8 and libmanette
libraries on this Fedora host.

| Headless engine | Passed | Skipped | Expected failures |
| --- | ---: | ---: | ---: |
| Chromium 161.0.8219.4 | 28 | 1 | 0 |
| Firefox 162.0.1 | 28 | 1 | 0 |
| WebKit 27.2 | 28 | 0 | 1 |

[Error recovery](../docs/accessibility.md) covers two successive validation
responses, a lost response and delayed validation while editing a sibling
form. The enhanced keyboard test types immediately after Enter in all three
engines. It uses no selection workaround. On the pre-change wheel WebKit
left the field empty, failed to focus the connection failure message and
had no live status for the sibling case. All four recovery checks pass on
the updated wheel.

The additional probe originally ran only on WebKit. It now [compares the
installed form with minimal HTML](../research/webkit-keyboard.md) in all
three engines. On a minimal HTML page with
`<a href="#a">Weight</a><input id="a">`, activating the link moved focus
to the input but immediate keyboard typing left the value empty. Both
shipping recovery flows initially failed. In WebKit the script-free tests
use Control or Command+A before typing a correction. The separate
`WebKitFragmentTests` probe preserves direct typing as an expected failure.
When it starts passing, remove the selection workaround and rerun the
shipping and component flows. This observation is specific to the tested Playwright
engine. Desktop Safari and assistive technology still need manual checks.

Firefox initially rejected intercepted navigation with `NS_ERROR_OFFLINE`.
The [fixture adapter](../docs/fixtures.md) installs a context route before
creating a page and blocks unexpected requests. Only Firefox omits the
additional offline flag for those in-memory cases. The file-based docs
test still runs offline. It observes horizontal scrolling directly because
Playwright's property matcher stalled with scripts disabled. Blog keyboard
checks wait for the About navigation before sending Tab.

For [200% browser tab zoom](../research/browser-zoom.md), run
`HUG_BROWSER_ZOOM=1 python -IB -m unittest discover -s browser_tests -p test_browser_zoom.py -v`
with full Playwright Chromium. This opt-in test opens a fresh profile with
a temporary extension and checks the browser's actual zoom level. The
headless shell used for the ordinary checks cannot load the extension.
