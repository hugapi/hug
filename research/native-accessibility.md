# Accessibility of native forms and pages

The [offscreen tests](../tests/test_desktop_accessibility.py) query Qt's
QAccessible interfaces after moving between controls with the keyboard.
They run the real [shipping function](../examples/shipping/file.py)
and [SQLite board](../examples/board/board.py) using the installed
worker, widgets and window. The tests drive the event loop directly,
observe announcement events as Hug sends them to Qt, and restore
the original accessibility setting on exit.

## Findings

In the first installed trial, keyboard submission could leave the
shipping window without a focused control. The required instruction
existed only on a separate label. Tab moved cell by cell through a
read-only table on the board. These observations used the wheel with
SHA-256 `2d250840e121dcb724e6202929c24603da3249d417b9e29eb93858f5492f9b4b`.

The next wheel, SHA-256
`2d55e739d82e9827498b01a612ed82f835f72064c799021f898a3a6eca7ac858`,
passed both checks five consecutive times on Linux x86-64, CPython
3.15.2, PySide6 and Qt 6.11.2.

| Interaction | Observed through Qt |
| --- | --- |
| Tab through shipping | Weight exposes editable text with a required description. International reports its checked state after Space. Calculate Shipping exposes a button. |
| Submit bad weight | Focus returns to Weight, the bad value remains editable, its description contains the numeric correction and the announcement asks to check the submission. |
| Correct to 10 and press Return | Focus moves to a read-only Result with value 45.0. Qt receives “Done.” Tab returns to Weight with the original required description. |
| Post on the board | Qt receives “Saved.” Text clears and takes focus. Email keeps the draft address. |
| Navigate the table | Recent Posts exposes Created and Text headers and 40 public cells for 20 rows. The email is absent from the cells. After Down, a single Tab reaches Older. Space displays the oldest post, removes the previous page from the tree and leaves focus on Refresh. |

The test enables QAccessible **before** inspecting cells. In a separate
probe, querying cells while accessibility was inactive, changing pages
and activating accessibility afterward returned blank names for cells
whose indices had been queried earlier. The actual widget item contained
the expected message. An isolated trial adding `clearContents()` before
row removal produced the same behavior. Enabling before paging or making
the first cell query after activation returned the correct text.
Keep the existing model update and test switching assistive technology
off and on during paging on each target platform.

## What still needs a person and a real desktop

1. Test a screen reader and a keyboard on each supported desktop. Check
   the order of the spoken correction and status, verbosity, silent
   refreshes, zoom, visible focus and scrolling. Sending an announcement
   to Qt cannot establish that it reached a user.
2. Check heading navigation. Styled headings currently expose static
   text. Check required controls with custom hints too. The hint takes
   the description slot and the required marker stays in the caption.
3. Verify that a previously focused row remains understandable after
   refresh and that revoked content is removed from the platform reader.
   These two tests cover public pages only.

[HOPE 326](https://github.com/hugapi/HOPE/blob/f488691924e21f4afa7265550ded2b1d96ee46e2/all/HOPE-326--Native-and-Web-Interfaces.md)
requires platform evidence. This run covers Qt 6 through PySide6.
The desktop adapter requires Qt 6.8 or later within the 6.x series.
Qt 5 and alternative bindings were outside this trial.

## Repeat

With the candidate and native extra installed, run from the repository
root. Both tests should execute. A base-only installation skips them.

```sh
python -IB -m unittest discover -s tests -p test_desktop_accessibility.py -v
```
