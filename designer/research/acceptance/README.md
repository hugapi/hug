# Eight applications in hug studio

[Private beta 1 trials](private-beta.md) take priority before broader
production checks. The framework tracks shared acceptance in `PRIVATE_BETA.md`.

Use one row to follow a particular task or run the installed checks
below. The [Maple Street exercise](#maple-street-tool-library) starts
with a working application. The [maintenance exercise](board-maintenance.md)
follows ten changes to a saved board. The [Vim exercise](vim.md)
checks source locations and competing edits. The [keyboard focus study](accessibility.md)
checks Chromium’s accessibility tree. The [Linux platform check](assistive.md)
follows review and save through AT-SPI. The [print collection notice](custom-component.md)
traces a heading warning on two pages to a shared Python helper and
checks keyboard focus through the repair. The [Fifteen-Minute Application
protocol](../trials/README.md) records separate human and scripted trials.

| Task | Observed outcome | Limits of this evidence |
| --- | --- | --- |
| [1. Shipping calculator](../../README.md#try-the-shipping-calculator) | The [browser](../../tests/test_editor.py) changed a generated form title, result heading and hint. Entering 10 returned 12.5. The [runtime check](../../tests/test_runtime.py) changed labels, field order and button text while Python, CLI, HTTP and OpenAPI stayed consistent. | These are the example rates. No carrier connection or independent human interpretation was tested. |
| [2. CSV conversion](converters.md#edit-the-catalog-form) | The [catalog form](test_converters.py) kept the source and target delimiters and trimming choice through an invalid quote. The corrected result preserved a quoted newline. Oversized submissions reached the recovery page. | The example converts pasted delimited text. It neither interprets formulas nor checks how a spreadsheet will handle them. |
| [3. PNG thumbnail](png-picker.md) | The editor configured a disabled file preview and a result heading. [File selection](test_png_picker.py) and [pasted input](converters.md#edit-the-image-form) produced aligned text with size and inversion controls. File errors required an explicit new choice. | The picker is limited to a standalone form. The preview uses synthetic states. The converter accepts bounded still PNGs and produces text. |
| [4. Personal expenses](expenses.md) | [Two authored pages](test_expenses.py) kept private reports and review decisions across restarts. The [signed-in trial](expense-sessions.md) verified concurrent filings, revision checks after a category changed back, a legacy ledger upgrade, rollback and lost confirmation. A separate variant returned the original expense number for matching retries on the same account and receipt reference. | The trial uses synthetic credentials. Repeats can still create another expense in the original example or under a different reference. Stop older workers before upgrading the ledger. |
| [5. Personal journal](blog.md) | The [browser exercise](test_blog.py) added a page, navigation, stories, shared credits and a theme. A redesign kept other stories intact. The saved pages worked on Hug alone with scripts disabled. | Automated accessibility checks covered this fixture. Screen-reader use and unaided editing remain unverified. |
| [6. Message board](board-watch.md) | [Two browsers](test_board_watch.py) checked persistent posts, invalid email and required text, retained email, cleared and focused message, no new reset errors, 20-row paging and an independent refresh that preserved unsent drafts. A failed refresh retried without another post. | The local board starts with supplied Python functions. This run cannot establish human build time, deployment behavior or public moderation. |
| [7. Authenticated issue desk](issue-desk.md) | [Both guarded pages](test_issue_desk.py) kept reporter lists separate, omitted private contacts, allowed a reviewer to resolve a stale update through the status filter and rejected an open form after role withdrawal. | This check uses random test credentials and in-memory records. Production sign-in, persistence and session management are outside the fixture. |
| [8. Tool library](lending.md) | The [handover study](lending_handover.md) checked simultaneous returns and a polled shelf alongside a shared snapshot. The [scripted exercise](test_lending.py) reused a section, changed one of three reminders and checked undo and redo without changing the open loan. A stale return failed after a second checkout. | The original positional helper needs a manual Python adaptation. The local SQLite demo assumes trusted operators and has no user accounts. |

## Desktop and web together

The [shipping exercise](native_shipping.md) checks submitted prices after
keyboard and accessibility selection in the speed list.
The [board](native_board.md) carries a Qt-authored layout through a web
editor revision and two live clients. The [issue desk](native_issue.md)
checks separate reporter and reviewer entry points, a stale write and
access withdrawal. See also the [journal](native_blog.md) and
[CSV and PNG trials](native_converters.md). The [expense ledger](native_expenses.md)
opens a separate review session. The [lending desk](native_lending.md)
checks stale slips and independent cursors.

## Protocol 26 retest

The Linux pair hug `f3e4405b` and studio `3eb31770` passed the 33
application checks below and the separate native handoff drivers for all
eight apps. The drivers reported 13 top-level cases plus one nested worker
test. These logs count tests, not independent human attempts. Chromium
handled the web trials, with Firefox as the second board reader. Desktop
checks ran on Qt 6.11.2 offscreen. The browser interpreter used Python
3.12.16. The native and hug-only environments used Python 3.15.2.

The first run stopped at image conversion because the minimal hug-only
environment could not check the script dependencies. Repeating from
the beginning with packaging 26.2 and Pillow 12.3.0 available in the
separate hug-only environment passed. The [shipping replay](native_shipping.md)
also checked the saved forms with the new native and browser fixtures.

## Protocol 25 retest

The Linux retest covered all eight examples with 33 passing checks using
studio `9731f8b3` and hug `c36c5871` (wheel SHA-256 prefixes `2b79dab4`
and `04df2dd4`). The first three PNG handler checks stopped in fixture
setup because the test searched for an obsolete base64 conversion call.
The corrected fixture instruments the named function at entry in a
temporary copy. All six picker checks passed, including the invocation
counts on rejected uploads. The browser checks use Chromium and a second
Firefox reader for the board. See the separate [desktop converter checks](native_converters.md)
for corrections and file selection through Qt and the browser. The [desktop and web handoff](native_blog.md)
is a separate journal run on a different studio wheel. This retest does
not establish desktop coverage for all eight workflows.

## Repeat the eight application checks

Prepare the [paired and Hug-only installations](../../docs/runtime.md).
Keep `ROOT` and `CHECK` from those instructions. Add
[Playwright with Chromium and Firefox](../../benchmarks/browser.md)
to the paired environment. Install Pillow and packaging in the
[Hug-only environment](png-picker.md#start-with-a-scratch-copy).
Set `HUG_AXE_JS` to the absolute path of a trusted local copy of
`axe.min.js` for the journal check.

Use a POSIX shell. Tests create disposable projects, run reviewed
Python examples and bind to loopback. Keep test credentials and local
addresses private. A skip means the corresponding result is missing.

```sh
set -eu
cd "$ROOT"
unset GUIBUILDER_BIN
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
export GUIBUILDER_BROWSER=chromium GUIBUILDER_BOARD_READER=firefox
test -r "$HUG_AXE_JS"
P="$CHECK/both/bin/python"
A=designer/research/acceptance
"$P" -IB designer/tests/test_editor.py -v \
    Editor.test_custom_form_identity_guidance_and_live_result \
    Editor.test_trusted_run_and_stop_from_the_editor
"$P" -IB designer/tests/test_runtime.py -v \
    Designer.test_saved_edits_change_only_the_live_form
for suite in converters png_picker expenses expense_sessions blog board_watch issue_desk lending lending_handover; do
    "$P" -IB "$A/test_$suite.py" -v
done
```

The 23 checks passed on 25 December 2026 on Linux x86-64 with CPython
3.12.16 and Playwright 1.66.1. Chromium 161.0.8219.4 ran the editor
and Firefox 162.0.1 joined the board exercise. The journal check used
axe-core 4.10.3. The Hug-only worker had Pillow 13.0.0 and packaging
26.4. The first expense run looked for a table beyond the first page
of the component palette. The corrected check searches by function
name for each form and table, matching the guide.

| Installed wheel for this run | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `659740ae` | `5c491f3af57414ffbc924875eccab70a636b12f6b2869b4672b4e0fcf07979c5` |
| hug-studio 0.1.0a1 at `974fe203` | `f09fb5460a18f045b79bef2ff007c548b0fc6a9297562321c3b953932ce99754` |

The linked write-ups also describe runs on earlier wheel pairs.
Their wider browser coverage applies to the builds named there.
This run establishes local behavior for the selected cases only.
It includes no public deployment, timing claims or human participants.

## Maple Street tool library

Start with the original helper below or see how to [change one reminder
while a tool is on loan](lending.md).

Two volunteers run a neighborhood tool exchange. A bike pump, fruit
picker and tile cutter each have one copy. At checkout the volunteer
writes a fresh number on a paper slip. At the returns desk the volunteer
matches that number to the tool. Both desks need an accurate shelf count
even when the other person has the last copy.

[The app](library.py) is for trusted volunteers using a local demo. Use
fictional numbers only. A slip identifies a loan. Anyone with access to
the local app can submit either form. There are no accounts or borrower
records. Keep the disposable SQLite ledger on the demo machine.

### Run both desks

Activate the [installed wheel environment](../../docs/runtime.md).
Work on a copy. From the checkout root in a POSIX shell, run the following.

```sh
DEMO=$(mktemp -d)
cp designer/research/acceptance/library.py "$DEMO/"
cd "$DEMO"
hug check --strict library.py
hug dev library.py
```

Open the printed local address. In another browser profile open the same
address with `/returns` appended. The server creates `loans.sqlite3` in
the working directory when the shelf is first read.

1. Choose **Fruit picker**, type `72418` in **Slip** and press **Lend tool**.
   The slip clears and regains focus. The shelf changes to **On loan**.
2. At the returns desk choose **Refresh** or wait for the 30-second check.
   Only tool and status belong in the table. Try slip `72419` first. The
   server denies the mismatched return. With scripts enabled Hug hides the
   stale shelf. Reload to check the outcome before trying the correct slip.
3. Return the fruit picker with `72418`. Refresh the checkout desk and
   lend it again on `72419`. A second return on `72418` must leave the new
   loan open. Stop and restart the server to check the ledger.

The status table can be stale. A unique index admits one open loan per
tool. A slip can be used only once, even after return. A return updates
only a matching open loan. The application applies these rules inside the
database write. The browser never decides who gets the last tool.

### Authoring challenge

Stop the trusted runtime before editing. Use `hug design --web library.py` on
the same copy with a page-capable editor. The [installed tests](test_library.py)
exercise the page inspector directly through its local API.

1. Select **checkout**. Find the heading, instructions and row containing
   the loan form and shelf table. Inspect the link from `loan.success` to
   the table. The sketch has field and column names, no live loans.
2. Change the title to **Saturday tool library** and the button to
   **Check out tool**. Review the Python diff. Only two string literals
   should change, including the button caption at the earlier local form
   assignment. Save and reopen. Repeat a checkout with a fresh slip in
   `hug dev library.py`.
3. Select **returns**. The reusable Python helper `_desk_note` creates
   two sections. Expect two read-only placeholders. On the tested editor
   this makes the entire page read-only, including its literal heading.
   Edit the missing-slip guidance in Python and check both notes in the
   running page. Preserve the helper and its two call sites.
4. In a fresh copy, change the `loan,` child of `hug.row` to
   `hug.column(loan),`. Compare `hug check --strict library.py`, the page
   inspector and a live checkout. Then compare `hug inspect lend --json`
   with the live tool chooser. Record discrepancies before deciding which
   parts should be editable.

### Reproduce the checks

From the repository root, run the first command with both wheels installed.
The second also needs [Playwright and Chromium](../../benchmarks/browser.md).
Both create temporary copies and bind only to loopback.

```sh
python -IB designer/research/acceptance/test_library.py -v
python -IB designer/research/acceptance/browser_walk.py -v
```

#### First run

On 25 December 2026 all four [installed tests](test_library.py) passed on
Linux x86-64 with CPython 3.12.16. They exercised independent sessions,
a restart, denied stale writes, invalid inputs, an injected SQLite abort
followed by a deliberate retry, a changed draft after review and an exact
save. Inspecting the returns page left no import marker or database.
The [Chromium walk](browser_walk.py) passed with Playwright 1.66.1 and
Chromium 161.0.8219.4. It checked keyboard submission, reset and focus,
both tables, denial feedback and page width at 1,260 and 320 CSS pixels.
These checks exercise the running application and the editor service.
They do not measure unaided user time.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 | `d885d5ab53a2d3b59fe22fa4231fe17ed67ea7848a56e2315bf33ca1a433975c` |
| hug-studio 0.1.0a1 | `6ceb49b15351519b8811e4b49866aaa415fe2394210a14d6b11eb023a05f081a` |

Two limits surfaced in step 4 on this pair. Wrapping the form made the
[strict checker](../../../docs/table-checks.md) report `HUG-TABLE-005`.
The page inspector still recognized the layout and a live loan updated
the shelf. The shared `Tool = Literal[...]` alias gave the runtime a
three-choice menu. Static inspection left the control unresolved and
both standalone action previews returned HTTP 409. The checkout **page**
remained editable. Keep one tool list for both desks and the shelf.

#### Retest after the source checker update

On 25 December 2026 the new Hug wheel resolved both issues from step 4.
The nested page passed `hug check --strict`. Both `hug inspect` reports
and both standalone hug studio previews displayed the same three tools
in order. The page inspector followed the form's success event through
the extra column to the shelf table.

In Chromium, selecting the nested loan form and choosing **On success,
refresh shelf** revealed `loan.success`. Changing the title and button,
reviewing, saving and reopening changed only the two expected Python
literals. The working page refreshed the shelf after checkout. The
returns page still showed two placeholders with no **Edit layout**
button. The new editor and the preceding build
`70046f8ba1d2878db238bfa5455af672b8d5a3e510e63e3ce082c1b0052b7824`
both passed this rehearsal.

The first replay of the live browser walk caught changed denial behavior.
A rejected return now hides stale rows and the refresh link. Focus moves
to advice to check the outcome, and the draft slip remains visible.
The revised walk checks all three effects before reloading. All four
installed tests, the revised browser walk and the nested authoring
rehearsal passed together on the following pair.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 | `c109d0e7da2389ec00240c11dcd485baa08046808db655a55360f2d4ddf6c78d` |
| hug-studio 0.1.0a1 | `24e133024cf7d65f4e7ad1e82bd063dc0c65c53163e4e4aaa929ebc2d2a35fc8` |

## Protocol 28 application rehearsal

The [large project pair](adaptive-roundtrip.md#large-project-navigation)
ran on Linux x86-64 with CPython 3.12.16 and Qt 6.12.1 offscreen. All
eight tasks ran against disposable copies. The native study reported
15 checks with Chromium, 12 with Firefox and 12 with WebKit, counting
the issue desk's nested browser check once per engine. The three expense
checks used Qt, HTTP and CLI and ran once. Two further checks exercised
real board polling and the ten-change maintenance sequence.

The browser study passed 31 of 33 checks on its first run. Two board
checks expected the page chooser to appear automatically. Opening
**Browse project** from the forms overview before **New page** corrected
the driver. All four board checks then passed on the same wheels,
including the 30-second refresh with Chromium and Firefox. These are
scripted results, separate from the owner trial.
