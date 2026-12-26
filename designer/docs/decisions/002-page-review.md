# 002 · Recheck page ownership and access on every management edit

Accepted for development on 25 December 2026. Revisit when hug can
resolve more forms of registration or the project editor supports
changes spanning package directories.

A user moves the form that writes a note beside a table. The page
requires a request provider, and the table refreshes on the form's
success. The preview can look the same after a colleague changes the
provider, a handler or an import. A screenshot, page name or unchanged
line number cannot establish that the original approval still applies.

## Scope the proposal

The browser submits a selected target, a revision and a typed operation.
For example, a move names a child, a destination group and a gap in the
original layout. The server obtains paths and source bytes from the
project. hug owns the Python syntax, component identities, links and
registration checks. It returns a candidate and review notes without
importing the application. The editor never accepts replacement Python
or user-supplied byte offsets.

[Management](../../src/editor/management.rs) reads direct sibling
Python modules for references and import conflicts, including modules
outside the initial selection. New form and reader selections stay
within the current visible catalog. A page opened on its own cannot
silently add a link to another page in the file. The same filter applies
when a layout save returns the updated page. Existing menu labels and
paths are visitor-visible, even when the destination requires access.

For operations that need the page's provider, first find one direct
registration with known access settings. When it declares a provider,
require hug's guarded layout for that exact page and pass its verified
provider module and function back to hug. A missing guarded layout
can mean unresolved access. Never fall back to editing the page as
public in that case. A new page requires a separate decision about
access. Naming an existing provider also requires a visible target.

Static evidence can establish which definition receives a request or
an account. It cannot establish who is allowed to read a record or
perform a write. Keep those rules in the application. See the
[guarded page rehearsal](../guarded-display.md) for independent runtime
checks, including denial and account isolation.

## Review before changing files

Build each preview from the candidate, including its verified site
settings. Review adds a Python diff and warnings. Save reconstructs the
proposal from current files, checks the submitted digest and requires
acknowledgement. The [transaction](../transaction.md) covers the selected
module, exact proposed bytes, consulted siblings and companion files,
including expected absence. A change to an unrelated sibling may force
a fresh review. This is deliberate because it may have introduced a
new reference. The editor blocks grouped saves during its own local run.
Use a trusted project directory and stop independent reloaders too.

For [field repair](../page-repair.md), the editor also needs an earlier
valid page in the same session. It binds the review to both versions and
a fresh confirmation. A new review retires the previous confirmation
even when the files later contain identical bytes.

## Review the inverse separately

A management save retains one inverse in the editor process. A new
management save replaces it. [Undo and redo](../../src/editor/reversal.rs)
rescan siblings, verify the expected revision and render the exact
candidate with hug. The review identifies links to guarded destinations
that undo would expose again. Each confirmation is valid for the latest
inverse review. A successful change rotates its token and retains the
opposite operation. Restoring a field reference leaves an external Python
rename intact, so the restored page can need further repair.

Catalog indices survive removal. A tab with a retired target receives a
conflict instead of editing another page. This history ends on process
exit. [Optional restart history](../history.md) for creating modules
has a separate scope. A recovery directory is evidence for manual
inspection and grants no permission to overwrite files or run handlers.

Run `cargo test --locked editor::reversal::tests` and
`cargo test --locked editor::site::tests` from `designer/` to exercise
the review boundaries. Also repeat the [installed page checks](../manage.md)
and [field rename checks](../page-repair.md).
