# Rehearse a public board on desktop

With the [native extra](../docs/installation.md#add-just-the-features-you-use)
installed, copy [board.py](../examples/board/board.py) to a clean directory.
From there, run `hug ui --native board.py`. Opening the page runs trusted
Python. Saving persists a real post in the local SQLite database. Use
fictional addresses. Closing the window leaves the database in place.

Type `reader` in Email and two spaces in Text. Each field shows a
correction as you type. Submit, then complete the address with
`@example.org`. Only the email correction should clear. Replace the
spaces with a message and submit again. The address stays in its input,
Text clears and regains focus without an error, and the table shows
only Created and Text. Fill more than 20 rows and select Older. A save
from there refreshes that position. Choose Newest to see the latest post.

For `hug.Email()` and `hug.NonEmpty()`, the desktop form passes just
the edited field to the Rust binding plan in validation-only mode.
It uses that field’s correction and leaves other inputs alone. This
step runs synchronously, without calling a provider or action. The
actual submission checks the entire form again. The same behavior
applies when opening `hug ui create_post` on its own.

The [controller](../python/hug/_desktop_page.py) uses the shared page
description and a Rust form plan. Each table has its own cursor, choices
and optional timer. A choice stays a draft until Apply. Polling and linked
saves use the last applied choices. Applying a different choice resets
that table to its newest rows. If an earlier read finishes late, the
controller discards those rows and reads once with the current selection.
A denial clears the table, drops pending reads and stops polling. An
explicit Refresh can check access again. A reader failure never replays
a write.

## Reproduce the checks

Run from the checkout with the wheel installed and PySide6 available.
The optional Rust fixture generates the second public page using the same
authoring API as hug studio. Without it the generated-page test is skipped.

```sh
cargo build --locked -p hug-author --example author_fixture
HUG_AUTHOR_FIXTURE="$PWD/target/debug/examples/author_fixture" \
  QT_QPA_PLATFORM=offscreen \
  python -IB -m unittest discover -s tests -p test_desktop_page.py -v
```

On Linux CPython 3.15 with PySide6 6.11.2, the [offscreen checks](../tests/test_desktop_page.py)
covered the original 20-row page and an unmodified 10-row proposal with a
Publish message button. They exercised correction before a write, a save
from an older page, public columns, linked and independent reads, failure,
denial, explicit filters and delayed replies. The polling test shortens
the timer after checking the configured interval. Delayed response tests
control callback order. A separate CLI smoke check opened the example,
posted one message, displayed the saved row and closed the window.

The keyboard checks on Linux with Qt 6.11.2 and 6.12.1 also exercised
the stock board and the later change to a five-line editor and ten rows.
They checked visible corrections and Qt accessible descriptions before
submission, no post after invalid input, immediate correction during
editing and exactly one saved message. Entering a space after reset
showed the whitespace correction again. The browser comparison ran all
six [board tests](../browser_tests/test_board.py) in Chromium, including
the enhanced and script-free paths.

A desktop form marked `destructive=True` shows a visible warning. Invalid
fields never open the dialog. Once validation succeeds, the native
dialog quotes only the authored action label as plain text. The default
button cancels. Return on that button, Escape and closing the dialog kept
the draft without calling the handler or refreshing its linked history.
Tab to the action and press Space to commit. The test observed one write
and one linked refresh, including a second submission attempt while the
form was disabled. Confirmation does not grant access or guarantee that
an application can safely repeat a write.

Desktop tables need explicit columns. A table with `invalidate_on`
keeps the visible rows and pauses polling until the user refreshes.
Public navigation can open fixed component pages. Protected root pages
use [explicit sign-in](../docs/commands.md#use-a-desktop-window).
Use `hug dev` for resource-bound routes, HTML or images. This exercise does not cover a physical display, native
screen reader output, the editor UI or cross-platform packaging.
