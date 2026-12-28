# Proof a postcard order

Use a disposable environment with Hug's app and MCP extras, Python curses,
Pillow and idna. Allow loopback for the Flutter web session. Work in this
directory. Review the Python, adjacent stub and fixtures first. These
fictional orders need no files, network lookups or printer.

```sh
hug inspect cards.py:proof --json
hug test cards.py:proof --interfaces --plan
hug test cards.py:proof --interfaces --json
```

The plan runs no application code. The last command calls the function
seven times in separate processes. Each call creates a fresh RGB strip,
writes three colors, reverses it for printing and converts it to grayscale.
The public receipt pairs each color with the pixel read from the converted
image. Look for blue at level 29 on the left and red at 76 on the right.
The [named fixture](cards.proof.hug.json) checks the size, order and
levels. Its expectation is independent of the conversion code.

To try a regression in a disposable copy, change `FLIP_LEFT_RIGHT` to
`FLIP_TOP_BOTTOM` in [cards.py](cards.py). A vertical flip leaves this
single row unchanged. Run the suite again and expect seven failures.
Restore the original line and expect seven passes. No live image crosses
an interface or survives a check.

## Try the other functions

| Target | What the example checks |
| --- | --- |
| `cards.py:sheets` | Thirteen copies need two sheets. |
| `cards.py:address` | idna encodes the imprint domain into bytes. The app decodes them as ASCII. |
| `cards.py:postmark` | The date constructor accepts leap day and its `isoformat()` method returns `2028-02-29`. |
| `file.py:quote` | The [adjacent stub](file.pyi) supplies a number and a checkbox for the overseas rate. |

Each scalar fixture names an existing return assertion. Compare a reviewed
fixture with the selection of all public return assertions on one function.

```sh
hug inspect file.py:quote --json --examples
hug test file.py:quote --interfaces --plan
hug test file.py:quote --interfaces
hug test file.py:quote --interfaces --examples all --plan
hug test file.py:quote --interfaces --examples all --json
```

The two execution commands each make seven calls. Substitute any target
in the table. To inspect the starting point for the two library wrappers,
try `hug adapt idna.encode --required-only --bytes ascii --preview` and
`hug adapt datetime.date.isoformat --construct --preview`. The shop uses
its own parameter names and examples.

## Limits

`--examples all` selects scalar return examples. It does not select the
inline list and nested result in the proof fixture. Use `--interfaces`
for that case. Repeated CLI options need at least one color. Nested input
objects and arbitrary Python instances are outside this fixture format.
The constructor and methods run inside ordinary functions. They have no
independent remote grants or persistent receiver sessions.

Python, CLI, TUI, Flutter, Flutter web, HTTP and MCP check the same public
answer. The terminal and Flutter checks use sessions. They give no evidence
about screen layout, keyboard use or accessibility. See the
[fixture guide](../../docs/fixtures.md) for evidence types, optional
rendered HTML checks and how to rerun one reviewed adapter.

## Check the rendered proof separately

Try `hug tui cards.py:proof`, `hug ui cards.py:proof` or
`hug web cards.py:proof`. Add three Colors entries and fill them with
`red`, `lime` and `blue` in order. In the terminal, choose **Use this list**
before selecting **Proof**. Press End to see the last swatch on a short
screen. In a graphical form, use **Add item to Colors** three times
before entering the values. Check the levels against the fixture.

From a source checkout on Linux, set `HUG` to the absolute path of the
installed executable. Use a Python environment with Playwright and
Chromium for the browser check. The native driver requires system Python
with AT-SPI, KWin Wayland and Spectacle. It starts a private display.
Both graphical checks save a screenshot to a new directory.
Add `--quote` and choose fresh output paths to check the stub-backed form.
The driver loads **Overseas** and selects **Quote** to get 45.0.
The browser also checks that loading the draft sends no submission.

```sh
python -IB flutter/check_postcards.py "$HUG" web-proof
/usr/bin/python3 -IB flutter/check_postcards.py --native "$HUG" native-proof
python -IB -m unittest discover -s tests -p test_tui_pty.py -k postcard
```

Use the installed Hug interpreter for the terminal test. It sends real
keys through a pseudo-terminal and checks the result after scrolling.
See [the regression drill](../../benchmarks/ecosystem/README.md#seven-adapter-regressions)
for separate per-adapter JSON reports.
