# Opening a public native page

The first public page now uses the same
opening dialog (`7d29a570:python/hug/_desktop_open.py`) as
protected pages (`7d29a570:python/hug/_desktop_guard.py`). Qt can respond while
the factory prepares its first layout. The dialog stays hidden for
120 ms to avoid a flash on quick launches. Cancel, Escape, window close
and Ctrl+C discard the pending result. Lifespan cleanup waits for the
running callback, including when the application requests an early exit.

## Rehearsal

On Linux, CPython 3.15.2 and Qt 6.11.2 offscreen, launch a temporary
`@hug.page("/review")` with `hug ui --native --page /review app.py`.
In its factory, record a monotonic timestamp, sleep for 750 ms, then
return a heading. A 10 ms Qt timer records the first visible modal,
the disabled Cancel button and any visible application window. Send
SIGINT to the child 200 ms after observing factory entry. Record cleanup
in the application's lifespan. Three fresh processes per wheel gave
these observations, relative to factory entry.

| Build | Waiting dialog | Cancellation visible | Application visible | Cleanup |
| --- | --- | --- | --- | --- |
| Before | Never observed | Never observed | 762–763 ms | 763–764 ms |
| Shared opening | 131–138 ms | 314–323 ms | Never observed | 751–752 ms |

The before wheel SHA-256 was
`906714e5b040b23720854271581c7eb88f58be48de3ee560ab7270e78c382a42`.
The updated wheel SHA-256 was
`eb4f1d62accf301b8a78409b0ddb0a619de5cc3a584b32af0d935a1ba5a7e84c`.

The [installed regression](../tests/test_desktop_open.py) uses an event
barrier instead of timing assertions. A Qt callback releases the factory
or provider after observing the wait or cancellation. The test also
checks public validation diagnostics, generic permission denial and
cleanup ordering. Stop checks (`7d29a570:tests/test_desktop_stop.py`) send a
real process signal to idle, prompting and writing applications.
Board checks (`7d29a570:tests/test_desktop_coexistence.py`) also passed with a
local Chromium session and a separate native process sharing SQLite.

With the native wheel installed, repeat the opening and stop checks
from the repository root.

```sh
python -IB -m unittest discover -s tests -p test_desktop_open.py -v
python -IB -m unittest discover -s tests -p test_desktop_stop.py -v
```

## Limits

Cancellation does not interrupt Python code, force a blocked call to
return or roll back effects. Keep page factories free of writes. The
factory runs in a worker thread. Open thread-bound resources where they
are used. Keep widget creation on Qt's thread. The rehearsal covers
waiting during first-page preparation, excluding imports, lifespan
startup and widget rendering. CPU-bound code holding the GIL can still
delay Qt callbacks. This run does not measure other desktop platforms.
