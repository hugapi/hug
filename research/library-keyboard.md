# Recover after a library import fails

In the Linux desktop107 build, Tab four times and Enter in
`hug web --no-open math.missing_example` opened a plain text 422 response
in an untitled tab. There was no focusable link. The previous tab still
showed an approval button whose single-use review had already been spent.

[Keyboard regression](../browser_tests/test_library_recovery.py) exercises
the installed CLI with scripting disabled. In a fresh environment with the
Hug wheel and browser test dependencies, activate the environment and run

```sh
python -IB -m unittest discover -s browser_tests -p test_library_recovery.py -v
```

Repeat with `HUG_BROWSER` set to `firefox` and `webkit`. Chromium is the
default. On Python builds without a file-backed math extension only the
project case runs.

- A missing compiled member fails inspection. Tab reaches **Return to the
  library**. Enter obtains a new review by GET without importing again.
- A project import records the attempt and raises a private error. The
  failure tab shows neither exception details nor the review identifier.
  Returning to the library leaves the count at one. A separate approval
  imports once more and opens a form. The handler has still never run.

Both cases retain HTTP 422 and the review page's no-store and script
restrictions. The link returns to the starting catalog. It does not
restore filters or type choices. Other errors and non-HTML requests keep
their existing responses. These checks use Playwright key events, with
no focus calls. They do not test screen reader speech or OS tab switching.

Linux desktop110 installed wheel verification passed both cases on Chromium,
Firefox and WebKit without a display. The full five-test browser library
group passed on each engine. All 13 installed library command tests passed.
