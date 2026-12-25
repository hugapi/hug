# Move a page without rewriting its links

Suppose the archive in [the two-page board](authored-app.md) belongs at
`/history`. An editor can propose this change.

```diff
-@hug.page("/archive")
+@hug.page("/history")
 def archive():
```

The old URL will stop working. The proposal adds no redirect. Update
bookmarks, forms, documentation and any proxy rules separately. Check
access at the new address before making the change live. A rule enforced
by a proxy at `/archive` may not apply at `/history`.

## Review in an editor

Call `hug_author::change_route(&files, "app.py", "archive", "/history")`
with current UTF-8 text in a `Workspace`. Include the other files you
want searched, such as templates and tests. The function reads no files,
imports no code and performs no writes.

- `Proposal.files` contains only the proposed entry file. Only the bytes
  between the original quotes change. Comments, providers, page logic,
  line endings and other declarations stay exactly as written.
- `Proposal.pages` describes the reparsed file. A provider or a template
  can leave the layout read-only even when the address is unambiguous.
- `Proposal.review` lists up to 50 possible references by file and line.
  Plain text can match an unrelated string or miss a computed URL.
  Check external clients as well. No match is rewritten automatically.

Show the diff and require explicit approval. If the source changed,
discard the proposal and recheck the current workspace before saving.
After saving, verify that the old URL has the intended behavior and
test the new one with both authorized and unauthorized callers.

## Verify access before moving a guarded page

For a declaration like `@hug.page("/archive", provide={"_actor": member})`,
include the source that defines `member` in the workspace. The editor
checks the provider binding before and after the route change and names
the provider in the review. Verify its permissions for the new path.
The address change preserves the provider declaration and the page body.

The editor requires a supported [guarded layout](guarded-layouts.md)
with resolved controls. A handwritten literal page may also use `path=`
or omit the provider's return annotation. A computed provider map,
a missing provider definition or a guarded page with conditional layout
logic stops the proposal. Edit those routes in Python. Pages without a
provider may still use a template or a dynamic body.

## When to edit Python directly

Choose a public page in a standalone entry file with a direct
`import hug` and a single `@hug.page` decorator. The address may be
positional or written as `path=`. Use an ordinary single- or double-quoted
path without escapes and literal title or template settings. The proposal stops on ambiguous bindings, conditional
registrations, stacked decorators or [route conflicts](routes.md) in the
entry file. Another module can serve the same path as an independent app.
