# Rehearse navigation in a native application

With a trusted checkout and the [native extra](../docs/installation.md#add-just-the-features-you-use)
installed, run the [shipping site](../examples/shipping/app.py).

```sh
cd examples/shipping
hug ui --native app.py
```

Enter 10 for Weight. Use Tab or Shift+Tab to reach Packing guide and press
Space. Read the instructions and choose Back. Weight should still be 10.
Leave International unchecked and submit for a result of 12.5.

The navigator (`7d29a570:python/hug/_desktop_navigation.py`) starts at `/`. A
`hug.site` menu and inline `hug.link` buttons open only exact, registered,
public component pages in the selected application. Hug captures the menu and
registrations before startup hooks initialize resources. Link resolution
never starts a browser, imports a target or supplies identity. Guarded destinations,
templates and parameterized routes are unavailable here. Use the web
interface for those journeys. The separate native sign-in flow can open a
protected root page.

Each page is constructed on first visit. Returning reuses the widgets,
including drafts, applied filters and paging position. Plain display text
also stays as first rendered. Use a table reader for changing data. Back
remembers up to 100 transitions in this window. Closing the window ends
this history and discards unsaved inputs. Completed writes still stand.

Navigation waits for a submitted form's outcome. The window also refuses
a normal close during a pending write. Leaving a page stops its timers and
clears its table rows. A reader already running may finish. Its old rows
are discarded, and queued refreshes wait until the page becomes visible.
A denied table still requires a deliberate Refresh.

## Reproduce the checks

From the checkout with the wheel and PySide6 installed, run

```sh
python -IB -m unittest discover -s tests -p test_desktop_navigation.py -v
```

On Linux CPython 3.15 and PySide6 6.11.2, the offscreen tests (`7d29a570:tests/test_desktop_navigation.py`)
covered the shipping draft and result, one-way links, lazy construction,
a failed destination, blocked targets, pending writes and delayed reads.
One installed CLI fixture replaces the entire menu and root registration
during startup. The window still showed the validated root and followed
its original Guide link, then ran shutdown cleanup. A separate CLI run used Qt key events for the shipping sequence
above. The packing guide used a native serif heading and system body text.
These checks do not measure screen-reader output, physical keyboard
behavior or rendering on other platforms.
