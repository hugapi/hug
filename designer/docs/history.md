# Remember a page creation after closing hug designer

[Grouped saves](transaction.md) provide an in-memory undo proposal. The
[optional history module](../src/history.rs) can also remember one page
creation per project after the editor process exits.

Existing history stays in its current folder. Set `HUG_DESIGNER_HISTORY_DIR`
to that same location or keep the previous `GUIBUILDER_HISTORY_DIR`
setting. The new name takes precedence if both are present.

## Decide whether to keep history

**The record contains authored text.** It can include headings, button
captions, routes, module and function names, field names, selected columns
and connections. A configured page can include a provider choice and
filter field names. The JSON file is private local data in plain text.
Account backups may retain copies. Keep confidential text out of recorded
page choices and keep history disabled on a shared account.

Only an explicit choice to record a page should store these details.
Opening a project, finding a previous record or setting an environment
variable grants no permission to save future choices. Forgetting removes
the local history files for this project. It leaves the application intact.
Moving the project changes its history location, so forget unwanted history
before moving or deleting a project.

A record contains a description of the page and a digest of the expected
change. The application source, TOML files, runtime data and browser
session credentials do not belong in it. Each record is limited to 64 KiB
including metadata. A successful write replaces the previous record for
this project. Interruption can leave one additional incomplete file.

## CLI setup

On Unix, create a dedicated private directory outside your project once.
For example, from the project directory run the following in a POSIX shell.

```sh
mkdir -m 700 "$HOME/.hug-designer-history"
HUG_DESIGNER_HISTORY_DIR="$HOME/.hug-designer-history" hug design .
```

Use the same launch command when returning to the project. Choose an
absolute, canonical location without symbolic links. The environment
variable points the editor at that directory. It does not opt a new page
into history. Recording requires a separate choice on save and applies
to that page and its subsequent undo or redo. The browser cannot select
a storage path.

Open the project containing the page and all the functions it uses. A
launch restricted to a particular file or function can lack enough
information to verify an undo. In that case reopen the complete project.

## Review a change again

Consider a saved `home.py` page that imports `shipping.py`. Undo would
remove `home.py`. Review the full file diff, route, access and effects.
For a removal the notes describe the page you will lose. For a restore
the dialog also shows an inert preview. Acknowledge each new review
before choosing **Remove created file** or **Restore created file**.

If you have added code to that file, undo must stop. If you removed it and
then created a different `home.py`, redo must stop. Replacing a dependency,
changing a companion or upgrading the planner can also prevent a match.
Keep your newer work and review the current source directly.

Before a page creation, removal or restore, hug designer checks direct
module-level Python imports beside the new module. For example, adding
`from home import home as link` in `links.py` blocks removal of `home.py`,
even when you added that import after opening the review dialog. Resolve
the import in Python and review again. A package, native extension or
companion with the same name can also block the operation. Keep sibling
Python files readable and within a combined 16 MiB. Their companions
must also pass the normal [file checks](storage.md). Unrelated sibling
contents stay out of the receipt.

Check callers yourself as well. Incomplete Python syntax, conditional,
function-local and dynamic imports, route links and callers in other
directories can escape the static check. Avoid concurrent external
edits during a save. Other editors can write after the final check.

The caller must follow these steps when offering restart undo or redo.

1. Ask before recording. Use the same trusted, canonical project root
   and a separate, existing private directory selected by the local editor.
2. For a confirmed save with history enabled, call `History::open` before
   the project write and retain that handle until the history update
   finishes. After successful creation, call `History::record` with the
   inverse transaction and original page draft. If recording fails,
   report that the page was already saved. Never retry the application
   write to repair missing history.
3. On reopening, load a `Receipt<Draft>` only for the selected project.
   Version 1 accepts the original public page intent or a configured
   draft with provider and filter choices. Treat either as untrusted.
   Resolve module choices and recheck collisions, routes, incoming
   imports and dependencies.
   Rebuild the candidate with hug's import-free planner. For undo compare
   the generated file with the entire current module. For redo require
   an unused destination.
4. Prepare a new transaction with the same ordered dependencies.
   `Receipt::verify` compares its direction and digest. Stop on any
   mismatch. Present the complete current diff and exposure review,
   release all locks and require a fresh decision. At commit, reopen
   history, verify the receipt and the current project again, then
   keep the same handle through commit and receipt replacement.
   A matching receipt alone never authorizes changes or execution.
5. An explicit opt-in covers subsequent inverses of the same page.
   Recheck the record before each change. Offer `History::forget` to
   revoke it and clear active in-memory history for this project.
   The operation is limited to single-module creation and its inverse.
   Edits to existing handwritten functions and multi-file plans require
   their own review workflows.

## Storage and failure handling

The Unix implementation requires an owner-only directory with mode 0700
outside the project. Files use mode 0600. The filename contains a hash
of the canonical project path. The editor checks ownership, permissions
and single-link regular files through pinned directory handles. A
private stage is synced, renamed under a directory lock and followed
by a directory sync. The current code refuses to enable this feature
on platforms where it cannot verify private storage.

For a creation, undo or redo that records history, hug designer acquires
the session's history mutex, then the private directory lock, then the
project writer lock. Each directory lock fails fast on contention.
Other projects sharing the same private directory may also need to
retry. A competing editor cannot successfully forget the record between
verification and replacement. If **Forget history** reports that another
operation is in progress, wait for it to finish and retry.

The project and private directory can be on different filesystems. A
project write can succeed even if recording history fails. In that case
hug designer reports the saved change and a separate warning. Check the
current source before doing anything else. The session can still have
its own in-memory undo, but you should treat restart history as stale.

Interrupted replacement can leave both an earlier JSON record and a
private `.pending` file. Neither can authorize a restart undo. After
checking the project, explicitly forget history to remove both. If a link
or permissions change prevents removal, inspect the private directory
yourself. Never follow a supplied link. The history files are separate
from [interrupted project saves](transaction.md).

## Evidence

Run `cargo test --locked history::tests` in `designer/`. Seven Linux tests
use hug's page planner and temporary projects. They check undo and redo,
changed inputs, corrupt and oversized records, links, moved directories,
private file modes and deletion. A contention test attempts Forget after
the project commit and before replacing its receipt. A child exits after
syncing a pending receipt. The parent verifies that a fresh session
cannot use the ambiguous state, and that forgetting both files leaves
the saved application untouched.

Use the [installed editor environment](runtime.md) for the
[restart checks](../tests/test_history_runtime.py).

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_history_runtime.py" -v
```

The tests exercise a filtered table after restart and compare its access
notes, preview and exact regenerated Python. They introduce incoming
imports and pending recovery data after review and verify that the file
and private record survive. They also test the scan limit and module
name collisions.

Separate editor processes require new reviews for undo
and redo. The checks cover the catalog, private inputs and limited selections
and confirm that forgetting history in another process invalidates a
pending review. They contend for each directory lock independently.
An interrupted history update leaves the saved page intact, reports a
warning and requires deliberate cleanup. These local API checks do not
establish browser consent, power-loss durability or private storage
support on other platforms.
