# Launch to a keyboard-operated quote

This [HOPE 315](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-315--Performance.md)
experiment measures when a real browser can display and use the
[shipping example](../examples/shipping/file.py). It uses the installed
release wheel and the same fresh-process harness as [startup.py](startup.py).

## Reproduce the run

Activate a clean environment containing the release wheel under test.
From the repository root, install the browser tools once and run the script.

```sh
python -m pip install --only-binary=":all:" playwright==1.56.0
python -m playwright install --only-shell chromium
python -I -B benchmarks/keyboard.py --samples 100 > keyboard.json
```

After setup the run uses loopback only. Set `--samples 2` for a smoke test.
The report marks runs below 100 launches as smoke tests. Their percentile
fields are useful for checking the output format only.

## What the clock includes

One headless Chromium process stays open. Each sample gets a fresh browser
context and blank page at 1024 × 900 CSS pixels with JavaScript disabled.
The harness copies the unmodified example to a temporary directory once.
Browser startup, context setup, file preparation and cleanup are outside
the measured interval. Filesystem caches stay warm.

All four numbers are **cumulative milliseconds from the same launch**.
The Python harness reads a monotonic clock immediately before starting
`hug ui --no-open calculate_shipping`. This includes process creation,
discovery, worker startup and waiting for the loopback URL.

| JSON field | Stop condition |
| --- | --- |
| `first_visible` | Chromium loaded a 200 response. The styled form has grid layout, lies entirely in the viewport and has a visible Calculate Shipping button. |
| `first_tab` | One Tab put keyboard focus on the Weight numeric input. |
| `first_input` | Typing `10` through the keyboard produced that value in Weight. |
| `first_result` | Tab reached the initially unchecked International box, Space checked it, Tab reached Calculate Shipping and Enter submitted the form. The browser received a 200 POST response and the full result `45.0` is in view. |

Playwright sends real keyboard events with no simulated thinking time.
Chromium submits the generated form with its session cookie and hidden
CSRF token. An unexpected response, failed focus or correctness check,
or timeout aborts the run. The harness does not retry failed launches.

The measurements include automation, layout and assertion overhead.
Visibility is the first successful browser check. It cannot establish the
instant a physical display painted a pixel. Report these numbers separately
from [HTTP timings](http.md) and human usability exercises.

## Keep the evidence

The JSON contains every launch in order, including the first, plus
nearest-rank p50, p95 and p99 for each stop condition. It records Python,
Hug, Playwright, Chromium, platform and viewport. Archive the command,
revision, release wheel digest, hardware, resource limits and machine load
alongside the raw report. Repeat under controlled conditions before drawing
performance conclusions.
