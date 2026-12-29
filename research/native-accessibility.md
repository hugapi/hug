# Accessibility of native forms and pages

The offscreen tests (`7d29a570:tests/test_desktop_accessibility.py`) query Qt's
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

## Window size and keyboard focus

Reviewing shipping, the library and the board revealed a large gap
between the shipping result heading and its value. In the standalone
shipping form at 580 × 800, pressing Return moved Weight from y425 to
y102 and Calculate Shipping from y613 to y173. The answer started at
y723. At 320 × 190 the first answer had keyboard focus below the
visible window. The earlier wheel had SHA-256
`9ff380a4bd4bd43278b26eec0ca937e8f022bfa00914094f40df876d1bcb0aa6`.

The native form (`7d29a570:python/hug/_desktop.py`) now keeps inputs and results
together at the top. When a submission moves focus, the application
window scrolls to that control once layout settles, provided the user
has kept focus there. On wheel SHA-256
`bb1c4b9ea275c6e19fcb67b5edb9473a6cb8cbde688b6be5d702685ad44747c7`,
Weight and Calculate Shipping stayed at y102 and y173. The answer
started at y267. These coordinates are observations with the offscreen
Qt style. The test uses relative spacing and the current font.

At 320 × 190 the tests check that the first answer's text cursor is
visible, Tab brings Weight back into view, invalid weight returns to
a visible input, and a successful board post returns to the cleared
Text field in view. All four tests passed five consecutive times on
Linux x86-64, CPython 3.15.2 and PySide6 6.11.2. These checks resize
the window before submission. They do not establish that shrinking a
window after submission keeps an already focused answer in view.

## Long choices, nested fields and text size

A list of 200 delivery options in a 320 × 240 window forced 128 pixels
of horizontal scrolling on the entire form. Qt now sizes the selection
control independently of the widest option. The same form fits with
zero horizontal scrolling. End selects the final option. Qt exposes
its complete value even if the closed control clips the visible text.
An invalid parcel quantity returns focus to Parcel / Quantity without
calling the handler. Correction restores both “Required.” and the
author’s hint in the accessible description. A separate test scrolls
a 2,000-row answer with End, then replaces it with a short answer and
checks that the first line is visible.

With the same dataclass and options served on loopback, a Chromium
keyboard trial at 320 × 240 also fit without horizontal scrolling.
Tab reached quantity, address and service in order. End selected dock
199 and submitting returned that value. The browser loaded the result
above the form, while the desktop moved focus to the read-only answer.

The six Qt tests passed on Linux CPython 3.15.2 with PySide6 6.11.2
and wheel SHA-256
`e8bedbe8a96c2372937b0e6a0e6fcfdc8e97f747d6539b7fab202998197dd6c6`.
Separate processes used `QT_SCALE_FACTOR` values 1, 1.5 and 2. The default
font stayed 17 logical pixels high throughout. Setting the application
font to 13, 16 and 20 points in separate processes produced heights
of 23, 28 and 37 logical pixels. All six checks passed at each size.

## Reading the selected option

A 70-character delivery filter on a 320-pixel window originally added
185 pixels of horizontal scrolling in the table preview. The bounded
form control avoided this but clipped the selected suffix. F4 opened
the native popup, which could still hide middle characters at a
400-pixel logical screen width.

Forms (`7d29a570:python/hug/_desktop.py`) and
table filters (`7d29a570:python/hug/_desktop_page.py`) now use the same native
combo box. Qt lays out the selected caption as plain text, wrapping at
words and splitting a single word if necessary. The style draws the
control, including its focus state and colors. The option, submitted
value and accessibility value stay unchanged. Short choices keep the
usual native height. Wrapping applies only to the selected caption.

The caption uses up to four lines, shortening the middle of the last
line if needed. Nonprintable strings and strings longer than 1,024
characters use Qt’s ordinary single-line display. For such choices a
sighted keyboard user may still be unable to distinguish options
visually. Prefer short, distinctive names.

On Linux with wheel SHA-256
`f814f42d42ba6ee1b69aa1aed1dfc8d9efe0968ea73ecc442d68a887295cba7e`,
the 70-character filter fit at 320 pixels, in three lines with zero
horizontal scrolling. Keyboard checks (`7d29a570:tests/test_desktop_page.py`)
moved between West and East, back to All and then East again. Focus
and a yellow-on-black application palette stayed intact. Only Apply
caused a second read. Disabled preview checks (`7d29a570:tests/test_desktop_theme.py`)
covered resizing from 320 to 1,000 and back, increasing the font,
literal markup, emoji, an unbroken token and the length limits. The
page and theme suites passed at 2× scale under both Fusion and Qt’s
Windows style on Linux. Actual Windows, macOS and OS high-contrast
mode still need verification.

## What still needs a person and a real desktop

1. Test a screen reader and a keyboard on each supported desktop. Check
   the order of the spoken correction and status, verbosity, silent
   refreshes, zoom, visible focus and scrolling. Sending an announcement
   to Qt cannot establish that it reached a user.
2. Check heading navigation. Styled headings currently expose static
   text. Verify announcements of required fields with custom hints,
   and how easily users distinguish long choices in the native popup.
3. Verify that a previously focused row remains understandable after
   refresh and that revoked content is removed from the platform reader.
   These tests cover public pages only.

[HOPE 326](https://github.com/hugapi/HOPE/blob/f488691924e21f4afa7265550ded2b1d96ee46e2/all/HOPE-326--Native-and-Web-Interfaces.md)
requires platform evidence. This run covers Qt 6 through PySide6.
The desktop adapter requires Qt 6.8 or later within the 6.x series.
Qt 5 and alternative bindings were outside this trial.

## Repeat

With the candidate and native extra installed, run from the repository
root. All six tests should execute. A base-only installation skips them.

```sh
python -IB -m unittest discover -s tests -p test_desktop_accessibility.py -v
```
