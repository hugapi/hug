# Review a page with a request provider

When an editor reopens a page, show reviewers which function supplies the
identity and where it is attached. For example, consider this declaration
in `app.py` alongside `auth.py` and `actions.py`.

```python
import hug
from auth import member
from actions import save

@hug.page("/drafts", provide={"_actor": member})
def drafts(*, _actor):
    editor = hug.form(save)
    return hug.column(hug.heading("Drafts"), editor)
```

With a public `def member(request) -> str` and
`def save(title: str, *, _actor: str)`, the form shows only `title`.
A reviewer can jump from `member` in the decorator to its definition in
`auth.py`. Review [how the provider denies access](providers.md) and
whether each reader and writer scopes data to the right account. A provider
that returns a constant string would pass the same source checks.

## For editor integrations

`hug_source::pages_with_actor_in_workspace(path, text, files)` is an
opt-in Rust API. Supply a workspace-relative path, the current UTF-8 draft
and a snapshot of sibling sources. The draft takes precedence over a stored
copy. The inspector reads no files and runs no Python.

Each result pairs a literal `layout` with an `actor`. The actor's
`reference` selects the identifier in the draft. Its `definition` selects
the identifier in `actor.path`, which can be the draft itself. Both spans
use zero-based byte offsets with an exclusive end. Reinspect after edits.

The inspector requires one literal page decorator, the single required
keyword-only `_actor` parameter and an already bound synchronous provider.
It follows direct, unaliased sibling imports. Conditional layouts, computed
provider mappings, unknown actions and ambiguous imports produce no entry.
An omitted page has unknown status. Never infer public access from absence.
The general `pages_in_workspace` inspector keeps these layouts opaque.

## Check who receives the account name

Read `ActorPageLayout.controls` in layout order. There is one entry for
each form or table, even when several placements call the same function.

- `node` gives zero-based child indices. The form above is at `[1]`
  because the heading comes first. A control at the root uses `[]`.
- `kind` is `form` or `table`. A named control records its local
  `binding`, such as `editor`. An inline control has no binding.
- `target` names the action or reader. Jump to `definition` in `path`
  to inspect the function.
- `receives_actor` is true when Hug passes the account as `_actor`.
  A shared function receives no account from this binding. The page
  still checks its provider.

For example, changing `save(title: str, *, _actor: str)` to
`save(title: str)` can leave the form looking identical. Its
`receives_actor` changes from true to false. Compare the reviewed and
current workspace snapshots before saving, including sibling files.
Highlight every affected placement and review whether the change is
intentional. An unchanged signature cannot prove what a function does
with the account.
