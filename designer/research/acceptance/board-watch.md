# Watch two message board drafts through a real poll

What happens when one person posts while another is writing? What if
the second person is paging through history? This [installed
rehearsal](test_board_watch.py) uses the [visual board
tutorial](../../docs/creation.md) and the example's **20 rows
per page** and **30 seconds between refreshes**. It leaves browser timers
alone. The [short Hug browser cases](../../../browser_tests/test_board.py)
use a faster interval and a smaller page for routine checks.

## Reproduce

Follow the [two-environment setup](../../docs/runtime.md). Add Playwright,
Chromium and Firefox to the combined environment. Use the same Hug wheel
in the separate environment without hug studio. From the checkout root,
with `CHECK` pointing at those environments, run the following.

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
export GUIBUILDER_BOARD_READER=firefox
"$CHECK/both/bin/python" -IB designer/research/acceptance/test_board_watch.py -v
```

The reader setting selects the second browser process. Leaving it unset
runs two Chromium processes. Allow at least one real polling interval.
All applications run on loopback with disposable storage.

## Rehearse the seven board checks

Start with `posts.py` containing only the definitions before the first
page in [Hug's example](../../../examples/board/board.py). In the web
editor choose **Browse project** then **New page**. To
create `app.py`, use the heading **Neighborhood board**, the **Share
a post** action and both refresh triggers. The test uses Chromium to
create and review the draft. It verifies the exact Python before a
separate Hug-only worker starts the application.

| [Observer check](../trials/README.md#build-and-measure) | Evidence |
| --- | --- |
| Validation | A malformed email and whitespace message get live corrections. Both the enhanced form and plain HTML return HTTP 400 with linked errors, retained inputs and focus on the summary. Neither submission creates a database. |
| Submit | A valid post appears immediately. Email stays in the form. The message clears, receives focus and has no outstanding error. Reload leaves one row. |
| Restart | A new worker opens the same local database and shows the first post. |
| Privacy | The sender's address stays out of the rendered table, both public table responses and terminal output. Neither reader's unsent draft is submitted. |
| Paging | Twenty further posts go through real form requests. The table and `hug run recent_posts` show the newest twenty. Both reach the same first post on the older page. The terminal rows contain only timestamps and messages. |
| Draft | A new post appears in the writer's table and at the next automatic read on the newest page. A second read keeps the older page's cursor and row. Both readers keep the original message control, input values and focus. Plain HTML can check updates in a fresh tab without sending the existing draft. |
| Retry | A separate copy raises once in the reader after a successful write. The page confirms the save. **Retry** restores the table while preserving a new draft. The browser sent one POST and the command reads one stored row. |

For a manual check, leave a draft open in each view. Keep both windows
visible, since background tabs can postpone polls. After the next post,
use **Newest** in the older view. It should show the new row without
clearing the draft. With scripts disabled, use **Check updates in a new
tab** and return to the original tab to keep writing.

## Edit the board at the same time

Open the same disposable editor session in two browsers. Select the
heading and choose **Edit layout** in each. Set it to **Dispatches** in
one and **Field updates** in the other. Save only the first edit. In the
second browser use **Compare**. Both headings should be visible.
**Keep draft** preserves the second value without writing it. **Discard
draft and reopen** explicitly accepts the saved version.

The automated case then changes a docstring in `posts.py`, preserving
file size and modification time. Both clean editor sessions reload the
project and keep the saved heading. This [source watcher](../../docs/watch.md)
is independent of the running page's table refresh.

## Evidence and limits

All three cases passed on 25 December 2026 on Linux x86-64, CPython
3.12.16 and Playwright 1.66.1. Chromium 161.0.8219.4 wrote posts
and held the older draft. Firefox 162.0.1 held the newest draft and
the separate plain HTML session. These are scripted checks against a
supplied Python model and functions. The rehearsal cannot establish
human build times, the ten maintenance edits, deployment readiness or
access control. The board deliberately allows posting and reading by
anyone who can reach the worker. Use fictional data only.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `7e9ca7d8` | `bfc8e90cfcabdaedfade5b50f4103127acfb9288e2a2ec190633c2d6da900462` |
| hug-studio 0.1.0a1 | `ae7d127eba97ae5cabdb1d9ee05952dc5a483d7770c2608c23fef78a6e9bd8da` |

## Refusal before writing

With protocol 23, a separate exercise puts an explicit `hug.Busy()`
before the example's write when a local pause marker exists. It builds
the same board in the editor from the modified Python and starts it
under a separate hug-only worker. On a 320-pixel viewport, the first
POST returned 503, focused the refusal, preserved email and message,
and left the store empty. Removing the marker and deliberately submitting
again wrote one post, retained email, cleared the message and returned
focus to it. Two POSTs were observed. This checks an explicit refusal.
It gives no assurance about retrying a lost response after a write.

The case passed on Chromium, Firefox and WebKit on Linux x86-64 with
CPython 3.12 and hug `33103e71`. Set `GUIBUILDER_BOARD_READER` to each
engine in turn and append the following test name to the earlier command.

```text
BoardWatch.test_busy_before_write_keeps_draft_until_deliberate_submission
```
