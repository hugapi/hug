# Editing a hug presentation file

hug designer changes the same sibling `file.hug.toml` used by
[hug](../../docs/presentation.md). Your Python stays untouched. Open a
function from `file.py`, review the proposed changes and save explicitly.
You can inspect the result without importing the application.

```sh
hug inspect calculate_shipping --presentation
hug ui --preview calculate_shipping
```

## What gets written

- The document contains display choices for the selected function.
  Other functions keep their original settings. Changed strings may
  switch quoting style. Existing line endings and the presence or
  absence of a final newline are preserved when the document allows it.
- Resetting a setting removes its key. Resetting the last setting removes
  the corresponding table. Comments on removed items become standalone
  lines at the end of the file. Review any notes attached to a reordered
  list because the notes stay with their positions.
- An empty result leaves an empty settings file. A project with no
  settings file and no edits stays that way. An empty file and an absent
  one both render with hug defaults.
- Use a regular, writable UTF-8 file no larger than 64 KiB. Mixed line
  endings and interleaved dotted keys can prevent a faithful round trip.
  If hug designer refuses a layout, edit it by hand and reopen the form.

## Resolving conflicts

A revision covers the selected source and the complete settings file,
including comments, unrelated functions and whether the file exists.
Changing either file invalidates the old review. Preserve your draft,
compare with disk and reapply any intended changes to a fresh view. Two
editors saving the same revision must review again after the first save.
A busy directory can be retried once the other save finishes.

## If one save stops partway through

On start and [Refresh list](rescan.md), hug designer reports regular files
named `.guibuilder-<id>.tmp` in the selected project. The identifier has
32 hexadecimal digits. A file with this name may contain an incomplete
proposal, a complete draft or a displaced original. It could also have
been placed there by another program. hug designer lists relative paths
and leaves these files untouched.

An active save can briefly create the same kind of file. Let the save
finish and refresh the list before taking action. A remaining marker
blocks writes and new local runs. A directory launch includes nested
project folders. A file or function launch checks its containing folder.
The writer checks the destination directory again under its lock.
An existing local worker requires a separate stop.

1. Stop the application and other writers. Back up the entire folder,
   including hidden files, to private storage outside the project. Keep
   the backup out of version control, issue reports and deployments.
2. Check for symbolic links, unexpected owners or unusual permissions
   before opening any recovery file. Inspect a trusted copy as text.
   Never run it. Compare the affected Python and companion files against
   your version history, editor backups and the changes you reviewed.
3. Decide which edits to keep. The temporary name does not identify a
   destination or tell you which version is newer. On Linux and macOS
   a concurrent edit can leave the **reviewed file already in place**
   and the hand edit in the temporary file. Preserve both versions and
   reconcile them in your text editor. Check every intended change.
4. After verifying the result, move the remaining temporary file out of
   the project into private storage. Reopen the project, inspect the
   current preview and review any further edits before saving again.

A `.guibuilder-<id>.recovery` directory requires the
[grouped save procedure](transaction.md#if-a-save-stops-partway-through).
Older builds on platforms without Unix staging could use unmarked
temporary files. Inspect those directories manually after a crash.

## Implementation and evidence

[The storage module](../src/storage.rs) receives a canonical source path
from discovery. It edits a TOML syntax tree for one function. hug validates
the original and proposed documents. The editor binds its review to the
revision and the proposed bytes. On save the server stages and syncs those
bytes, then rereads both files under a lock before publishing.

On Unix, each directory component and the files are opened without
following symbolic links. Writes use the original directory descriptor.
The companion must have one hard link. Saves take an advisory directory
lock and sync the directory after replacement. A new inode is created
with owner-only access, including when replacing an existing file.
Shared permissions, custom ACLs, ownership and other metadata can change.
Linux and macOS use exclusive creation or atomic exchange. Filesystems
without those operations may refuse saves. Other Unix systems use a hard
link for creation and ordinary rename for replacement.

Windows uses a create-new, delete-on-close lock, refuses final reparse
points and stages a temporary file in the same directory. Windows and
other systems without exchange lack displaced-file recovery for outside
writes in the last instant. Windows parent directory substitution and
power-loss recovery still need independent verification. No platform
commits the Python file and its settings as a single transaction. Work
in a local project directory where other writers are trusted.

Run the tests from `designer/`.

```sh
cargo test --locked storage::tests
```

The Linux tests exercise actual hug reopening, inline tables, quoted
paths, comments, conflicts, linked files, directory replacement,
competing saves and an external edit just after the final comparison.
During a real staged save, a child process exits after sync but before
replacement. The parent checks that the original is intact and the
stage blocks another write until moved to a backup. A process exit does not simulate
power loss. Other platforms require their own runs.

Run the [installed recovery checks](../tests/test_recovery_runtime.py)
with the [paired environment](runtime.md) from the checkout root.

```sh
"$CHECK/both/bin/python" -IB designer/tests/test_recovery_runtime.py -v
```

The checks use synthetic markers, including invalid bytes. They cover
reopening, scope, a stale review, an external title change, recovery
and retry, a blocked layout save and a refused approved launch.

## Scoped layout writes

The [page edit extension to HOPE 313](https://github.com/hugapi/HOPE/blob/087fbe4c9665e737840cbda24aefd98b1ce7b3f0/all/HOPE-313--Visual-Interface-Authoring.md)
allows a separate [reviewed page workflow](layout.md). The editor first
checks a snapshot of both files. Only Rust computes a replacement range
from the selected page. It rejects a whole-file rewrite, reparses each
operation and checks that the protected relationships survive. A save
checks the reviewed digest and the current files again. The same code
handles staging, stale revisions and displaced-file recovery.

Unix tests cover read-only files, multiple hard links, owner-only access
and retaining the owner's executable bit. Check source permissions after a
save if the project is shared. Non-UTF-8 encoding declarations, Windows
permissions and independent review across access boundaries remain open.
