# Run an app in the terminal

On Linux, install matching development wheels for hug and hug-flutter.
Use a terminal with Python curses and a working TERM setting. In the
directory of a trusted project, try one of these commands.

```sh
hug tui calculate_shipping
hug tui app.py
hug tui --page /orders app.py
hug tui .
```

The terminal host uses the same Python sessions and Rust validation as
the desktop app. It runs locally without a display server, browser or
HTTP listener. The selected application can still use the network or
write data. Opening a trusted application imports Python and can run
declared readers. A project picker asks before opening a selected module.

- In mouse-enabled terminals, click navigation tabs, controls and footer
  commands. Scroll with the wheel. F1 or ? opens shortcut help.
- Left and Right switch site tabs. Keys 1–9 jump directly to a tab.
  Tab and Shift+Tab move between controls. Up and Down move one line.
- Click Confirm or type yes and press Enter for confirmation prompts.
  Esc cancels. Clicking outside the dialog does nothing.
- Enter edits an input, cycles choices or activates a button. Ctrl+U
  clears an edit. Enter accepts the edit and Esc cancels it.
- Use the form button to submit. F5 reads the current tables again.
  A failed refresh after a successful submission calls for a read only.
- Page Up and Page Down scroll. Press q outside a field to quit.

This first terminal view stacks controls in reading order and shows
table rows as labeled values. It supports scalar and flattened dataclass
forms, basic choices, public page links, table filters and paging.
Use the Flutter clients for visual styling, interactive charts, uploads,
reference pickers, repeated inputs, protected page sign-in and row editing.
Terminal text can be visible in screen captures or scrollback.
