# Editing a Hug presentation file

GuiBuilder changes the same sibling `file.hug.toml` used by
[Hug](../../docs/presentation.md). Your Python stays untouched. Open a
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
  one both render with Hug defaults.
- Use a regular, writable UTF-8 file no larger than 64 KiB. Mixed line
  endings and interleaved dotted keys can prevent a faithful round trip.
  If GuiBuilder refuses a layout, edit it by hand and reopen the form.

## Resolving conflicts

A revision covers the selected source and the complete settings file,
including comments, unrelated functions and whether the file exists.
Changing either file invalidates the old review. Preserve your draft,
compare with disk and reapply any intended changes to a fresh view. Two
editors saving the same revision must review again after the first save.
A busy directory can be retried once the other save finishes.

On Linux and macOS, an external editor can still write between the last
comparison and atomic replacement. GuiBuilder checks the displaced bytes.
If they differ it reports the name of the hidden recovery file. **The
reviewed file is already visible in this case.** Compare those two files
before continuing. After any interruption inspect the sibling TOML and
any hidden `.guibuilder-*.tmp` files locally. They can contain drafts or
previous settings. Do not commit recovery files or share them as logs.

## Implementation and evidence

[The storage module](../src/storage.rs) receives a canonical source path
from discovery. It edits a TOML syntax tree for one function. Hug validates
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

The Linux tests exercise actual Hug reopening, inline tables, quoted
paths, comments, conflicts, linked files, directory replacement,
competing saves, an external edit just after the final comparison and a
subprocess exiting after sync but before replacement. A process exit
does not simulate power loss. Other platforms require their own runs.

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
