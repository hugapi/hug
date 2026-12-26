# hug 3 private beta 1 · studio trials

The framework's `PRIVATE_BETA.md` tracks shared acceptance and the single
launcher. Use its `start status` to distinguish the active and available
builds. After `start update`, open a fresh shell with `start`. Existing
sessions retain their packages. Use `hug-guide` in that shell.

## Five minutes in shipping

Run these one at a time in the launcher's shipping directory.

```sh
hug run calculate_shipping 10
hug ui calculate_shipping
hug web calculate_shipping
hug design calculate_shipping
hug design --web calculate_shipping
```

Expect 12.5 for 10, or 45 with International selected. Close each window
or stop its server with Ctrl+C. In one editor change the button caption,
review the diff and save. Open the other editor to verify the change.
Try `cd ../blank` then `hug design .` for a fresh application. The board
and quotes directories contain separate editable examples. Only run
trusted code and use fictional data.

## Installed evidence

Linux x86-64, CPython 3.12.16, offscreen Qt 6.12.1, protocol 28.
Both builds use hug 6258079f. Tests used disposable projects. The launcher
selected the first interpreter. A separate install from the archived wheels
and identical Qt packages exercised the update without switching the user.

* **7859bf1f** passed 106 focused Qt checks including recovery, libraries,
  drafts and round trips. Other scenarios exercised [shipping](native_shipping.py),
  [board maintenance](board-maintenance.md) with ten changes and two repairs,
  polling and retry, and [issue desk](native_issue.py) access denial.
  A narrow native window could lose its Run action after the first save.
  The saved files remained intact.
* **3622566d** keeps Run owned by the window across toolbar rebuilds and
  supports Return on the welcome screen. The archive passed 130 checks
  across desktop, function drafts, examples, stub and library runtime,
  canvas, board creation, creation dialogs, site styling and round trips.
  These include capturing checked inputs without silently accepting a
  result, reviewing changes, reversing them and detecting stale source.
* Both builds passed nine Chromium editor scenarios and five [Vim](test_vim.py)
  scenarios. These covered drag and drop, linked board review, stale writes,
  nesting, Classic blue, regression capture and reversal, adapter review,
  launch and editor synchronization. Chromium, Firefox and WebKit each
  ran the [shipping launch trial](beta_web_run.py) against both builds.
  Cancel avoided import. The browser editor started and stopped the native
  and browser applications independently.

To repeat that trial from the designer directory, point
`HUG_STUDIO_BETA_PYTHON` at the absolute Python executable in the tested
Qt environment. Run the following in the separate Playwright environment.

```sh
for engine in chromium firefox webkit; do
    GUIBUILDER_BROWSER="$engine" python research/acceptance/beta_web_run.py || exit 1
done
```

The Linux studio wheel SHA-256 for 3622566d is
`a71ec06ce2fab19b127b83656482a8a82c845c065256a9ad8deb2ff96ff86516`.
The matching core wheel digest is
`cf8d5027c1e8a9ba8b2e066313a1d3fcd57cae39dfb3e11a77d7c5696bb89ac1`.

## Limits

[Library forms](../../docs/libraries.md) currently require scalar choices.
For example, statistics.mode accepts the string abaca and returns a.
Choosing text for statistics.mean cannot supply a sequence of numbers.
Unknown types need review. A suggested control provides no access rights.
The tests exercised Vim, not an interactive VS Code session. Owner feedback,
on-screen usability, broader platform verification and production gates
remain open. No human trial timings were collected.

## Activated pair

With hug 1b32536c and the same 3622566d studio wheel, 108 Qt checks,
14 Chromium editor and Vim checks, and the three browser launch trials
passed. Run the Ctrl+C test in a foreground process. A background shell
job inherited ignored SIGINT and missed the prompt. The foreground run
confirmed that canceling preserves the unsaved label.

In the browser's New example dialog this build labels two distinct
choices identically when a literal string is exactly `(empty text)` and
another choice is empty. A subsequent development binary quotes the
strings. Chromium, Firefox and WebKit distinguished the two captured
values and passed the regression capture and reversal test.
