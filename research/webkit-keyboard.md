# WebKit keyboard check with scripts disabled

In headless Linux WPE WebKit 27.2, pressing Enter on the shipping form’s
error link still focuses Weight without accepting the next keystrokes.
On the real HTTP 400 response, Tab to the link and **Tab again** to edit
the empty field. With JavaScript enabled, Enter on the link followed by
typing works. Keep the direct field link and the existing focus helper.
The [earlier investigation](webkit-fragments.md) covers editing existing
drafts and why the summary keeps autofocus.

## What the regression checks

[WebKitFragmentTests](../browser_tests/test_shipping.py) types `12` after
Tab into an ordinary input, then compares direct link activation on two
fresh script-free pages. One has only `<a href="#a">Weight</a><input id="a">`.
The other is the installed shipping example after submitting an empty
weight. On WebKit both had a focused, empty input after typing. Chromium and Firefox
accepted both digits on both pages. In each case the
link received focus before Enter.

The expected failure covers **only** the final assertion that the value
should be `12`. Previously, a blocked WebKit startup also counted as the
known failure. The checks now treat setup errors, missing focus, partial
input and disagreement between Hug and the minimal page as ordinary test
failures. A deliberately blocked local launch produced an error. If typing
begins to work, review the selection workarounds before removing the probe.

## Additional observations

On separate minimal pages, changing the label placement, adding
`tabindex="0"`, adding a `:target` outline, changing CSS text selection
or scrolling to a distant input didn't restore typing. Neither did a
400 ms pause, individual digit key presses, Home, End or Right Arrow.
The input retained its original value when it started with `2`. A text
area behaved the same way. Ctrl+A before typing accepted input but
selects the whole draft. Tab into the field worked without a selection
shortcut. These observations establish no browser implementation cause.
They do not cover Safari, physical devices or screen readers.

## Repeat

Install a trusted wheel with Playwright and its browsers in an isolated
environment. Put that environment’s scripts directory first on PATH.
From the source checkout run

```sh
for engine in webkit firefox chromium; do
    export HUG_BROWSER="$engine"
    python -IB -m unittest discover -s browser_tests -p test_shipping.py -v
    python -IB -m unittest discover -s browser_tests -p test_error_recovery.py -v
done
```

Tested on Linux x86-64 with CPython 3.12.16, Playwright 1.66.1 and
Hug 3.0.0a2 wheel SHA-256
`4586753e774bc509c44bba8c4f4618de34f68023c49be856860310b76a41cc32`.

The ten other shipping and composed recovery checks passed on each engine.
The final direct-typing probe passed on Chromium and Firefox and produced
one expected failure on WebKit. No engine skips the probe.
