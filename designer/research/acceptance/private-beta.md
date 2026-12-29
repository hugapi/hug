# hug 3 private beta 1 · studio trials

The framework's `PRIVATE_BETA.md` tracks shared acceptance and the single
launcher. Use its `start status` to distinguish the active and available
builds. After `start update`, open a fresh shell with `start`. Existing
sessions retain their packages. Use `hug-guide` in that shell.

## From one function to a checked change

The [acceptance walk](progression.md) separates installed observations
from the design. Recheck each host with its revision before closing a gate.

- [x] Verify typed label-only save, reset, comment preservation, stale
  refusal and import-free inspection in the installed editor session.
- [x] Open `greeting(name)` without an annotation in Qt, HTML and both
  Flutter previews. Review and save a label without importing the project.
  Keep leading zeroes, spaces and empty text on browser Run.
- [ ] Check omission separately, add an input and reset across hosts.
- [ ] Bind nonnegative shipping weight once. Verify zero, refusal before
  invocation, broken output and impact on examples across adapters.
- [ ] Check a synthetic log correction with competing edits and failed
  refresh. Reproduce a failure under an explicit budget and safely review
  an independent expected result before saving a regression.

## Flutter preview

Open a fresh beta terminal on the verified pair. Check that
`~/Projects/hug-beta/start status` lists **Flutter preview**. Type
`hug-offline` to read the short guide. A preview is tied to one pair.
Do not update to an unrelated build to enable it.

- [x] In a blank directory create a typed function in Flutter studio,
  review its complete Python, implement it outside studio and refresh.
- [x] Save a presentation change explicitly. Refuse a stale save, preserve
  the external edit, close studio and run independently.
- [x] Reopen a shared form edit in both Flutter and semantic HTML.
- [x] Use the established page editor to connect a fictional writer and
  reader. Verify correction, restart and adding another choice.
- [ ] Perform the full page exercise from a Flutter editor on all targets.
- [ ] Install and run on a phone without a remote server or development SDK.

[Commands and limits](../../flutter/README.md) ·
[Offline evidence](offline-log.md) · [Framework checklist](../../../PRIVATE_BETA.md)

## Five minutes in shipping

Run these one at a time in the launcher's shipping directory.

```sh
hug run calculate_shipping 10
hug ui .
hug web .
hug design .
hug design --web .
```

Expect 12.5 for 10, or 45 with International selected. If the file also
contains the [sum function](../../docs/adaptive.md), add 12 and 8 in the
second form and check that the shipping result remains. Close each window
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
  drafts and round trips. Other scenarios exercised shipping (`7d29a570:designer/research/acceptance/native_shipping.py`),
  [board maintenance](board-maintenance.md) with ten changes and two repairs,
  polling and retry, and issue desk (`7d29a570:designer/research/acceptance/native_issue.py`) access denial.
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
  ran the shipping launch trial (`7d29a570:designer/research/acceptance/beta_web_run.py`) against both builds.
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

## Follow-up verification

The source archive at a3898f57 paired with hug f3749662 used protocol 28.
Linux x86-64 wheel SHA-256 digests were
`e0e079486f91f9f2aa20c232baacb1fcdb4d50ebd14aae0d008ee16828557cfc`
for studio and
`0449eea9123832b5b6b2e40c479e25d4f97d7b4905d9cafaacebec4c533df11a`
for hug. Check the launcher for active versions.

* The installed CPython 3.12.16 pair passed 93 offscreen Qt checks and
  31 focused stub and example checks. Offline install, replacement and
  removal ran 238 tests with nine skips. These counts overlap.
* Each engine ran three [blank project](../../tests/test_browser_first_run.py)
  checks, five [numeric example](../../tests/test_example_numbers_browser.py)
  checks and the shipping launch exercise. In a blank project Chromium
  previously needed 14 Tab presses to reach New function. Return now
  opens it immediately.
* Desktop and browser warned on a recognized placeholder after reopening
  without importing the project. The [stub checks](../../tests/test_stub_runtime.py)
  also verified removal of the warning after implementation.
* On CPython 3.15.2, 84 installed tests passed. Another 48 API checks
  covered library composition, examples, page management, page creation,
  a function and a function with a page. Both undo and redo encountered a
  held lock, competing reviews and external edits at review and confirmation.
  Each successful inverse applied once. The competing requests shared
  an editor session.
* Renaming a case kept signed zero and integral floats. A Windows-style
  file retained its CRLF endings and a neighboring case with an explicit
  null name and `7.00`. Undo restored all original bytes.

Further checks found two distinct browser problems after this archive.
Loading a saved sample could render `-0.0` as `0`, and capturing after
editing another input could replace an omitted choice with the empty
string. Keep these separate from the rename checks above.

The follow-up at 7325a0e5 paired with the same hug revision preserved
omitted inputs, empty strings and signed zero. Its Linux studio wheel was
`a22d25b10cce474088377c29542dfdbd756eefb12cb159d14e913f7ad634ffcd`.
The focused checks covered 93 Qt and 33 example and stub checks, plus
12 scenarios per browser engine.

## Shipping and sum

Use the [two functions from HOPE 329](https://github.com/hugapi/HOPE/blob/1e551e70225db485a96bb98aab32edb1ededf8b3/all/HOPE-329--Adaptive-Application-Discovery-and-Layout.md)
in one trusted file. Try the commands separately.

```sh
hug ui .
hug web .
hug design .
hug design --web .
```

Enter 10 for shipping, then add 12 and 8. Narrow the window, widen it,
turn on International and submit shipping again. Look for 12.5, then
20, then 45 with 20 still present. In studio, select Weight and change
its label. Review the form diff in `file.hug.toml`. In the browser editor,
try a stack with Sum first. Review the independent `hug.layout.toml`
diff before saving. Reopen the folder, then run the app without studio.
Use a named target to open just one function.

The initial Linux pair used hug 99cdd247 and studio 90429e25, protocol 28.
The wheels had SHA-256 digests
`d5a82a1b50dcdf055d51934c66c8f5b25aa005b9c303ce9bb67ab29c9d14c654`
and `27f21851b7cf737e57f3b79a710391c98546873794a01f269e020492a6f1b358`.
The installed pair passed eight studio runtime checks, five offscreen Qt
studio checks, four native application checks and ten studio checks per
engine in Chromium, Firefox and WebKit. A separate live browser exercise
preserved the values above through 1366 → 360 → 1366 pixel widths.

The initial pair previews both forms on both hosts. The browser editor
also supports project order, layout review and reversal. Settings writes
require a folder launch, at most 64 KiB of layout text and at most 16 MiB
of source and reviewed settings. Refresh the project list after external
changes. The project scan indexes Python source up front. A large sidebar
opens previews on demand. This trial does not establish complete nested
runtime support or certify assistive technology.

Studio f7d7d941 added native layout review to the same hug 99cdd247 build.
Its wheel SHA-256 was
`589962031f7d76c043cddf06eb0d256a98648f40343cbc85fd43eb68555ba44a`.
Ten offscreen Qt studio checks, eight runtime checks, four native application
checks and ten studio checks in each of the three engines passed locally.
The separate packaging gate missed two new Python modules in its expected
file list. The [nested trial](adaptive-roundtrip.md) includes the corrected
list and extends the exercise to two modules with identical function names.
