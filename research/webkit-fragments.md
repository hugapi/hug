# Editing an existing draft after following an error link

On Linux WebKit 27.2 with scripts disabled, an error link can focus its
input and still leave it unable to accept typed characters. In the shipping
example, **Shift+Tab, Tab, Right Arrow** restored editing at the end of the
retained value. Tab can select the entire value. Check the caret before
typing over an existing draft.

## Reproduction

The independent `WebKitFragmentTests` probe in
`browser_tests/test_shipping.py` opens a fresh page with scripts disabled.

```html
<a href="#a">Weight</a><input id="a">
```

Press Tab and Enter, check which element has focus, type `12`, and read
the input value. The input had focus but stayed empty. In separate fresh
pages, waiting 300 or 1,200 ms before typing gave the same result. Individual
key presses, a mouse click on the link, an explicit `tabindex="0"`, an
email input and a textarea all reproduced the problem. These observations
rule out a short delay in the test as a reliable remedy. They don't
establish the underlying engine cause.

A link to a visible label with `tabindex="-1"` followed by Tab also worked.
That design adds a step for users who can already type after following a
direct link. Keep direct field links in the HTML, keep the enhanced page's
focus handling, and retain the immediate-typing probe as an expected
failure. Recheck the workarounds when that probe starts passing.

## Installed form check

With a Hug wheel installed and the Playwright engines available, run from
the checkout with the environment's scripts directory first on `PATH`.

```sh
for engine in webkit firefox chromium; do
    HUG_BROWSER=$engine python -IB -m unittest discover -s browser_tests -p test_shipping.py -v
done
```

The new keyboard test submits an empty weight, then an invalid `10x`.
It follows the error link, returns through normal keyboard focus, removes
only the final `x`, types `.5` and verifies the result `13.125`. This checks
both deletion and insertion without replacing the original `10`.

On 2026-12-25 this passed with Playwright 1.66.1 on headless Linux
WebKit 27.2 (WPE), Firefox 162.0.1 and Chromium 161.0.8219.4. The isolated
CPython 3.12 environment used Hug 3.0.0a2 on x86-64, wheel SHA-256
`173d8b64ff365d52418a7eb3fd99cf8890bdc1957fc1f121ced22328545e18bd`.
The direct-typing probe still failed as expected on WebKit. Desktop Safari,
mobile browsers and assistive technologies remain untested here.
