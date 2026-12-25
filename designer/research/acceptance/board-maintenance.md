# Ten changes to the same saved board

Can you keep working on an ordinary Python application after using
GuiBuilder? The [installed study](test_board_maintenance.py) started both
paths from the same [two-module tutorial](../../docs/creation.md) and
followed the [maintenance cards](../trials/cards.md#later-edits).
It checked **byte-for-byte equality after every edit**. The final
applications each had two Python files, 42 nonblank lines and no
presentation companion.

## What changed

The code-only path applied each change with a known, unique source
replacement. On the other path Chromium kept the saved page open in
GuiBuilder. Three edits used the visual inspector. Seven edited Python
and waited for GuiBuilder to reload the changed source. Each visual
edit went through preview, review and a separate **Save changes**.

| Step | Change | Where the editor path changed it |
| --- | --- | --- |
| 1 | Give the message five visible lines. | `posts.py`, add `hug.TextArea(rows=5)` |
| 2 | Show ten posts on a page. | `app.py`, change `page_size` |
| 3 | Rename the heading to **Dispatches**. | **Edit layout** → heading |
| 4 | Rename the button **Share**. | **Edit layout** → form → **Button caption** |
| 5 | Show Text before Created. | `app.py`, reorder `columns` |
| 6 | Poll every 15 seconds. | `app.py`, change `refresh_every` |
| 7 | Remind people to use fictional data. | **Edit layout** → heading → insert **Text** after it |
| 8 | Increase the message to seven lines. | `posts.py`, change the text area hint |
| 9 | Limit the CLI reader to five posts by default. | `posts.py`, change the reader's `limit` default |
| 10 | Keep manual and success refresh. Stop scheduled reads. | `app.py`, remove `refresh_every` |

On this build the initial draft can set columns, page size and polling.
After save, the table inspector shows those choices. The study edited
the existing arguments in source to preserve the binding, placement
and unrelated options. **Changing the saved table in place is the main
gap across these checkpoints.** A standalone form's **Visible rows**
setting would affect a different interface. The composed board's
message uses the Python declaration.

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

## Five scripted runs

All five paired runs completed all ten changes. The first workflow
alternated by edit, starting with Python. Numbers below are medians
in milliseconds with observed minima and maxima in parentheses.
Each step total includes its verification. The cumulative total
includes earlier steps and checks for the same path.

| Step | Python step | Editor path step | Python cumulative | Editor path cumulative |
| --- | ---: | ---: | ---: | ---: |
| 2 | 267 (242–316) | 421 (398–475) | 269 (243–318) | 561 (537–611) |
| 5 | 268 (249–314) | 329 (311–913) | 522 (507–635) | 1,218 (1,167–1,874) |
| 10 | 356 (321–419) | 506 (494–544) | 1,160 (1,094–1,321) | 2,605 (2,588–3,655) |

The three visual changes took median times of 240, 93 and 279 ms
for steps 3, 4 and 7 respectively, including source checks. A direct
replacement took 1 ms at each median. Both scripts knew the exact
edits in advance. The editor path also selected controls, waited for
browser updates and inspected the proposed diff. All three highlighted
checkpoints used Python on **both** paths. Waiting for the editor to
notice and reflect each change is part of the editor measurement.

These measurements describe automation and synchronization costs.
They exclude installation, startup, finding a setting, learning a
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

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `7e9ca7d8` | `bfc8e90cfcabdaedfade5b50f4103127acfb9288e2a2ec190633c2d6da900462` |
| hug-designer 0.1.0a1 | `ae7d127eba97ae5cabdb1d9ee05952dc5a483d7770c2608c23fef78a6e9bd8da` |
