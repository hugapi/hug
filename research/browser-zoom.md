# Keyboard use at 200% browser zoom

The [opt-in Chromium test](../browser_tests/test_browser_zoom.py) uses the
browser's [tab zoom API](https://developer.chrome.com/docs/extensions/reference/api/tabs#method-setZoom)
in a temporary extension. Each test starts full Chromium headlessly with
a fresh profile, a 640 × 860 window and no Playwright viewport override.
The extension requests no permissions. The test sets the active tab's zoom
after opening the local page. Chromium reports a change from 1 to 2.
The test also requires the inner width to change from 640 to 320 CSS
pixels, the device pixel ratio to double and the visual viewport scale
to stay at 1. No CSS or display scale is changed by the test.

## Run locally

Use an activated environment with the trusted Hug wheel on PATH and
Playwright 1.66.1 installed. The test needs
[full Playwright Chromium with extension support](https://playwright.dev/python/docs/chrome-extensions).
The default CI headless shell alone cannot run it. To use an existing
full Playwright Chromium binary, set `HUG_ZOOM_CHROMIUM` to its absolute
path. Otherwise install the matching browser with
`python -m playwright install chromium`. The test itself uses loopback
applications, disposable form inputs and temporary files.

```sh
HUG_BROWSER_ZOOM=1 python -IB -m unittest discover -s browser_tests -p test_browser_zoom.py -v
```

## Observed on Linux x86-64

Three tests passed with CPython 3.12.16, Playwright 1.66.1 and the local
full Chromium 141.0.7390.37 executable (Playwright build 1194, selected
explicitly). The installed [protocol 25 wheel](interruptions.md#protocol-25-replay)
came from `c36c5871`. Its SHA-256 was
`04df2dd4abf6f52b911f4b22c7c1095388c0092145f3e4e4e122e03d069b1f33`.
An initial probe measured 640 × 773 CSS pixels before zoom and 320 × 386
afterward. The tests check width independently of browser chrome height.

- With scripts enabled and disabled, submitting an empty weight focused
  the error summary. Tab and Enter on the correction link returned focus
  to Weight. Entering 10 and submitting cleared the error and brought
  the 12.5 quote into view.
- On the unmodified board, keyboard submission updated the table, retained
  the email privately and returned focus to the empty message field. After
  typing a new draft, Tab reached the submit button, scrollable rows and
  Refresh. Enter refreshed just the table, announced completion and kept
  focus on Refresh. The draft survived. There was one POST in total.
- None of the checked states required horizontal scrolling of the document.
  The table can scroll inside its own focusable region.

These checks cover one Linux Chromium build. Other browser engines,
operating system magnification, actual speech output and human interaction
remain separate checks. The opt-in switch is required. A skipped run
provides no zoom evidence.
