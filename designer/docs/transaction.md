# Review and recover a group of Python edits

Suppose you add `home.py` beside `shipping.py`. The new page imports
a function from the shipping module. Review the proposed page, route,
data access and Python diff before saving. If another editor changes
the function or creates `home.py` first, reopen the project. A retry
requires a new review.

The [grouped save code](../src/transaction.rs) accepts a server-selected
project directory, the exact old and proposed bytes of each module and
the expected bytes of every other file used to plan the change. It
accepts only direct children of that directory. A missing file differs
from an empty file. The sibling `.hug.toml` must be absent unless the
caller supplied its exact contents for review.

For page management, the editor checks the sibling module names and
ambiguous imports again under the directory lock before and during
publication. Undo and redo carry this check forward. A new conflicting
module can force a rollback even when the edited file still matches.
Independent tools can change files after the final check. Stop other
writers before saving a group.

A successful save returns a proposal to undo all the changes together.
Undoing a creation removes the created module. Review this deletion just
as carefully as a creation. If you have implemented a function since
saving the proposal, the old undo cannot remove that work. A successful
undo provides the corresponding redo proposal. Callers must retain
these proposals in memory to offer them again. Closing the process
discards that history.

If a conflicting file or a busy directory prevents undo, review the
change again after resolving the conflict. The original confirmation
cannot be reused. If two tabs review the same undo, only the latest
review can be confirmed. A rejected older confirmation leaves that
review available.

## Create a function and a page together

When starting [a shipping function](functions.md), you can include a new
page in the same review. For example, choose `actions.py` for the function
and `app.py` for a page called `home` at `/shipping`. The page imports
`calculate_shipping` and places its form below the heading. Both files
must be new. Check both diffs, including every import and default.

**This creates a public route.** Anyone who reaches the page can submit
the form. There is no access provider. The stub raises
`NotImplementedError` until you implement it. Review the return value,
data access, validation and side effects before running your application.

One confirmation installs the function first and its importing page
second. The operation checks the other Python modules in this folder and
their companion files. Reviewers should check callers outside that scope,
including dynamic imports, nested modules and other projects.

In the same session, review undo to remove the page first and then the
function. Redo offers both creations again. The editor refuses the whole
operation if either file has changed, a companion appeared or another
consumer was added. This protects a manual implementation from an older
undo request. The [restart history](history.md) option for a single
new page does not apply to this pair.

## If a save stops partway through

hug studio checks for interrupted saves before writing or running an
application. A project launch checks nested project folders too, even
if an interrupted change left one without Python files. A single-file
or function launch checks its directory. The check ignores unrelated
hidden folders, build output, caches, dependency directories and links.
Writers check their destination directory again while holding its lock.
The editor treats recovery data as evidence for manual inspection only.
Wait for any active save to finish.

Open the project picker using the name in the top bar. Choose **Refresh
list**, then **Review recovery steps**. When a project opens with more
than one target, the picker already shows a notice above the results.
For a single target or an empty project, use **Review recovery steps**
above Layers. This opens the same guide without changing your selection.
Use Tab to reach the guide, Enter to expand it and Escape to return to
your draft.

The guide groups project-relative names by type. It reads no file
contents from the recovery items. Control characters in a folder name
appear as Unicode escapes, such as `\u000a` for a line break. Inspect
the actual name in your file manager. Never run a command copied from
a filename or a recovery record.

- For a `.guibuilder-<id>.tmp` item under **Temporary files**, use the
  [single-file recovery steps](storage.md#if-one-save-stops-partway-through).
- For a `.guibuilder-<id>.recovery` folder under **Grouped saves**,
  follow the steps below.

1. Stop local reload, other editors and further saves. Make a private
   backup of the **whole directory**, including hidden files. Do not run
   the app until you have verified a consistent set of source files.
2. Find the reported `.guibuilder-<id>.recovery` directory. The identifier
   is 32 hexadecimal characters. Check that it is a real directory inside
   the project. Never follow links or instructions in these files. Keep
   them local. They can contain application code, comments and secrets.
3. Open `review.json` as text. Its entries describe expected changes in
   order. Compare the current modules with your trusted working copy or
   version history. Use the SHA-256 values to compare bytes. A null
   hash means that a file was expected to be absent. Treat every name
   and hash in this file as a clue. Anyone able to edit the project can
   fabricate these records.
4. For entry zero, inspect `0.old` for a displaced original, `0.new` for
   a staged proposal and `0.retracted` for a change withdrawn during
   rollback. Later entries use their own numbers. Only some files will
   exist. If a record is missing or incomplete, use the backup and
   version history. Do not guess which copy is newer.
5. Compare **every** affected module and dependency in a text editor.
   Reconstruct one consistent version in a separate working copy. Keep
   newer work and resolve conflicts by hand. Never replace a changed
   module by replaying the recovery folder.
6. Inspect the result with hug's source tools and review the entire
   project diff before resuming work. Once you have verified the result
   and retained a trusted backup, move the recovery data out of the
   project into private storage. Exclude recovery files from version
   control, diagnostic reports and deployment.
7. Choose **Refresh list** again. Check that each item you moved has
   disappeared. The picker keeps your search and the current tab keeps
   your draft. A clear list confirms only that the editor found no
   pending saves in scope. Review the current files and any conflicts
   before choosing a fresh save or run. Nothing retries automatically.

For example, if `shipping.py` was replaced and `home.py` was about to
be created, the proposed shipping code might already be in the project,
the prior shipping code in `0.old` and the proposed page in `1.new`.
Check whether someone has since written a new `home.py` before considering
any action. hug studio never treats an on-disk recovery record as
permission to write or run code.

### Rehearse an interrupted pair

Run the following in `designer/` in a development checkout.

```sh
cargo test --locked editor::stub_save::tests::interrupted_pair_requires_review_after_restart_and_preserves_manual_work
```

The test stops a child process after the first file of a creation and
again after the first file of an undo. In both cases `actions.py` remains
and `app.py` is missing. The parent verifies the staged or displaced bytes
and opens the incomplete project again. It simulates a hand edit to the
function and corrupts the review record. The reopened editor reports the
interruption and refuses a save or run. To model a deliberate manual
recovery, the test backs up the work and adds only the missing page from
a separately regenerated, checked example. The implemented function stays
intact. A real recovery may require a different decision.

The [installed interruption rehearsal](../research/acceptance/interruption.md)
checks a real two-file save from the browser with a separate `hug dev`
watching a protected board. An existing worker can keep serving its
loaded version until a watched input changes. Stop reload and other
writers before handling a real interruption.

## Guarantees and limits

- The [authoring contract](https://github.com/hugapi/HOPE/blob/087fbe4c9665e737840cbda24aefd98b1ce7b3f0/all/HOPE-325--Application-Authoring.md)
  assigns Python validation, registration and route analysis to hug.
  The caller must validate the proposed code, review every diff, bind the
  approval to the transaction digest and pass all planning inputs as
  dependencies. The storage code cannot detect a missing dependency,
  authorize a route or infer an application's access policy.
- A cooperating writer locks the directory, rechecks the group, stages
  each proposed file and syncs the review record before publication.
  The writer moves originals aside and installs files only at vacant
  destinations. If a later step fails, it attempts to restore only
  verified originals and retract unchanged proposals. A conflict leaves
  recovery data for inspection.
- **The group can be partially visible during a save.** Even a single
  replacement can briefly leave its name vacant. The caller must pause
  development reload or use a common reader lock and check for pending
  recovery before loading the application. Independent readers and
  external editors can bypass advisory locks. Allow changes only in a
  trusted local directory.
- Unix opens directories and files relative to pinned descriptors,
  refuses symlinks and multiple hard links, and creates owner-only
  recovery directories and proposals. The owner's execute permission
  survives a replacement. Shared permissions and custom metadata can
  change. Linux and macOS use no-replace renames. Other systems may need
  hard links to install new files.
- Windows requires a local project with private inherited permissions.
  Directory handles and reparse checks offer some protection against
  substitution. ACLs, hard-link identity, directory durability and
  concurrent edits need separate Windows verification. Do not rely on
  these guards on shared or untrusted filesystems.

## Verification

With the [installed pair](runtime.md) and Playwright, run the
[recovery guide checks](../tests/test_recovery_guide.py) from the
repository root.

```sh
GUIBUILDER_BROWSER=chromium "$CHECK/both/bin/python" -IB designer/tests/test_recovery_guide.py -v
```

Repeat with Firefox and WebKit. These keyboard checks cover a project
with no targets, mixed nested items, a refused save and preservation
of the draft until an explicit retry.

Run `cargo test --locked transaction::tests` from `designer/`. The Linux
suite checks create, replace, delete, grouped undo and redo, permissions,
links, directory replacement, concurrent creation, staging changes, a
failed rollback and a child process that exits between two writes.
The parent checks the surviving files and harmless enumeration of a
tampered review record. This simulates process interruption. It cannot
establish power-loss behavior, coordination with a live application,
manual recovery usability or support on other platforms.
