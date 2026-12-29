# Check the price after choosing express

For a package weighing 10 with **International** checked, standard shipping
costs **45.0** and express costs **53.0**. In the tested Qt window, pressing
Down and then Return in the open **Speed** list selected express. The
submitted price confirmed the choice.

**The installed framework revision matters.** In the protocol 25 run and
early protocol 26 build, Qt accessibility selection could highlight
express without moving the popup's current row. Return submitted standard.
In the later protocol 26 run with hug at `91c95c69`, both Toggle and
Selection followed by Return submitted express. Escape after either
action kept standard. This is an offscreen Qt interface test. The
[AT-SPI exercise](assistive.md#calculate-correct-and-retry) still needs
a repeat on the corrected build with real desktop assistive technology.

## Try the handoff

Copy [the express calculator](../../../examples/express/file.py) to
`file.py` in a temporary directory. Use a [matching installed pair](../../docs/native.md).
Only run Python you trust.

1. Start `hug design --native file.py:calculate_shipping`. Change the
   **Weight** label to **Weight (kg)** and the hint to **Include packaging.**
   Select the form and set the title to **Parcel costs**. Review and choose
   **Back to design**. Check that the draft remains. Review again and save.
2. In the same folder open `hug design --web calculate_shipping`. Verify
   those labels and the title. Change the button to **Get quote** and the
   result heading to **Quote <USD>**. Review the changes and save. The clean
   native editor should pick up both labels. Both editors save presentation
   in `file.hug.toml`. Leave the rates and choice definitions in Python.
3. Run `hug ui --native calculate_shipping`. Submit **bad**, then replace
   the invalid text with **10**. Expect **12.5**. Tab to **International**,
   press Space and submit again. Expect **45.0**.
4. Tab to **Speed**, press Space to open the list, Home to start on
   standard, Down to highlight express, then Escape. Submit and check for
   **45.0**. Open the list again, press Home, Down and Return. Check the
   closed combo says **express**. Tab to **Get quote**, press Space and
   check **53.0**. Clear the weight and submit again. The old price should
   disappear and focus should return to **Weight (kg)**.
5. Run `hug ui --web calculate_shipping` using the same files. Check the
   same rates, changing the closed **Speed** control with the Down key.
   The [plain shipping example](../../../examples/shipping/file.py) has
   the two standard prices and no **Speed** control.

## Run the installed tests

Use the paired Python environment with Qt. The test driver (`7d29a570:designer/research/acceptance/native_shipping.py`)
uses [Playwright](../../benchmarks/browser.md) in that environment unless
`HUG_STUDIO_BROWSER_PYTHON` points to a separate interpreter with Playwright.
For a separate runtime, set `GUIBUILDER_HUG_ONLY_PYTHON` to an interpreter
with the same hug wheel and PySide6. Run from the repository root.

```sh
export QT_QPA_PLATFORM=offscreen
for browser in chromium firefox webkit; do
    GUIBUILDER_BROWSER="$browser" python -IB \
        designer/research/acceptance/native_shipping.py -v || break
done
```

The editor checks add a marker that would create a file if Python loaded
the function module. Neither editor created it. The test checks the complete
saved settings and original source, then copies the unmarked Python and
those settings into a fresh project. Both runtimes use the same bytes.
The [browser helper](native_shipping_web.py) uses JavaScript in the editor
and submits the live HTML form with JavaScript disabled. Blank and invalid
weights returned HTTP 400. Each valid quote returned HTTP 200. Clearing
the weight removed the previous result.

The offscreen observer (`7d29a570:designer/research/acceptance/native_shipping_window.py`) runs as the temporary
package initializer for the native CLI. It tabs through real controls and
reads focus, combo value, popup row state, activation signals and submitted
results. Invalid input retained the rejected text, focused the weight
control and hid the result. A valid submission focused the read-only result.

The earlier protocol 25 results follow.

| Action after opening **Speed** on standard | Current popup row before close | Combo activation index | Closed combo and submitted price |
| --- | --- | --- | --- |
| Down, Escape | express | None | standard · 45.0 |
| Express row's Qt **Toggle**, Return | standard | 0 | standard · 45.0 |
| Qt selection interface selects express, Return | standard | 0 | standard · 45.0 |
| Down, Return | express | 1 | express · 53.0 |

In all four cases the popup item reported express as selected before
closing. The closed combo's accessible value agreed with its actual value.
The checks require keyboard confirmation and cancellation to work. They
print the direct actions separately so a change in platform behavior is
visible without requiring the old limitation to persist.

## Recorded installation

Both examples passed with Chromium, Firefox and WebKit on Linux x86-64 on
25 December 2026. The editor and separate runtime used CPython 3.15.2,
PySide6 and Qt 6.11.2. The browser helper used CPython 3.12.16 and
Playwright 1.66.1. Both wheels reported protocol 25.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `906714e5b040b23720854271581c7eb88f58be48de3ee560ab7270e78c382a42` |
| hug-studio 0.1.0a1 | `c6d8ef01ba05373dee878aecd5d6e1c63633456dded49ebda834a4765d30db50` |

The later protocol 26 run used studio `c3ba0815` and hug `37ffa437`
(wheel SHA-256 prefixes). The same two examples passed Chromium and
Firefox once each and WebKit three times. On all five runs the popup
current row was express after either accessibility action. Return
activated index 1 and submitted 53.0. Escape sent no activation and
submitted 45.0. Keyboard confirmation gave 53.0 too.

An earlier WebKit replay sometimes entered just the first letter of
a simulated key sequence after the error page loaded. The repeated
exercise uses the form fill API for weight, checks the value before
submission and follows the summary link to verify focus. It uses keys
for checkbox, submit and speed selection. The result does not establish
reliable per-character WebKit input immediately after a page transition.

No personal desktop, AT-SPI session or speech output was used. These
automated checks cover example calculations and synthetic keyboard events.
The prices come from the example functions. No carrier was contacted.

## Replaying the saved form with hug test

Use the same hug wheel in the Qt and Playwright environments. The browser
interpreter needs that wheel even when using a separate browser driver.
Choose a core build with [native fixture support](../../../docs/fixtures.md).
The test now writes a disposable companion fixture after both editors have
saved. It invokes `hug test calculate_shipping --interfaces` once per
renderer, keeping the edited Python and TOML byte-identical. The browser
fixture uses Chromium independently of the live browser choice.

Each adapter checks domestic 12.5, international 45 and a required-field
correction for blank weight. The express example also checks 53 after
selecting express. All fourteen adapter assertions passed in a Linux
replay with hug wheel `f3e4405b` and studio `3eb31770`. The subsequent
live tests used Qt offscreen and Chromium. Fixture execution is a separate
trusted test step. Opening the editor does not execute the fixture.
