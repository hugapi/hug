# Manage pages in a working board

Use the existing [message board](../../examples/board/board.py) to add
an archive, move it and remove it without losing posts. Start from a
disposable copy. From the checkout root, with the paired wheels installed,
run these commands in a POSIX shell.

```sh
DEMO=$(mktemp -d)
cp examples/board/board.py "$DEMO/"
cd "$DEMO"
hug design --web .
```

Open `home`. Save or discard pending edits first. Stop the running
application before changing Python. **Manage page** acts on the selected
page and its module. Check the file and current route every time.

## Add a public archive

1. Choose **Add page to this file**. Use heading **Archive**, page
   function `archive` and route `/archive`. Confirm that the file is
   `board.py` and choose **Create draft**.
2. Add the `recent_posts` table below the heading. Set **Public columns**
   to `text`, choose **Add table** and set **Rows per page** to `5`.
   Leave automatic refresh off.
3. Choose **Review changes**. Expect the following addition. The original
   imports, post writer, SQLite collection and `home` should stay intact.

```python
@hug.page("/archive")
def archive():
    return hug.column(
        hug.heading("Archive"),
        hug.table(recent_posts, columns=["text"], page_size=5),
    )
```

**Anyone who can reach this page can read it.** An added page gets no
access provider automatically. A reader can still access private data
regardless of which columns the page displays. Verify the reader's scope
and the permissions on every writer before acknowledging the review.
For this local example, choose **Save changes**.

Follow [the trusted run guide](run.md) only after reading the whole
application. Post a fictional message at `/`. Open `/archive` in another
session. Expect to see the text without a form or the sender's address.
Stop the app before continuing.

## Change an existing page

Choose **Manage page** on the specified page. Each operation gets its own
**Review change** step. Read the Python diff and **Access and effects**.
Acknowledge the changes and choose **Save page change** only when they
match your intent.

| Page and action | Expected effect |
| --- | --- |
| `archive` → **Change route** → `/history` | The decorator changes. There is no redirect. After restart, `/archive` returns HTTP 404 and `/history` displays the archive. |
| `archive` → **Remove page** | Only the page declaration disappears. The functions and saved messages remain. Verify them at `/` after restart. |
| `home` → **Duplicate page** → `copy_board` at `/copy` | Both pages use the same writer and database. Posting through either changes what the other displays. Check access to the new URL separately. |
| `home` → **Change table refresh** | Select `recent_posts`. Disconnect the success event and save. Reopen and reconnect `composer.success`. The separate 30-second polling interval stays in the source throughout. |
| `home` → **Rename page function** → `desk` | The function name changes. The address stays at `/`. Check imports and callers outside the project before saving. |

The [refresh connection](../../docs/connections.md) asks a reader to run
after a successful submission. Check that it can be called again safely.
With [repeated forms](../../docs/repeated-forms.md), choose the specific
form's success event. Check that the other instance keeps independent
feedback. A [guarded page](creation.md#protect-a-different-page) can show
its provider and permit [display edits](guarded-display.md) while keeping the
access rules in Python. After changing an event, renaming or
copying, compare the provider name and source with the original. Check
access with allowed and denied requests. Leave custom logic and computed
permissions in Python.

## Change a protected page

With a guarded page open, note the **Identity provider** and **Provider
source** before editing. Suppose the same `save` function appears above
and below a table called `summary`. A form's success event refers to
one placement. The page can have two independent submission results.

1. Choose **Manage page** and **Change table refresh**. Select `summary`
   and change **Refresh after** from the first form to the second.
   For forms inserted through the palette this can mean changing
   `save_form.success` to `save_form_2.success`. Use the names displayed
   for your page.
2. Review the change. Check that `provide={"_actor": identify}` is still
   attached and that only the event reference changed in the table.
   Save and check the reader's **Account** setting. A shared function
   must be suitable for everyone admitted to the page.
3. Choose **Manage page** and **Rename page function**. Enter `desk` in
   **New page function**. The diff should change `def home(*, _actor)` to
   `def desk(*, _actor)` with the same URL and provider. Check for direct
   Python references and imports outside the editor's search.
4. Reopen `desk`. Verify the provider location. In a trusted test environment,
   confirm that unauthorized access still fails and the second form's
   successful submission refreshes the intended table.

A separate Chromium keyboard rehearsal on the
[protected-page build](creation.md#protect-a-different-page) selected an
existing provider and placed the same action twice. Reconnecting the table
and renaming the page kept the original provider. The test project showed
no import or reader markers. The [runtime tests](../tests/test_actor_runtime.py)
then check access and the selected form's refresh on matching fixtures.

## Undo a saved page change

Stay in the editor session. Choose **Undo page change** to inspect the
reverse diff. Check which routes and permissions will be restored, then
acknowledge and confirm. **Redo page change** offers another review in
the opposite direction. Undoing the removal of the archive restores the
page, including its address. These changes leave the posts in SQLite.

The editor keeps one management change in memory. Saving another
management change replaces that choice. Opening a newer review in
another tab can invalidate an older confirmation. This history ends
with the editor process. Keep your own source history for longer work.
[Creating a new module](creation.md) has a separate history control.

## Resolve a conflict

- An address can be taken by another GET or POST handler or an asset
  mount in this module. Choose a free [route](../../docs/routes.md) and a
  distinct Python name. Keep at least one HTTP registration in the file.
- Check [references to the old address](../../docs/route-changes.md)
  before moving or removing a page. The measured editor checks sibling
  Python files. A direct Python reference blocked removal in our test.
  An `index.html` link to `/archive` did not block it. Check templates, nested
  modules, documentation, computed paths, clients and proxy rules yourself.
- If a second editor changes Python or a presentation companion, compare
  the files, reopen the current page and make a fresh proposal. If the
  process stopped halfway through a write, follow the [grouped save
  recovery guide](transaction.md) before running the project.

## Repeat the installed checks

Use the [paired environments](runtime.md). Keep `ROOT` and `CHECK` from
that setup.

```sh
unset GUIBUILDER_BIN
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_manage_runtime.py" -v
```

The [driver](../tests/test_manage_runtime.py) replays each reviewed diff
against the original bytes. It compares the result, the saved file and
an independently specified Python fixture. It checks runtime registrations
with `hug inspect --runtime board.py --json` before serving those verified
fixtures with hug alone. One test starts the board through the editor
and verifies that a running app blocks a route change.
A test-only actor provider exercises denied reads and writes, authorized
submission, protected moves and shared records after copying. Copying
and removing pages also exercise undo, redo and stale reviews.

All nine tests passed on 25 December 2026 with CPython 3.12.16 on Linux
x86-64, hug revision `9a4aa648` and the following wheels.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `86c5b15cd5013e9a70db998914db2fa907fe5d1de2e9f4d48ad7f920c365f2ab` |
| hug-studio 0.1.0a1 | `0d27d0b691badb6b1bcb245be5ad4b131496786667f6c4e384ed46da9c295085` |

A separate Chromium rehearsal on this pair used the keyboard to attach
the archive shown above, move it, remove it, undo and redo the removal,
disconnect and reconnect the refresh event and duplicate the board. The
archive matched the test fixture byte for byte. These checks leave timed
polling and human completion time unmeasured.
