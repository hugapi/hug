# Ten changes to the same saved board

Can you keep working on an ordinary Python application after using
hug studio? The [installed study](test_board_maintenance.py) started both
paths from the same [two-module tutorial](../../docs/creation.md) and
followed the [maintenance cards](../trials/cards.md#later-edits).
It checked **byte-for-byte equality after every edit**. The final
applications each had two Python files, 42 nonblank lines and no
presentation companion.

## What changed

The code-only path applied each change with a known, unique source
replacement. On the other path Chromium kept the saved page open in
hug studio. **Seven edits used the visual inspector.** Three edited
`posts.py` and waited for hug studio to reload the changed source.
The editor path reviewed each proposed diff before saving.

| Step | Change | Where the editor path changed it |
| --- | --- | --- |
| 1 | Give the message five visible lines. | `posts.py`, add `hug.TextArea(rows=5)` |
| 2 | Show ten posts on a page. | **Table options** → **Rows per page** |
| 3 | Rename the heading to **Dispatches**. | **Edit layout** → heading |
| 4 | Rename the button **Share**. | **Edit layout** → form → **Button caption** |
| 5 | Show Text before Created. | **Table options** → **Move text up** |
| 6 | Poll every 15 seconds. | **Table options** → **Refresh interval in seconds** |
| 7 | Remind people to use fictional data. | **Edit layout** → heading → insert **Text** after it |
| 8 | Increase the message to seven lines. | `posts.py`, change the text area hint |
| 9 | Limit the CLI reader to five posts by default. | `posts.py`, change the reader's `limit` default |
| 10 | Keep manual and success refresh. Stop scheduled reads. | **Table options** → clear **Automatic refresh** |

The [saved table controls](../../docs/table.md) handled all four table
changes. Step 7 moves the
table down a position. The next table review checks the same
`create_post_form.success` connection there before disabling polling.
A standalone form's **Visible rows** setting would affect a different
interface. The composed board's message uses the Python declaration.

## How parity was checked

Each change ran `hug check --strict` on the edited module. Each side
independently launched a fresh Hug-only worker at steps 2, 5, 6 and 10
after checking the entire project against the expected bytes. Each
worker rejected invalid email and whitespace without creating a database.
Twenty form submissions prepared the board. Chromium added a multiline
message, observed immediate refresh, retained email and focus on an
empty message, and paged through 10 + 10 + 1 rows. The table and terminal
reader omitted email.

| Step | Diff against the starting files | Additional runtime evidence |
| --- | --- | --- |
| 2 | +2, −2 | Five-line input. The screen showed ten rows while the command returned twenty. |
| 5 | +5, −5 | Dispatches heading, Share button, Text before Created. Same two public fields. |
| 6 | +6, −6 | Rendered poll interval became 15 seconds. The success event remained connected. |
| 10 | +7, −7 | Reminder before the form, seven-line input, five CLI rows and ten on screen. The poll attribute disappeared. A second session used **Refresh** and kept its unsent text. |

These are cumulative line differences. Replacing and then removing
`refresh_every` leaves one deletion. For a real timed read at the
original interval, see the [two-browser board](board-watch.md).

## Five runs with saved table controls

All five paired runs completed all ten changes. The workflow run first
alternated by edit, starting with Python. Numbers below are medians
in milliseconds with observed minima and maxima in parentheses.
Each step total includes its verification. The cumulative total
includes earlier steps and checks for the same path.

| Step | Python step | Editor path step | Python cumulative | Editor path cumulative |
| --- | ---: | ---: | ---: | ---: |
| 2 | 260 (259–286) | 399 (380–493) | 262 (261–288) | 540 (513–640) |
| 5 | 267 (228–287) | 353 (320–364) | 542 (493–558) | 1,146 (1,114–1,231) |
| 6 | 270 (241–277) | 357 (317–385) | 812 (735–829) | 1,506 (1,430–1,615) |
| 10 | 352 (327–373) | 458 (412–480) | 1,162 (1,091–1,173) | 2,705 (2,294–2,807) |

For steps 2, 5, 6 and 10, selecting the table, changing one option,
reviewing, saving and checking the source took medians of 115, 89, 82
and 88 ms. The corresponding direct replacements and checks took 1, 2,
1 and 1 ms. Running each application took most of the time in the
table above. Among the three Python edits, the editor path spent the
most time at step 8, when it waited for the changed field hint to
reload. That step varied from 14 to 315 ms.

### Earlier build

In the original study at `db273549`, only steps 3, 4 and 7 used visual
controls. The other seven edits used Python with editor reload.
The saved table inspector showed its settings but could not change
them in place. For comparison, these are the five-run measurements
from that study, in the same units.

| Step | Python step | Editor path step | Python cumulative | Editor path cumulative |
| --- | ---: | ---: | ---: | ---: |
| 2 | 267 (242–316) | 421 (398–475) | 269 (243–318) | 561 (537–611) |
| 5 | 268 (249–314) | 329 (311–913) | 522 (507–635) | 1,218 (1,167–1,874) |
| 10 | 356 (321–419) | 506 (494–544) | 1,160 (1,094–1,321) | 2,605 (2,588–3,655) |

The three visual changes took median times of 240, 93 and 279 ms
for steps 3, 4 and 7 respectively, including source checks. A direct
replacement took 1 ms at each median. Both scripts knew the exact
edits in advance. The editor path also selected controls, waited for
browser updates and inspected the proposed diff. All three checkpoints in this earlier
table used Python on **both** paths. Waiting for the editor to
notice and reflect each change is part of the editor measurement.

### Limits

These measurements describe automation and synchronization costs.
The builds and CPU assignments changed between studies. Differences
in time cannot be attributed to a single feature.
The timings exclude installation, editor startup, finding a setting, learning a
concept, author judgment and time between visits. They cannot establish
which workflow a person would complete faster. The machine was shared.
The sample is too small to set a regression threshold. Use the
[trial procedure](../trials/README.md) to measure human work separately.

## Rename and repair

Separate, untimed cases started from copies at steps 2 and 10. Each
renamed the input `text` to `message` and changed the value passed
to `Post`. The stored column remained `text`.

- The code path checked two `HUG-FORM-001` errors, corrected just one
  reference, checked the remaining error and then fixed it. At step 2
  the remaining error was `clear_on_success`. At step 10 it was
  `focus_on_success`. Both diagnostics pointed to the new public input
  in `posts.py`.
- The editor kept a valid page open during the rename. **Repair form
  references** required choosing `message`. The review showed both
  changes in `app.py` and preserved the hand edits in `posts.py`.
  Opening the page for the first time after a rename lacks that prior
  evidence. Use `hug check --strict app.py` and [inspect the
  references](../../docs/page-repair.md) in that case.

After each repair the two project directories matched. A worker running
the repaired source rejected a blank message and accepted one valid
submission. The new message field cleared and regained focus. The
reader returned exactly one row with `text` and `created`.

## Reproduce

Use the [two environments](../../docs/runtime.md) with [Playwright and
Chromium](../../benchmarks/browser.md) installed on the editor side.
From the checkout root, run the following in a POSIX shell.

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
TEST=designer/research/acceptance/test_board_maintenance.py
"$CHECK/both/bin/python" -IB "$TEST" -v
```

The first case emits one JSON line per step. The timer starts before
the source change or first control selection. `edit_s` includes the
byte comparison and static check. `verify_s` covers the runtime exercise
at each checkpoint. `total_s` and `cumulative_s` use unrounded intervals
before output to three decimal places. To collect five independent
process samples, use a disposable output directory.

```sh
RUNS=$(mktemp -d)
for i in 1 2 3 4 5
do
    "$CHECK/both/bin/python" -IB "$TEST" \
        Maintenance.test_identical_results_after_each_of_ten_edits \
        > "$RUNS/$i.jsonl" || break
done
```

Recorded on 25 December 2026 on Linux x86-64, CPython 3.12.16,
Playwright 1.66.1 and Chromium 161.0.8219.4, pinned to four logical CPUs.
The first study used 4, 5, 20 and 21. The second used 6, 7, 22 and 23.

| Wheel | SHA-256 |
| --- | --- |
| Saved table controls, Hug 3.0.0a2 at `fbf18fb8` | `6fe06a48b042f36b79c3a204a20395ca1359636a08c9ca96a44a38d6b26f692d` |
| Saved table controls, hug-studio 0.1.0a1 | `d095dfb1aa80de3eb532b34f4685d034ee3fd016ec4917620381c71e2b0761c9` |
| Original, Hug 3.0.0a2 at `7e9ca7d8` | `bfc8e90cfcabdaedfade5b50f4103127acfb9288e2a2ec190633c2d6da900462` |
| Original, hug-studio 0.1.0a1 | `ae7d127eba97ae5cabdb1d9ee05952dc5a483d7770c2608c23fef78a6e9bd8da` |

## Native creation, ten edits and two repairs

The native rehearsal (`7d29a570:designer/research/acceptance/native_maintenance.py`) starts with the tutorial's
`posts.py`. It opens the project picker and uses the keyboard to make
the form, select which input to clear and focus, choose public columns,
connect refresh and set the 30-second interval. It cancels the first
review and verifies the complete Python diff again before saving. The
saved page must match the web tutorial byte for byte.

After reopening, the keyboard driver (`7d29a570:designer/research/acceptance/native_maintenance_edits.py`)
reviews each of the seven visual edits, cancels, checks the retained
draft and reviews the same diff again. For edits 1, 8 and 9 the driver
changes the Python file on disk and waits for the editor's watcher.
Both files must match the shared [expected sources](board_fixture.py)
after every step. Each changed module passes `hug check --strict`.

The [runtime driver](native_maintenance_web.py) runs checked copies
in a separate temporary directory with one SQLite database and a
framework-only installation. The desktop editor never needs that
database. After 20 seed posts, one successful post per checkpoint
produced the following results in Chromium.

| Edit | Stored posts | Observed behavior |
| --- | ---: | --- |
| 2 | 21 | Ten posts per page, 20 returned by the default reader command |
| 5 | 22 | Text first, then Created, with earlier posts still in order |
| 6 | 23 | A second session saw a timed refresh at the 15-second setting and kept its draft and focus |
| 10 | 24 | No peer request for 16 seconds, then one manual refresh with the draft intact. The CLI returned five posts. |

At each checkpoint the writer rejected invalid input without adding a
row. The author kept the email and returned to the cleared message
after a successful submission. Public table rows omitted the email.
The web editor comparison also checks that a multiline post reaches
the reader with exactly the CRLF sent by the browser.

On separate copies of edits 2 and 10, the repair driver (`7d29a570:designer/research/acceptance/native_maintenance_repair.py`)
renamed the input in Python and used the desktop repair dialog. Escape
kept the replacement choice and left both files untouched. Saving
updated only the two success options. A fresh worker rejected an invalid
submission and saved one valid message in each repaired project.

The Linux run used the source-archive studio wheel `33ca76ca` from
`cc72f1a9` with hug `d39a624f` from `f7e9e1ad` (SHA-256 prefixes,
protocol 26), Qt 6.11.2 offscreen and Chromium. The timings are real
browser waits. This is a scripted correctness test and supplies no
human build time or deployment evidence.

### Run each saved checkpoint on desktop

The Qt observer (`7d29a570:designer/research/acceptance/native_maintenance_window.py`) runs in a disposable copy
of each browser checkpoint. The driver backs up SQLite after the web
worker exits and adds the observer to a copy of the generated page module.
It launches the default `hug ui` in the Qt environment. Only the test
copy has this observer. The CLI reader runs in the hug-only environment
before and after each desktop launch.

On Linux with Qt 6.11.2 offscreen, Chromium and the source-archive
wheels for studio `47e7da95` (`40d29825`) and hug `70157f9e`
(`910554c0`), the desktop starts with 21, 22, 23 and 24 rows respectively.
Each repair starts with one row. Each desktop submission adds exactly
one public message after an invalid attempt. The checks cover both
field errors and their accessible descriptions, correction focus,
literal markup, success focus, the retained writer email, public column
order and the full history. Paging through older posts and returning to
the newest leaves the unsent draft intact. The next browser step uses
the original database and never sees the test copy’s writes.

From the checkout root, use a matched Qt editor environment, a browser
environment with Playwright and Chromium, and the same hug wheel alone
in the worker. The Qt and browser interpreters can be the same.

```sh
export QT_QPA_PLATFORM=offscreen
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
export HUG_STUDIO_BROWSER_PYTHON="$CHECK/both/bin/python"
"$CHECK/desktop/bin/python" -IB designer/research/acceptance/native_maintenance.py -v
```
