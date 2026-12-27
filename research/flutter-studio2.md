# Second installed Flutter studio trial

On 26 December 2026 the [first Linux trial](flutter-pair.md) changed
only the installed studio wheel. The new f7252d7f build was 31,100,839
bytes with SHA-256
`b3ae0fddc47bb0a78b47dd46f941747abc71d26f59461d24eb6270dc1e8d3b81`.
Core cf183297 and the Flutter app wheel stayed fixed. Offline installation
and `pip check` passed without Qt bindings. Trials used fresh scratch
projects, private KWin Wayland sessions and Chromium 161.0.8219.4 with
loopback only. No owner slots changed.

## From an empty directory

In both `hug design .` and `hug design --web --no-open .`, New function
created a reviewed `shout` stub with one keyword-only `words: str` in
`actions.py`. In the browser, Save stayed disabled until approval.
After replacing the placeholder with `return words.upper()` and adding
import and call markers, Refresh from disk and a reviewed caption change
to Uppercase wrote `actions.hug.toml`. Neither preview imported the source.
Closing studio and submitting hello independently in `hug ui .` and
`hug web --no-open .` returned HELLO. In Chromium a conflicting disk
change blocked the reviewed undo, and the greeting case preserved 007.

## Managed launches

Both studio hosts started and stopped both targets. Browser studio's
canceled launch left the import marker absent. Its approved browser app
returned HELLO. Desktop studio saved Parcel weight and launched a browser
app that returned 12.5 for 10 with one recorded call. Both managed desktop
processes imported the source and remained running until stopped without
calling the handler. The desktop submission checks used standalone launches.
Changing the calculation after Run review in browser studio blocked launch
before import with “Reopen the saved target and review the local run again.”

The two-function resize and independent JavaScript-disabled HTML trials
passed again in Chromium. The private desktop also passed the independent
shipping and sum trial. Firefox and WebKit were not repeated for this wheel.
The native accessibility tree exposed three unnamed toolbar buttons before
Review changes. Refresh worked by toolbar position. Chromium exposed button
names. No spoken-output test was performed.

## Repeatable native installation check

A second clean venv used core 60c42d84 (wheel SHA-256
`7104fcd68373e03c72dcd7f1367ffd6e6aa8a486338e1ae0fce82d4ca422d6d7`)
with the same f7252d7f studio and Flutter app wheels. Run from the checkout
using the system Python with GI, AT-SPI and KWin installed.

```bash
/usr/bin/python3 -IB flutter/check_native_pair.py "$trial/bin/hug"
```

Two isolated runs passed, including one after the driver refactor.
The script selects Flutter in its private desktop session. Native studio
saved a reviewed label without importing or changing Python. The native
app reopened the label and submitted 10 once for 12.5. This check uses
process cleanup after each launch and does not assert graceful shutdown.
