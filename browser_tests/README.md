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

The default is Chromium. To exercise the other engines, run these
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

## Local compatibility run

Linux x86-64, CPython 3.12.16, Playwright 1.66.1, Jinja2 and offline
axe-core 4.10.3. The tested Hug 3.0.0a2 wheel had SHA-256
`2706f409f4e7bfff9f0e787a4409ba26d55156e4a30bf4e877f8cea7a1637368`.
The WebKit WPE build used temporary ICU 74, libjpeg-turbo8 and libmanette
libraries on this Fedora host.

| Headless engine | Passed | Skipped | Expected failures |
| --- | ---: | ---: | ---: |
| Chromium 161.0.8219.4 | 23 | 1 | 0 |
| Firefox 162.0.1 | 23 | 1 | 0 |
| WebKit 27.2 | 23 | 0 | 1 |

The additional probe runs only on WebKit. On a minimal HTML page with
`<a href="#a">Weight</a><input id="a">`, activating the link moved focus
to the input but immediate keyboard typing left the value empty. Both
shipping recovery flows initially failed. On WebKit the tests now use
Control or Command+A before typing a correction. The separate
`WebKitFragmentTests` probe preserves direct typing as an expected failure.
When it starts passing, remove the selection workaround and rerun both
shipping flows. This observation is specific to the tested Playwright
engine. Desktop Safari and assistive technology still need manual checks.

Firefox initially rejected intercepted navigation with `NS_ERROR_OFFLINE`.
The [fixture adapter](../docs/fixtures.md) installs a context route before
creating a page and blocks unexpected requests. Only Firefox omits the
additional offline flag for those in-memory cases. The file-based docs
test still runs offline. It observes horizontal scrolling directly because
Playwright's property matcher stalled with scripts disabled. Blog keyboard
checks wait for the About navigation before sending Tab.
