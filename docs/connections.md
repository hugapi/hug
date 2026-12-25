# Refresh a table after a successful form submission

On the [message board](2.-message-board.md), submitting a post refreshes
the list in the same browser. The table also polls every 30 seconds to
pick up posts from other users. These are separate decisions. Removing
`refresh_on=composer.success` leaves the polling interval in place.

## Ask for a specific edit

An editor can use `hug_author::connect` on a snapshot of a standalone
Python file and its sibling modules. Select the page by function name
and the table by its zero-based path in the current layout. In the board's
column, the heading is child 0, the form is child 1, and the table is
child 2. A nested path like `&[1, 0]` selects the first child of the
second group. The root itself has path `&[]`.

```rust
use hug_author::{connect, Workspace};

let files = Workspace::from([("board.py".into(), board_source)]);
let proposal = connect(&files, "board.py", "home", &[2], None)?;
```

Here `board_source` is the original UTF-8 file as a Rust `String`. The
example uses `?` in a function returning `Result<_, Vec<String>>`. Pass
`None` to disconnect, or `Some("composer")` to add or change a link.
Choose the form's local Python variable. The editor supplies neither a
call expression nor a handler name. The proposal contains a draft of the
one changed file, reparsed layouts and review notes.

1. Display the exact Python diff. Check that the reader is safe to run
   again and that it still enforces the intended access rules.
2. Require an explicit save. Compare all source revisions with the
   original snapshot first. If a file changed, reload the layout and
   have the developer select the table again.
3. Merge the proposed file into the snapshot and reparse before the next
   edit. Keep the original bytes for undo. A later connection can have
   different formatting or argument order.

## What stays unchanged

The edit targets a single literal `hug.table` call. Reassigning a link
changes only the form identifier. Disconnecting it removes the argument
and a separator, preserving neighboring comments. A comment embedded
inside the expression blocks deletion. Unrelated files, code, labels,
columns, permissions and polling settings stay unchanged. The operation
never runs Python, calls a reader, saves a file or connects one write to
another.

When [two forms call the same function](repeated-forms.md), select the
specific local form name. Give both forms distinct keys if they share a
parent namespace. A keyed row or column creates a new namespace.

Use Python directly for dynamic layouts,
conflicting keys and tables using `invalidate_on`. A form must already
appear on the same page and be defined before the table call uses it.
The operation rejects missing or ambiguous bindings and no-op changes.
Run `cargo test -p hug-author --test connect` for the board example,
imported controls and exact-source round trips.

## Keep a provider attached

For a saved guarded page, inspect `hug_source::pages_with_actor_in_workspace`
and review the referenced provider and its source. Pass that provider as
an additional final `&Target` argument to `hug_author::connect_with_actor`.
It checks the selected name and source path before and after the edit.
If either differs or the layout becomes opaque, stop and reload the
sources. The ordinary `connect` operation rejects guarded layouts.
