# From Python functions to a page

The experimental `hug-author` Rust crate plans a page without importing
the application. hug designer owns selection, review, saving and trusted
execution. The examples below exercise the shared planner directly.
The normal Python worker runs its output without hug designer.

## Try both directions

From a checkout with Rust and the matching Hug development wheel, inspect
the proposed files on stdout. Neither command saves a project.

```sh
cargo run --locked -q -p hug-author --example author_fixture -- board < examples/board/board.py
cargo run --locked -q -p hug-author --example author_fixture -- shipping
```

The first result contains a new `app.py` beside the existing board.
The selected form clears and focuses only the text field. Its success
refreshes a reader with two public columns. [Examine the registration
and access decisions](authored-app.md) before running it.

The second starts with controls, proposes a [typed function](stubs.md)
and imports it into a page. The function raises `NotImplementedError`
until you implement the formula. No placeholder claims to have saved data.
Exercise both workflows against an installed wheel in temporary projects.

```sh
cargo build --locked -p hug-author --example author_fixture
HUG_AUTHOR_FIXTURE="$PWD/target/debug/examples/author_fixture" \
  python -IB -m unittest discover -s tests -p test_generated_app.py -v
```

The Ubuntu wheel job also checks copied groups against the installed
worker. The two tables use the same reader. Each form must refresh its own
copy, pagination must preserve the other cursor and both tables must
recheck the current account. To reproduce this check separately, run

```sh
cargo build --locked -p hug-author --example repeated_tables
HUG_REPEATED_TABLES_FIXTURE="$PWD/target/debug/examples/repeated_tables" \
  python -IB -m unittest discover -s tests -p test_generated_repeated_tables.py -v
```

## Editor contract

Build a `Workspace` from exact UTF-8 text keyed by project-relative names.
Use `hug_source::symbols_from_text` and [offline suggestions](author-suggestions.md)
to explain the choices. For a new standalone entry point, pass
`Intent::CreatePage` to `hug_author::plan`. A form binds to one public
function in a sibling file. A table names its reader and public columns.
Its optional `refresh_on` contains the chosen local form name. Polling
is explicit. The planner supports distinct local bindings, plain
modules and literal components. Keep unsupported bindings in
Python. The ordinary planner has **no access guard** by default. The developer must
review this choice and the callable's effects before accepting it.

A `Proposal` includes complete candidate files, parsed layouts and review
items. Render each layout with `hug_render::preview::page`. Show the exact
diff, including imports and registration. [Check route conflicts](routes.md)
and [review route moves](route-changes.md). Recheck source and destination
revisions before saving. Treat an existing destination as a conflict.
Running a project executes module-level Python code. Require an explicit
trusted run. A local run never authorizes deployment.

## Add a page to an existing entry point

Use `hug_author::attach_page(&files, &intent)` with an existing file and
the same `Intent::CreatePage` structure. Creation and attachment are
separate choices. The planner refuses an occupied route, including
GET or POST claims from other registration types, and rejects names
that could hide existing references.

The entry needs a direct `import hug` in its opening import block.
Choose functions from the entry itself or sibling modules beside it.
The planner reuses existing imports, inserts missing ones after the
import block and appends the new page. Existing definitions and comments
stay intact. Check the proposed diff and review access for the new page
independently. An access guard on a neighboring page cannot protect it.

Reopen the exact saved sources to [change a success connection](connections.md).
Run `cargo test -p hug-author --test page` to check attachment, stale
inputs, shadowed imports, route conflicts and preservation of CRLF text.

## Choose who can use a page

For an existing access check, present only functions matching
`hug_author::actor_candidate(source, symbol)` from the selected module.
A synchronous `def identify(request) -> str` matches the expected shape.
The developer must verify that it returns an authenticated account and
raises `PermissionError` for denied requests. A matching signature alone
cannot establish either property.

Pass the selected provider as a separate `Target` to
`plan_with_actor(&files, &intent, &provider)` for a new entry or
`attach_with_actor(&files, &intent, &provider)` for an existing one.
Show the resulting imports and registration together.

```python
import hug
from auth import identify
from tasks import save


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    editor = hug.form(save, button="Save task")
    return editor
```

The form action can accept `def save(text: str, *, _actor: str)`.
Hug supplies the actor server-side. Check permissions for the specific
write inside the action. A shared table reader must be safe for every
account admitted to this page. Declare a required `_actor: str`
keyword parameter on a [scoped reader](scoped-readers.md) to receive
the verified identity. Apply the access rule before pagination.

The ordinary layout inspector leaves guarded bodies opaque. Preserve
the original provider during [page management](page-management.md).
Never fall back to a public proposal after a provider error.

## Review a project change

Start with [suggested layouts](proposals.md) for selected functions.
Inspect [import conflicts](origins.md) and the separate events for
[repeated forms](repeated-forms.md). After changing a signature,
[compare both revisions](reconcile.md) to find stale reset and focus
rules before saving.

[Inspect a guarded layout](guarded-layouts.md) with the opt-in projection
before proposing a [connection change](connections.md). Check the
[protected two-table example](guarded-readers.md) for separate write
authorization, reader scope and revocation between requests.

## Continue after reopening the application

[Insert a component](insert.md) into a selected layout. If an action
writes to a collection that a table reads, inspect the
[connection evidence](connection-hints.md) before deciding whether to
refresh that table automatically. If you rename an input in Python,
[repair its reset and focus references](repair.md) separately from any
changes to stored records.

To [remove a control](remove.md), disconnect its events first. Removing
a form leaves the underlying Python function and any other registrations
intact. Permissions remain the responsibility of the application.

Editors scanning a file can call `actor_candidates(path, source)` once
to retrieve candidate names and one-based declaration lines. The chooser
reuses module analysis across matching signatures. It never selects a
provider automatically. Review the definition again if its source changes.
