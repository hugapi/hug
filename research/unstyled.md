# Keyboard checks without author styles and at CSS zoom

The [shipping site check](../browser_tests/test_accessibility.py) already
removes styles after native navigation. The [standalone form](../browser_tests/test_shipping.py)
also has a narrow, enlarged-font check. The [board](../browser_tests/test_board.py)
and [tracker](../browser_tests/test_tracker.py) exercise live updates and loss
of access with styles enabled.

[These additional journeys](../browser_tests/test_unstyled.py) use a 640 × 800
viewport in two separate modes. One disables every author stylesheet after
navigation. The other sets CSS `zoom: 2` on the root, verifies the computed
value and checks for horizontal page overflow. CSS zoom leaves viewport
media queries alone. It cannot establish behavior under true browser
zoom. Disabling styles after load checks the interaction, not first paint.

| Journey | Result in both modes |
| --- | --- |
| Standalone shipping, scripts disabled | Tab through the empty weight and check International. Follow the required message by tabbing past its link. Type 10 and submit. The result is 45.0. |
| Board, two contexts | A native writer keeps Email and returns to an empty Text field. An enhanced reader sees the posted message after advancing the browser clock by 31 seconds. Typing into the middle of the unfinished draft continues at the same caret. The reader receives no author address. |
| Tracker, enhanced | Remove credentials before a second submit. The 403 moves focus to the notice, removes the earlier row and leaves the draft editable. Return with Shift+Tab. At CSS zoom, Arrow Right scrolls the focused rows region without moving the page horizontally. |

## The missing native refusal

On the earlier build, removing tracker credentials before native submission
returned HTTP 403 with a zero-byte body in all three engines. Without
JavaScript the user had no recovery instructions. The new fourth case
uses disabled styles and scripts. It checks **Access required**, then
restores access and activates **Open this page again** with Enter. The
browser issues one GET and no second POST. No issue is created in this
provider-denial case.

The [installed HTTP tests](../tests/test_page_denial.py) also exercise a
writer that records a change before raising `PermissionError`. A reader
can deny access too. The same document appears in each case, without
claiming the write did or did not happen. It contains no submitted text,
account, application heading, concrete path, query, cookie or token.
The empty link destination uses the browser's current URL.

This response is specific to application permission refusals on composed
pages with a plain `text/html` first in `Accept`. Programmatic requests
without that preference and form or table fragments keep their prior
empty refusals. Origin and invalid-session checks stay separate.

## Reproduce

Linux x86-64, CPython 3.12, development wheel SHA-256
`919571307db065e556e44607b6b079a1e7f09fd7f223c2e0301913cec13eeca1`.
Four tests passed per engine, including seven scenarios per engine.
The installed tests below passed 38 cases. Use the
[browser setup](../browser_tests/README.md) in the wheel environment.

```sh
set -e
for engine in chromium firefox webkit; do
    HUG_BROWSER="$engine" python -IB -m unittest discover -s browser_tests -p test_unstyled.py
done
for suite in page_denial page_paths form_identity form_sections issues resource_partial table_sections; do
    python -IB -m unittest discover -s tests -p "test_$suite.py"
done
```

The remaining [manual checks](../docs/accessibility.md) include real
browser zoom at 200%, styles disabled from the first paint, and listening
with a screen reader. No human or speech results are inferred here.
