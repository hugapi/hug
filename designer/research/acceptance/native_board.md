# One saved board in two applications

The [installed exercise](native_board.py) uses the board example's supplied
Python writer and reader. Starting with only that module, the Qt editor
creates a page with a heading, description, form and table. Its review
shows the linked refresh and the lack of a provider. The exercise
requires acknowledgement before creating app.py.

The browser editor API then changes the form to clear and focus only
the message on success. It sets the table to one post per page without
polling. Each change first tries an unacknowledged save and checks the
original bytes. A new desktop session verifies the saved connection.
The original workspace has no SQLite database or import marker.

The runtime study uses a separate trusted copy. It removes the inspection
tripwire, seeds two posts through the CLI, and serves the exact generated
page with `hug ui --web --no-open app.py`. For the offscreen process only,
it appends the framework's [desktop observer](../../../tests/test_desktop_coexistence.py)
to a copy of the same source. The observer uses keyboard input and
temporary signal files to take turns with the [browser](native_board_web.py).

1. An invalid email focuses the web error summary. Its link focuses the
   email field. The unsent text survives.
2. The browser moves to the older post and prepares a draft. The desktop
   posts, checks its linked read, retains the email and focuses the
   cleared message. It pages back and starts a new draft.
3. The browser refreshes its older page without losing its place, returns
   to the newest page, sees the desktop post and submits its own draft.
4. The desktop refreshes its independent older page and returns to the
   newest post without losing its draft. Both views contain only Created
   and Text. Reloading and paging through the browser yields exactly the
   two new messages and both seeds, newest first.

On Linux, studio `c6d8ef01` and hug `906714e5` (development wheel SHA-256
prefixes, protocol 25) passed this exercise with Qt offscreen and each of
Chromium, Firefox and WebKit. All three also passed on the protocol 26
development pair `c3ba0815` and `a2cf83e9`.
This checks interleaved use. It does not
measure simultaneous transaction contention, human task time or a
deployed site. The browser editor changes use its API. Live browser
forms use actual keyboard interaction.

Run from designer with a matched installed pair in the active Qt Python
environment. Supply a separate Python with Playwright and installed engines.

```sh
export QT_QPA_PLATFORM=offscreen
export HUG_STUDIO_BROWSER_PYTHON=/path/to/browser/venv/bin/python
for engine in chromium firefox webkit
do
    GUIBUILDER_BROWSER="$engine" python -IB research/acceptance/native_board.py || exit 1
done
```
