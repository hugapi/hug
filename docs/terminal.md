# Terminal applications

Install the Linux hug development wheel from this branch. The wheel includes
the shared Python application runtime. No display server or Flutter binaries
are needed. Use Python with curses and a real, interactive terminal.

See [terminal composition](terminal-composition.md) for a keypad, live clock,
keyboard overrides, widgets and embedding in Textual.

In a disposable directory, create `app.py`.

```python
def greeting(name):
    return f"Hello {name}!"
```

Run `hug tui greeting`. Choose Name, type 007 and press Enter. Choose
Greeting to submit. Add another public function, then try `hug tui .`.
An explicit target imports trusted Python and can open resources, perform
network operations and run declared readers. Use
`hug tui --project-browser .` to inspect modules before approving one.
Redirection is refused before import. Ordinary shell commands still work.

## Household Clock

Copy the fictional example (`examples/household_clock/app.py`) to a
fresh directory as `app.py` and run `hug tui app.py`. Use a directory that
does not already contain demo.sqlite3. This is a local sample, with no
connection to a real household, cloud database or credential store.

1. Open Activities with 4. Create Paint with unit ml. Leave the timer
   and repeat at zero to start with a stopwatch and no repeat.
2. Open Home with 1. Select Activity, search with an empty string and
   choose the new ID. Log 120 four times. Each save refreshes Timers.
   The activity selection stays in the draft. For a running timer choose
   Start with a blank amount. Set a timer length and a start or finish
   repeat anchor under Activities before starting another timer.
3. Choose Journal with 2. Edit a row. Identity and revision are fixed.
   Change the note and save. For a running timer choose Done and enter
   an amount. Blank finish means now for a running timer. To exclude
   an entry from totals choose Cancelled. Cancellation retains history.
4. Choose Timeline with 3. Cycle the period and window. Chart this page
   offers a metric picker. Logs counts events. Amount measures quantity.
   Four 120 ml logs in one time bucket show four logs and 480 ml.
   Buckets use local finish time. Weeks begin on Sunday. The reader
   aggregates over all records before paging. Graphs use the loaded page.
   Use Find on page to isolate one unit before comparing measurements.
5. Quit and reopen with `hug tui --page /journal app.py`. When the
   matching graphical package is installed, try the same file with
   `hug ui app.py` and `hug web app.py`. The database stays in the project.

## Controls and design

- Mouse click or Enter selects a control. Tab and Shift+Tab move between
  controls. Arrows, Home, End, the wheel and Page Up/Down move around.
  Use Left/Right or 1–9 for site tabs. Use / or Ctrl+P to find and jump
  to a control without running it. F1 shows help.
- In an edit, Ctrl+U clears, Enter accepts, Esc cancels. Reset restores
  omission. Set null supplies an explicit null. Lists are drafts until
  accepted. File selection asks before reading and again before sending.
  Only select files you trust. A file stays in memory until cleared,
  successfully submitted or the session ends.
- Confirm with a click or type yes and press Enter. Decline replacement to
  keep a draft. After a stale correction read the new row before retrying.
  After uncertain saves check the underlying journal. F5 rereads tables,
  without repeating a write. Close a nested window with Esc. Press q or
  Esc on the main screen to quit.
- In the protected workshop example use `hug tui --sign-in --page / app.py`
  after configuring the example provider. Type authorization into the
  masked prompt. No credential is persisted by this renderer. A denied
  operation ends access. Screen captures and scrollback can show records.

For a reversible page override put this in `hug.layout.toml`.

```toml
[appearance."app.py:journal"]
version = 1
rules = { terminal = { accent = "#245C90", emphasis = "bold" }, "terminal+narrow" = { accent = "#336699" } }
```

Terminal width is narrow below 60 columns. Accent and emphasis use
256-color capabilities and a simpler fallback. An explicit site accent
wins. Open the [joint checklist](terminal-acceptance.md) for scope and gaps.

## Studio trial

With the matching Studio wheel installed, run `hug design app.py` or
`hug design --web app.py`. Choose **Terminal preview** and compare 40×16
with 80×24. Close the preview, open **Page styles**, then **Target filters**
and choose **Terminal** under Renderer. Set Emphasis to Bold, review the
diff and save. Use Undo to restore inheritance. **Run app → Terminal**
opens a separate local Konsole after approval on the tested Linux host.
Use **Stop app** to close the managed session.
