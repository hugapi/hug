# Copy, rename or remove a page

Suppose you want to try a different table on the archive in
[the two-page board](authored-app.md). An editor can propose a copy
called `history` at `/history`. The original `/archive` stays available.
Both pages use the existing reader and the same database.

**Copying a page can expose another way to write data.** A copied form
calls the same handler. A copied actor guard still calls the same
provider. Check permissions and any proxy rules at the new path before
running it. For a move without a second address, use a
[route change](route-changes.md).

## Editor workflow

Pass a `Workspace` containing the current entry file, sibling sources,
templates and tests to one of the Rust functions in `hug_author`.

```rust
let copy = duplicate_page(&files, "app.py", "archive", "history", "/history")?;
```

Show the exact diff and `copy.review`. Only the entry file changes.
The copy follows the original declaration and retains its layout,
event links and provider. Check the new page and its existing handlers
independently. The library never runs or saves the application.

After saving and reopening the workspace, an editor can propose removing
the original page.

```rust
let removal = remove_page(&files, "app.py", "archive")?;
```

Removal leaves the shared functions, imports, providers, stored data and
comments outside the declaration in place. It adds no redirect. Before
saving either proposal, verify the source revision and require the
developer to approve the change.

## Rename the Python function and keep its address

Pass `rename_page(&files, "app.py", "archive", "history")` to propose
changing only the name after `def`. Readers can still visit `/archive`.
The URL and provider are unchanged. Python clients that import the old
name would break, so the proposal stops on possible references.

Call `page_references(&files, "app.py", "archive")` to help a developer
navigate to those uses. Each result gives a workspace path, one-based
line number, a half-open UTF-8 byte span in that exact buffer and the
kind of match. Python treats some spellings as the same identifier.
For example, `Key` and `Key` collide. The span points to the original
spelling. Wildcard imports and dynamic lookups need manual review.
Neither operation rewrites another file.

## When the proposal stops

- Choose a standalone entry file with a direct, literal `@hug.page`
  declaration. The page must return a fully understood component tree.
  The supported guard uses `provide={"_actor": identify}` with
  `def archive(*, _actor)`. A named provider can enforce access before
  the page runs. Keep conditional layouts, templates, computed providers
  and application logic in Python.
- A copy needs an unused public Python name and an
  [unoccupied route](routes.md).
- Removal requires another HTTP registration. CLI commands and asset
  mounts alone do not count. Possible links, Python references or
  wildcard imports in the supplied workspace stop removal for review.
  Unrelated names can match. The checks can miss dynamically constructed
  references, external callers or files outside that workspace. Review
  those manually before retiring a route.
