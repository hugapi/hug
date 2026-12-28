# Explore Python in a terminal

Run `hug tui stdlib` in a terminal with the Linux core wheel and Python
with curses. No display, browser, Flutter installation or server is needed.

1. Press **f**, type **math**, then press Enter to filter. Press Enter again
   to open the selected module. At the top level, a filter also searches
   dotted package names. With no filter, open a package to see its children.
2. Press **i** for the module origin and documentation. Scroll with the
   arrows and close with Esc. Filter again with **f**, enter **sqrt** and
   open it. The declaration below the form shows the signature, overloads
   when known and documentation. The form identifies the declaration source.
3. Press Enter on **x**, type **144** and press Enter to apply. Press **r**
   or select **Run**. Review the name, then type **yes** and press Enter.
   Check for **12.0**. If validation fails, correct the input and run again.
   Resizing or moving around never repeats a call.
4. Press **b** to return to the filtered list. Clear a filter with **f**,
   Ctrl+U and Enter. Press **q** to quit.

Start directly with `hug tui calendar` or `hug tui statistics.mean`. Try
`[10, 20, 30]` for the mean. A JSON field takes JSON. An auto field accepts
JSON or plain text. Leave optional inputs blank to use Python defaults.
Enter toggles a boolean. For an instance method such as
`hug tui datetime.date.isoformat`, fill in the constructor inputs beginning
with `new.`. Each run constructs a fresh object. No object survives a call.

Browsing reads declarations without importing the selected target for
inspection. A declaration or type hint does not grant permission to run.
The shared explorer chooses which operations it supports and explains
browse-only entries. Confirmed calls import code on this computer. Only
run code you trust. Results may be truncated. The terminal keeps inputs
in the open form, including after an error. Closing the form discards them.
Use [ordinary terminal applications](terminal.md) for local projects.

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
