# Composing terminal applications

Install the core wheel in an environment with Python and curses. Run
these commands from each indicated example directory. Use a trusted copy.
The terminal host opens no server and has no graphical or SDK dependency.

| Experience | Command | Interaction |
| --- | --- | --- |
| `examples/composed_calculator` | `hug tui --page / app.py` | Try `12+3=`, `c8/0=`, Escape, F9, and a pointer click. Use `--page /modern` for the second route. |
| `examples/household_dial` | `hug tui --page / app.py` | Tab to Read, Enter, then Home and Enter to finish. |
| `examples/household_clock` | `hug tui app.py` | Use the [journal walkthrough](terminal.md#household-clock) on a fresh SQLite file. |
| `examples/terminal_lab` | `hug tui --page / app.py` | Inspect local one-minute load and press f to filter the sample log. |
| Same directory | `hug tui --page /files app.py` | Browse fictional files. Press j, then Enter to select a file. |
| Same directory | `hug tui --page /review app.py` | Press a or r to decide a synthetic patch. Neither choice writes a file. |
| Same directory | `hug tui commands.py` | Fill Km, apply, then explicitly submit Distance. Compare `hug run commands.py distance 10`. |
| Same directory | `hug tui --page /mix app.py` | Adjust with + and -, click the scale or press m to mute. |

For the four lab pages install the small field-meter wheel from
`examples/terminal_lab/wheel` alongside Hug. The commands file needs only
core. To reuse the control in a separate application, build from a copy
with `python -m build`, inspect both archives and install the wheel.
No package scan or extension discovery activates a painter.

## From a function to a page

See [Composing a Hug window](ui-composition.md) for a complete score
counter. Leave its state, operations and view unchanged. Run
`hug tui --page / app.py` or embed the same view in a foreign host.

```python
from hug import tui, ui
from hug.terminal_interop import rich_frame
from rich.console import Console

view = tui.View(ui.session(score))
try:
    view.key("1")
    Console().print(rich_frame(view, 80, 24))
finally:
    view.close()
```

For terminal-specific presentation import `tui` and place the following
decorator **above** the existing `@ui.page(...)` decorator. The route still
uses the same state factory. Terminal overrides can also live in a shell
by passing the options to `tui.View(session, options)`.

```python
base = tui.Options(title="Score", compact=True, vim=True)
local = base.with_changes(keys={"+": "point"}, border=False)
# @tui.configure(local)
# @ui.page("/", state=Score)
# def score(model): ...
```

Omit a field to inherit it from the base. To reset a layer, select
`base` again. To clear a map use an empty dictionary. Each map replaces
that entire field. `columns={"panes": 1}` stacks the children of a keyed
row, column or grid. `results={"total": str.upper}` formats the visible
text of a keyed display. Presentation callbacks run on redraw and must
be pure. They have no access to bindings through this API. Keep
authorization and business validation in the application.

Use `hug.terminal_tools` to compose panel headings, split panes, trees,
unified diffs, status lines, text rows and sparklines. The lab uses these
ordinary nodes and a local, disposable load sampler. The sample log is
bounded to 60 observations. A redraw never invokes a button action.
Existing forms, protected pages, tables, search, confirmations, correction
drafts and opaque paging use the [page host](terminal.md).

A `hug.form(...)` or `ui.checkbox(...)` inside a component view uses the
same version 2 contract as the graphical clients. Enter edits a field,
Enter or Tab keeps it, Escape restores the previous value. Printable keys
and paste belong to the open editor, so shortcuts cannot fire. Drafts stay
in the terminal until you activate the form button. A correction keeps the
draft and moves to the field. A destructive form asks separately, with
Cancel selected first. A click on the approval selects it and a second
click confirms. Choices open a filterable list. A denied or closed
session clears its drafts from the screen. Try the family board with
`hug tui --page / app.py`.

## Input and layout

The host uses terminal cells and semantic alignment, flex and weight.
It ignores graphical pixel sizes, corner radius and RGB fills. Rows and
grids wrap to fewer columns on narrow screens. Use Tab or Shift+Tab,
arrows, Home, End, Page Up and Page Down. F1 or Ctrl+P opens a fuzzy
jump list. Typing filters it, Enter moves focus, Escape cancels.
Clicking a button activates it. Enter and Space operate a button selected by navigation or click.
After typing calculator digits, Enter and = both evaluate. The focused painter sees a
key before page shortcuts. Explicit mappings and portable shortcuts win
over optional Vim movement. An unclaimed q or Escape returns to the host.
Use `NO_COLOR=1`, `HUG_HIGH_CONTRAST=1` or `HUG_ASCII=1` for reduced
presentation. ASCII substitution applies to component frames.

In a form editor, F4 inserts a line break and Up or Down moves between
lines. The editor shows breaks as a return mark in a scrolling line.
Bracketed paste preserves tabs and line breaks in ordinary fields.
Masked prompts accept printable text only. Oversized or unsafe paste is
rejected. Newlines in paste never submit. An incomplete paste waits for
its end marker or interrupt. Terminals without bracketed
paste cannot distinguish typed and pasted commands. No automatic
clipboard read, file access or credential persistence is added.

## Hosts, state and trust

One host owns input, resize, suspend, drawing and restoration. For Textual
install Textual 6.11.0 and Rich 14.2.0 and run `python shell.py` from the
lab. Yield `textual_view(ui.session(score))` inside an existing App.
The adapter disposes the session on unmount, passes unhandled keys to
the parent and allows Tab to leave at the ends. Never run curses inside
a Textual widget. For other shells, render `view.frame(cols, rows)` after
input or resize and at `view.interval` seconds when present. Each span
has x, y, text and tone. Apply spans in order. Forward zero-based clicks
with `view.click(x, y)` and send named keys with `view.key(name,
embedded=True)`. True consumes, None bubbles, False requests exit.
Close the view in a finally block. Use one serialized input loop.

The terminal opens one public [component session](ui-composition.md#base-contract)
per view. It sends a change against the observed revision and session,
checks each reply and never retries a write. No event is queued against
a new binding. Clock ticks, layout, focus and palette movement are local.
A denial discards the tree. Unknown outcomes require verification before
reopening. Public components have no login grant. Keep credentials and
private fields out of every label, key, payload and prop. Use the existing
guarded page host for identity, expiry and reauthorization.

A custom control declares `Extension` with a tui target, scalar schema,
public fallback and optional change schema. An application must also
supply the trusted factory in `Options(widgets={"field.meter": Meter})`.
Both are required. Missing capability displays fallback text. A factory
constructs one `tui.Widget` per live key and extension name. Implement
`measure(width, props)`, `paint(canvas, props, focused, now)`,
`key(key, props)` and `close()`. Set `interval` to seconds or None.
Use `canvas.write(x, y, text, tone)` and `canvas.target(x, y, width, key)`.
Return a change dictionary for an action or None to pass a key through.
Only the public values are supplied. The session validates changes again.
The canvas clips text and neutralizes terminal control characters. Python
painters run with application privileges and are never a sandbox.
Studio shows synthetic control types without constructing painters or
calling the application. See the [acceptance record](terminal-acceptance.md).
