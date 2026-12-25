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

Installation downloads the browser. On a fresh Linux runner, CI adds
`--with-deps` to install the required system libraries. Once installed,
the tests use temporary projects, local files and loopback servers.
The documentation test explicitly puts Chromium offline and checks the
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
