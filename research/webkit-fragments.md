# Editing an existing draft after following an error link

On Linux WebKit 27.2 with scripts disabled, an error link can focus its
input and still leave it unable to accept typed characters. In the shipping
example, **Shift+Tab, Tab, Right Arrow** restored editing at the end of the
retained value. Tab can select the entire value. Check the caret before
typing over an existing draft.

A later check on Linux with the desktop46 wheel and Playwright 1.66.1
reproduced this on WPE WebKit 27.2 at 320 by 600 pixels. On a real
400 response with scripts disabled, typing `10` immediately after
Tab and Enter left Weight empty. Tab twice and the return-to-field
sequence each allowed typing `10`. All three paths worked on Chromium
161 and Firefox 162. These results do not cover desktop or mobile Safari.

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

## Compare keyboard paths after a real POST

On 2026-12-25 I repeated the shipping exercise with the same three
headless engines, Playwright 1.66.1, scripts disabled and a 320 by 600
viewport. The worker environment held only Hug 3.0.0a2 and CPython 3.12.
Wheel SHA-256 was
`3409964b8ec51eb6f4763752451aea9f51cef2349ada10988b2d01493d5a4aa8`.

From the fresh form, press Tab and Enter to submit a blank weight. Check
that the summary receives focus and the field description is **Weight is
required.** Try each path in a fresh browser context.

| From the summary | Linux WebKit | Chromium and Firefox |
| --- | --- | --- |
| Tab, Enter on the link, type `10` | Field focused, still empty | `10` |
| Tab, Tab, type `10` | `10` | `10` |
| Tab, Enter, Shift+Tab, Tab, type `10` | `10` | `10` |

Two Tabs work here because there is one summary link and Weight is
the first control. With a retained `10x`, normal Tab navigation selected
all three characters. Right Arrow, Backspace and `.5` produced `10.5`
and the domestic result `13.125` in all three engines. End alone after
following a link did not restore editing on Linux WebKit.

I also tried moving the single `autofocus` attribute from the summary
to Weight in the intercepted HTTP 400 response, leaving the summary and
field descriptions intact. All three engines accepted immediate typing
in the empty field. But pressing Enter again without typing sent a second
POST in each engine. With summary focus the same key sent no request.
For a retained `10x`, field autofocus started at offset zero. The same
Right Arrow and Backspace sequence edited the first character instead of
the last. These checks favor retaining summary focus.

The [first steps](../docs/1.-first-steps.md) now use the ordinary Tab
path. The shipping suite above checks both Tab stops, the accessible
description, a real correction and the international result `45.0`.
The native link limitation remains. Enhanced component pages handle
ordinary error link activation separately through explicit field focus.

## Standalone correction with scripts enabled

The standalone form now shares the composed page's focus helper. Only
HTTP 400 responses with a link to a declared field get the helper.
Its only job is to focus the linked control in the same form. If focus
fails or scripting is unavailable, the link still works as a fragment.

The installed shipping test `test_error_link_accepts_immediate_keyboard_edits`
verified both empty and retained drafts on all three Linux engines above.
After each summary, Tab and Enter allowed immediate editing. Typing
`10x`, submitting, following the second link and pressing End, Backspace
then `.5` gave `10.5` and a result of `13.125`. The test checked a fresh
script nonce against the response policy and the exact static helper
on each rejection. Initial and successful pages had no script and
identical policies.

Wheel SHA-256 was
`e19bdc596e8a435fd53f8f85e0b458213d8f0e400cd0738e6fb0872af5c2196b`.
The script-free Tab paths still passed. The WebKit-only minimal HTML
probe still failed as expected, so keep the fallback instructions.
