# Private beta app rehearsal

Linux x86-64, CPython 3.12. The installed `start status` reported Hug
`6258079f`, Studio `7859bf1f`, protocol 28. Eight launches through the same
`start` passed. The test used disposable copies from [the sample
seeder](../tools/beta/samples.py) and a temporary home. It never launched
Studio, updated the installation or opened an owner's project.

## Repeat with the installed launcher

Set `start` to the absolute path of the installed launcher. In fresh sample
copies, run each command separately. Close the desktop app or stop the
server before the next launch. Use the printed loopback URL for the browser.

| Directory | Desktop | Browser |
| --- | --- | --- |
| shipping | `"$start" hug ui calculate_shipping` | `"$start" hug web --no-open calculate_shipping` |
| board | `"$start" hug ui board.py` | `"$start" hug web --no-open board.py` |

- **Shipping.** Both interfaces rejected `bad` and accepted a correction to
  `10`, giving 12.5 domestically and 45.0 internationally. Replace the
  disposable `shipping/file.py` with [the express version](../examples/express/file.py)
  and write [the test's presentation settings](../tests/test_desktop_shipping.py)
  to `file.hug.toml`. Reopen each app. Both showed **Get quote**, retained
  the standard prices and returned 53.0 for international express.
- **Board.** The first desktop submission with a bad email and empty text
  left no database. A corrected post survived reopening in the browser.
  Save a second post there. Follow [the second edit](../docs/2.-message-board.md#make-the-second-edit)
  to enable five-line entry and one row per page. On relaunch the desktop
  showed the browser post. Both interfaces rejected spaces, saved two-line
  text, retained the email and cleared and refocused the message. **Older**
  and **Newest** reached the expected messages across interfaces. The
  table omitted the email, which the local database still stores.

The automated exercise used Qt offscreen with temporary package initializers
to drive the real widgets, and Chromium at 320 CSS pixels with scripts on.
It did not measure physical keyboard use, a visible desktop or browser
auto-open. Five installed tests also passed through `start python` without
skips. They covered [plain and express shipping](../tests/test_desktop_shipping.py),
board editing and multiline reflow (`7d29a570:tests/test_desktop_page.py`) and
[standalone web form submission](../tests/test_web_command.py).
