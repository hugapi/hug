# Guarded library form acceptance

[The shared fixture](guarded-library.py) represents the Python a page editor
could save. It imports `calendar.isleap`, binds `year=int` once and puts the
form on a page with an explicit actor provider. The synthetic credential,
account file and page-open marker exist only for these isolated checks.
Both tests copy the same file to a fresh application directory. They run
without an editor and do not exercise generation or saving.

## Repeat the checks

From the source checkout, activate a test environment with the installed
wheel, the native extra and [browser prerequisites](../browser_tests/README.md).
Put the environment's commands first on PATH.

```sh
python -IB -m unittest discover -s tests -p test_desktop_guarded_library.py -v
for engine in chromium firefox webkit; do
    HUG_BROWSER="$engine" python -IB -m unittest discover -s browser_tests -p test_guarded_library.py -v
done
```

The native test (`7d29a570:tests/test_desktop_guarded_library.py`) uses a temporary
package initializer to drive Qt through the installed `hug ui --sign-in`
command. The [browser test](../browser_tests/test_guarded_library.py) uses
the installed `hug dev` on loopback with scripts enabled and disabled.

## Results

Linux x86-64, wheel SHA-256
`2465f516ecbb28b14075f80f690e4b9b8b613fe2c3affdc856d5d3b326da84f1`.
Passed on CPython 3.12.16 with Qt 6.12.1 and CPython 3.15.2 with Qt 6.11.2.
Playwright 1.66.1 on CPython 3.12.16 passed all six browser configurations.

- Missing browser authorization returned 403. An invalid desktop credential
  exited with code 2. Neither attempt reached the page factory.
- Keyboard entry followed by Tab and submission returned `false` for 1900
  and `true` for 2000. Year cleared and regained focus after each result.
- With 2004 typed and the same credential, the provider changed from Ada to
  Lin before submission. The browser received 409 and lost the old result.
  With scripts enabled, focus moved to the form-unavailable message.
  With scripts disabled, Tab reached **Open this page again** on the
  **Form out of date** page. Enter issued a GET. Both paths opened an empty
  form with no prior receipt. Qt hid the entire form and result, then
  displayed the access-required message.

These checks cover application behavior with automated keyboard input,
headless browsers and offscreen Qt. Physical display, screen reader,
macOS and Windows behavior remain unverified. For a separate check of
invocation counts on refusals, see [the marker-writing test](../tests/test_library_bind.py).
