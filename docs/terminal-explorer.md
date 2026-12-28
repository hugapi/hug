# Explore Python in a terminal

Run `hug tui stdlib` in a terminal with the Linux core wheel and Python
with curses. No display, browser, Flutter installation or server is needed.

1. Start typing **math.sq**. The list filters as you type. Press Enter
   to open **math.sqrt**. You can also search for **sqrt** or open
   **math** and type a name in its list of declarations.
2. Read the description and signature. Press Enter on **x**, type **144**
   and press Enter to apply. Press **r** or select **Run** to get **12.0**.
   Reviewed standard library operations run locally without a second prompt.
   Resizing, filtering and opening a match never run a call.
3. Press **Esc** or **b** on the form to return to the list. In lists,
   Backspace edits the filter, **Ctrl+U** or **Esc** clears it and **/**
   opens the filter editor. With the filter empty, Esc goes back or exits
   at the root. Use **F10** to quit from a list or **q** from a form.

Letters are search text in module and declaration lists. Use **F2** for
module information, **F3** for recent calls and **F4** to forget the last
result. On a form the same actions use **i**, **h** and **x**.

For an installed package such as `hug tui idna.encode`, check the callable
and its origin before you type **yes** and press Enter. **Remember for this
session** starts checked. Press Space or click the box to approve just one
run. Approval applies to the same callable, origin and reviewed revision
with any inputs for this terminal session. Press **t** on that form to
forget approval. Closing the explorer clears all approvals.

Press **F1** or **?** for the current shortcuts, including commands that
do not fit in a narrow footer. **Ctrl+P** finds a control on the current
screen. On a form, **/** also finds a control.

Try `hug tui itertools.repeat`. Press **o** to see the available signatures.
Esc cancels and keeps your draft. Changing signatures clears the inputs and
result. Choose the signature with **times**, enter **hello** and **2**, then
press **r** to see two copies of the text.

Start directly with `hug tui calendar` or `hug tui statistics.mean`. Try
`[10, 20, 30]` for the mean. A **JSON or text** field tries JSON first.
Use a JSON array for extra positional arguments and a JSON object for
extra keyword arguments. Leave optional inputs blank to use Python defaults.
A stub default of `...` means the argument can be omitted.
Enter toggles a boolean. For an instance method such as
`hug tui datetime.date.isoformat`, fill in the constructor inputs beginning
with `new.`. Each run constructs a fresh object. No object survives a call.

Browsing reads declarations without importing the selected target for
inspection. A declaration or type hint does not grant permission to run.
The shared explorer chooses which operations it supports and explains
browse-only entries. Running a call imports code on this computer. Only
run code you trust. Results may be truncated. The terminal keeps inputs
in the open form, including after an error. Closing the form discards them.
Use [ordinary terminal applications](terminal.md) for local projects.
If a local `calendar.py` makes `calendar.month` ambiguous, use
`hug tui calendar.py:month` for your function or browse `hug tui stdlib`
for the library. If multiple local functions share a name such as `time`,
specify the file as well.

## Repeat the checks

Use an isolated Python 3.12 environment containing just the core wheel.
Run `python -IB tests/test_tui_pty.py` alongside the
[terminal checks](terminal-acceptance.md). The tests start the installed
CLI in Linux pseudo-terminals without a graphical environment. They check
the terminal settings before and after both normal exit and SIGINT.

For a cross-client check, copy `examples/foundation/file.py` into an empty
directory. Use a second environment containing the matching Flutter wheel
for graphical commands. Keep all three clients in the same directory.

1. In `hug tui file.py`, record Sketch for 10 minutes with note TerminalDraft.
2. In `hug ui file.py`, check that row and record Read for 10 minutes with
   note NativeDraft. Close the window.
3. In the terminal, press F5, select Edit for entry 2, check the fixed
   identity and revision, set Minutes to 17 and confirm Correct.
4. Open `hug web file.py` and verify both notes. Read should show 17 minutes
   and revision 2. Sketch should still show 10 minutes and revision 1.

On 28 December 2026, Linux x86-64 core d179108d (wheel SHA-256 prefix
`15947396e49e`) and Flutter wheel `8209216f387e` passed this rehearsal
with tmux at 80×24, a private KWin desktop using AT-SPI and Chromium.
The web client issued only open and read on restart. The core-only
installation passed 18 terminal tests, including a shipping draft resized
from 80×24 to 20×6 to 40×16, SIGINT during editing, and calls in math,
calendar, statistics, textwrap, json, datetime, collections, pathlib and
itertools. The path check covered the constructed string. The module info
shortcut, package navigation test and multi-page pseudo-terminal test were
added after this wheel. SSH, other operating systems, phone clients and
full Household Clock parity remain separate checks.
