# One local board in two windows

A desktop user and a browser user can work against the same local
[board](../examples/board/board.py). Launch both from the same directory
so the relative path `board.sqlite3` resolves to the same database.
Use fictional addresses and a fresh directory. The example is public
and has no sign-in or per-user access policy.

In one terminal run `hug dev board.py` and open its loopback URL. In a
second terminal run `hug ui --native board.py` with the
[native extra](../docs/installation.md#add-just-the-features-you-use)
installed. Start typing a draft in one window and post from the other.
The submitting window updates its own table on success. The second
window can use **Refresh** or wait for the example's 30-second poll.
On an older page, **Refresh** keeps that page. Choose **Newest** to see
new messages.

## Repeat the isolated trial

Use a checkout with a matching installed wheel, PySide6, Playwright and
a headless Chromium installation. From the repository root run the
following in a POSIX shell.

```sh
HUG_COEXISTENCE=1 python -IB -m unittest discover -s tests -p test_desktop_coexistence.py -v
```

Set `HUG_BROWSER=firefox` or `HUG_BROWSER=webkit` to exercise another
installed Playwright browser. When Qt is in a separate environment,
set `HUG_QT_PYTHON` to its absolute Python executable with the same Hug
wheel installed. The test is opt-in because it needs both optional toolkits.

Each test (`7d29a570:tests/test_desktop_coexistence.py`) copies the board into
a separate temporary project. The native CLI and the local web server
run in separate processes. Qt uses its offscreen platform and the
browser runs headless. Small files signal readiness and progress.
Both clients read the messages from the application store.

## Keyboard refresh and stable paging

The first trial sets the page size to one and removes polling. This
makes a missing success connection visible.

1. Seed **First seed** and **Second seed** through the CLI. In the browser
   move to the older row and enter a draft.
2. Submit **From desktop** using Space. Check the linked table updates,
   the address remains and focus returns to the cleared text field.
   Move to the older row and start another draft.
3. In the browser press Enter on **Refresh**. Check the cursor URL and
   first seed. **Newest** shows the desktop post. Submit the retained
   **From browser** draft once and check the linked update and focus.
4. In Qt refresh the older page. It still shows the second seed.
   **Newest** shows the browser post. The native draft and address remain.
5. Read the store through `hug run recent_posts --limit 100`. Require
   exactly four messages in newest-first order. Both tables show Created
   and Text. Each CLI row has only `created` and `text`. The example
   still stores addresses locally.

## Overlapping submissions and automatic polling

The second trial runs on POSIX. It uses the original page size, removes
`refresh_on` and sets `refresh_every=1`. Each window starts a different
draft in an extra lookup form. Neither submits that form. Both clients
first read the same two seed posts.

After both clients are ready, the test holds a SQLite writer reservation
with `BEGIN IMMEDIATE` on an independent connection. It triggers both
submissions by keyboard. In the temporary project only, the initializer
wraps SQLite connection creation to attach a trace callback. It records
one byte when each application process starts `BEGIN IMMEDIATE`. No SQL,
addresses or post content go into these markers. The test waits for both
attempts, checks that only the seeds have committed, then releases the
reservation. It leaves Hug's connection settings and SQLite timeouts
unchanged.

SQLite serializes the commits. Either post may be newest. Require a
single write attempt per process, one browser POST and exactly one copy
of each new post above the seeds. Both tables must update without user
refresh. The browser also has to complete a successful table request.
Both windows retain their lookup drafts, their email values and focus on
the cleared message field.

The installed Linux Hug 3.0.0a2 development build passed both sequences
with Chromium, Firefox and WebKit, each paired with PySide6 6.11.2.
This is a short local lock overlap. It does not measure throughput,
exercise a lock timeout or test cross-machine sharing or protected accounts.
