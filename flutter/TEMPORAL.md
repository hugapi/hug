# Clock controls on narrow screens

An optional clock starts with **Set Finished** when the field is named
`finished`. Turn it on to type or pick a date and time. Turn it off to send
`None`. Turning it back on before saving restores the draft. On a narrow form
the single-line editor can scroll the year or fractional seconds out of view.
A wrapping readback underneath keeps the full value visible. The editor remains
the only accessible value. The readback makes no assumptions about time zones
or validity. See [local input rules](../docs/temporal.md).

## Replay with an installed app

From the checkout, use an app-only virtual environment containing matching hug
and Flutter packages. Run the desktop driver with the system Python and Linux
KWin / AT-SPI dependencies, and the browser driver with Playwright installed.

```sh
python3 -IB flutter/test_temporal_live.py --venv "$APP_ENV" --native
"$PLAYWRIGHT_PYTHON" -IB flutter/test_temporal_live.py --venv "$APP_ENV" --chromium "$CHROMIUM"
```

Each run creates a temporary local appointment form with enlarged text (140%).
The runner checks a leap day, an unchanged time with milliseconds, cancelling a
two-stage datetime edit and a duration edit, and restoring an earlier finish
after toggling. The earlier finish fails before a write. After correction,
applying one hour to a duration of 65 seconds gives 3665 seconds and one write.
The selected 01:15:04.250 wall reading survives on both clients. Only the
handler resolves the later Los Angeles occurrence to 09:15:04.250 UTC.

Verified with the 6f0afc12 core and a scratch install of the rebuilt release
clients. Chromium at 320 CSS pixels in Pacific/Kiritimati exercised Escape and
Tab/Enter. Isolated Linux KWin in Pacific/Honolulu used AT-SPI actions for
Cancel and Apply. Physical phone keyboards and screen readers remain untested.
