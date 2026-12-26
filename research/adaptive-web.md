# A reviewed browser launch in 10,000 Python modules

The [driver](adaptive-web.py) extends the [discovery benchmark](../benchmarks/adaptive_discovery.md)
through a real browser launch. It checks which application code ran, whether
a settings change invalidated review, and what happened to two drafts.
It makes no timing claims.

The installed wheel from `a6d4cb4c` passed in headless Chromium 161.0.8219.4,
Firefox 162.0.1 and WPE WebKit 27.2 on Linux x86-64 with CPython 3.12.16
and Playwright 1.66.1. Wheel SHA-256 was
`253a24f5a5cd0a0ba1da69d2356d3f4747a7c786d6f73b099a37a680505d7cb5`.

## Repeat

Activate an isolated environment with the trusted wheel and Playwright
installed, with the three browsers available. From the checkout, set
`WHEEL` to that wheel's path and run

```sh
for engine in chromium firefox webkit; do
    HUG_BROWSER="$engine" python -IB research/adaptive-web.py "$WHEEL" || exit 1
done
```

The driver compares the CLI on PATH with the wheel, builds a fresh temporary
tree per engine and runs `hug web --no-open .` on loopback. The benchmark's
package initializer is emptied to prevent its deliberate re-export from
loading another leaf. One leaf logs imports and calls. The other 9,999
retain their import markers.

1. At 320 CSS pixels wide, searching the project for `add` returned two
   qualified results. Selecting `tools.g001.m00.add` showed its signature.
2. Renaming the Rates group to Quotes in `hug.layout.toml` before trusting
   the module produced HTTP 409. No leaf import marker existed.
3. Following **Review the module** and trusting again opened three forms
   with the new group name. The fourth function remained hidden. Visibility
   affects layout only and grants no authority.
4. Entering `12` in Add, calculating shipping for `10` and editing a
   Preview draft retained `12`. Completing Add with `8` produced `20`.
   Returning to Quotes still showed weight `10` and result `12.5`. Preview
   retained the unsent draft. The complete event log was `import shipping add`.
   Neither Preview nor the hidden handler ran.

This checks enhanced form switching in one tab. A fresh review checks the
selected files again. It does not lock the project or pin arbitrary Python
imports. The driver automates controls and does not measure unaided use.
