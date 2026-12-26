# Decimal entry on a narrow shipping form

All 36 automated browser runs kept `1,25` intact and rejected it. None
sent `125`. The standalone [calculator](../examples/shipping/file.py)
and [composed site](../examples/shipping/app.py) accepted the same
signed decimals in US English, German and French browser contexts.

| Weight typed and decoded from the POST | Standalone | Composed site | Domestic result |
| --- | --- | --- | --- |
| `1,25` | 400 | 400 | No result, draft still `1,25` |
| `+2.5` | 200 | 303 | `3.125` |
| `-0.5` | 200 | 303 | `-0.625` |

The site follows a successful POST with a GET. The example accepts
negative weights because the Python function multiplies any finite
weight. A real shipping application would need its own range rule.

## Run the study

Use the checkout with an isolated Python environment containing the
exact Hug wheel under test. Follow the [browser setup](../browser_tests/README.md)
for Playwright 1.66.1, Chromium and WebKit. To include the 12 accessibility
scans, set `HUG_AXE_JS` to the absolute path of a trusted local copy of
`axe-core@4.10.3/axe.min.js`. Otherwise the driver reports them as skipped.

From the checkout root, pass the path to that same wheel.

```sh
python -IB research/numeric-entry.py /path/to/installed-hug-wheel.whl
```

The [driver](numeric-entry.py) verifies the installed files before launching
any browser. It prints the wheel digest, browser versions and current case,
stops on the first failure and uses only temporary files and loopback servers.
The run itself needs no downloads or Qt installation.

Both Linux x86-64 wheels below passed all 36 cases on CPython 3.12.16
with headless Chromium 161.0.8219.4 and WPE WebKit 27.2. Supplying the
first wheel with the second installed failed before launching a browser.

| Build | Wheel SHA-256 |
| --- | --- |
| Frozen `70157f9e8bf908bcd3c269dd57e47e44a82a3684` | `910554c0791b786bc174dcb5aaf59ddfccee082511a89a6a8dceccc4ea10291d` |
| Local follow-up build `desktop70` | `2f7fb237922eb9edbf8ff67f780e7641af6939191a9ab6e2a64e4d6a2b2cb113` |

## What each case checks

1. Copy both shipping files to an empty directory. Run
   `hug ui --web --no-open calculate_shipping` and separately
   `hug ui --web --no-open app.py`. The probe used the installed
   [UI server harness](../browser_tests/test_shipping.py).
2. For each engine and form, create fresh contexts with locale
   `en-US`, `de-DE` and `fr-FR`. Check `navigator.language`. Try
   320 × 800 at default size, 320 × 800 with root font size 200%,
   and 640 × 800 with [CSS zoom 2](../browser_tests/test_unstyled.py)
   and application scripts disabled. Reapply sizing after navigation.
3. Tab to Weight, a textbox with `inputmode="decimal"`. Type `1,25`
   and press Enter. Check the field before submitting and decode
   `weight` from each POST. Verify focus on **Check your submission**,
   the retained draft, `aria-invalid="true"` and code `invalid_float`.
   The field's accessible description was “Weight must be a finite
   number. Use a decimal point, for example 1.25.” The hint appeared
   only after rejection, in English in all three locales.
4. Tab to the error link and press Enter. With scripts disabled,
   Tab past the link instead. Check that Weight has focus and is
   in view. Select all and submit `+2.5`. Verify that the summary
   and description clear. Select all in Weight again and submit
   `-0.5`. Check each result and horizontal overflow at every state.

No page overflowed horizontally. The [axe-core 4.10.3 check](../browser_tests/test_accessibility.py)
reported no violations on the 12 default-size rejection pages.
Browser locale does not exercise physical keyboard layouts, mobile
decimal key availability or translated messages. CSS scaling does
not exercise browser zoom. These checks used automation and did
not include a screen reader or a person typing.

## Can a phone user make the correction?

That remains open. The [HTML standard](https://html.spec.whatwg.org/multipage/interaction.html#attr-inputmode)
defines `inputmode` as a keyboard hint. A decimal keyboard can offer the
locale's comma and may omit the minus key, as described in
[MDN's keyboard options](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Global_attributes/inputmode#decimal).
Playwright can type a period even when a phone keyboard would lack one.

On an iPhone and Android phone, try a French or German keyboard with the
same form. Record which separator appears, whether a period and minus
are reachable, whether the keyboard obscures the correction and whether
the user can finish without pasting. Compare a standard text keyboard
if correction requires changing the device language. A visible example
before submission could clarify the accepted syntax but cannot supply a
missing key.

Keep the submitted text intact. A future locale-aware parser would need
an explicit rule for ambiguous values such as `1,250` and equivalent
checks across CLI, web and native forms. This study makes no change to
parsing or keyboard hints.
