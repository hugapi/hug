# From a ticket to a workshop journal

In the beta terminal, run one command at a time with fictional data.
Parentheses return you to this directory. Close windows or press Ctrl+C
to stop a server.

```bash
cd "$HUG_BETA_HOME/projects/workshop"
```

## Three minutes with the journal

1. Run `(cd journal && hug ui --flutter file.py)`. Choose **Sand**, quantity **2**,
   note **Birch**. Leave **Minutes ago** at zero and press **Record activity**.
   SQLite stores occurrence and recording times in UTC. The table shows
   local occurrence time.
2. Choose **Edit entry 1** on the row. Flutter copies quantity **2** into
   **New quantity**. Enter **4** and submit. The same row advances one
   revision. To see a conflict, select the same entry in two windows
   before saving. Try **5** in the second window after saving **4** in
   the first. Refresh and compare the latest value with your draft.
   Earlier copies and semantic HTML require entering the ID and revision
   by hand.
3. Close the window. Run `(cd journal && hug web file.py)`. Check that
   the correction survived. Stop the server, then run
   `(cd journal && hug web review)`. Choose the occurrence date and enter
   **Sand** exactly, or leave **Task** blank for every task.

For today's Sand totals run
`(cd journal && hug run review "$(date +%F)" --task Sand)`.
The report uses this computer's local midnight up to the next midnight,
excluding the endpoint. It can scan the full log. Each page is a separate
read, so concurrent changes can affect totals.

## See what each step costs

Each folder stands alone. The counts cover top-level functions, classes and
nonblank lines in `file.py`, including imports and decorators. The last row
counts the optional second file by itself.

| Folder or file | Functions | Classes | Lines | New decisions |
| --- | ---: | ---: | ---: | --- |
| label | 1 | 0 | 2 | Accept literal text and format a ticket |
| typed | 1 | 0 | 3 | Choose tasks with `Literal`, default quantity to one |
| bounded | 1 | 0 | 6 | Require a positive quantity and specify an expected result |
| remember | 1 | 1 | 24 | Replace the ticket with a dataclass, timestamps, optional note and explicit SQLite insert |
| history | 3 | 1 | 38 | Compose a page, choose visible columns, page size and refresh after saving |
| journal | 5 | 1 | 66 | Show IDs and revisions, format local time, limit edits to quantity and refresh after either action |
| journal/review.py | 1 | 0 | 29 | Reuse the collection, filter a day and sum across pages |

In the journal, `item.row("task", "quantity", "note", with_revision=True,
local_time=local_time)` selects three stored fields, the observed entry ID
and revision, and a formatted time. The table omits the raw recording timestamp.
The shared example below uses the same pattern with `page.map` to keep
the cursor without rebuilding a page by hand.

Try **007** in the first form. Inspect the next layout without imports.
Read the Birch example, then run it.

```bash
(cd label && hug ui ticket)
(cd typed && hug inspect file.py --layout)
(cd bounded && hug inspect ticket --examples && hug test ticket --example Birch)
diff -u typed/file.py bounded/file.py
diff -u history/file.py journal/file.py
```

A diff exits with status 1 when it finds changes. Each database belongs to
the working directory. The following commands use separate histories.

```bash
(cd remember && hug run record Sand --quantity 2 --note Birch --minutes-ago 30)
(cd history && hug web file.py)
```

## Make and reverse one change

In `journal/file.py`, change the task choices to
`Literal["Cut", "Sand", "Paint", "Polish"]`.
Run `(cd journal && hug check --strict file.py && hug run record Polish)`.
Remove the choice and reopen. The saved row remains because the stored
task is a string. Changing the dataclass fields requires a migration.

After saving a row, make a private backup. The second command makes a
separate recovery copy. Both require unused filenames and hard-link support.

```bash
(cd journal && python -c 'from hug import store; store.sqlite("workshop.sqlite3").backup("before.sqlite3")')
(cd journal && python -c 'from hug import store; store.sqlite("before.sqlite3").backup("recovered.sqlite3")')
```

Stop all writers, discard pending edits and point the collection in
`journal/file.py` at `recovered.sqlite3`. Reopen and verify rows before
writing. Restore the original filename to switch back. Backups contain
private fields too. Keep them outside public directories.

## Two other experiments

- `(cd quick && hug ui file.py)` records one piece per press. If a response
  is lost, refresh before pressing again. These examples do not deduplicate
  new submissions. Only corrections check the revision.
- `(cd shared && python trial.py)` starts a temporary loopback server.
  Two fictional members can read and edit the same notes. It checks
  attribution, conflicts, revocation, restart and expiry, then removes
  its temporary data. Membership is checked per request. The other
  examples have no login. None provides remote sync or phone deployment.
