# Give a form or table a stable key

Before [adding another copy](insert.md) of a component in the same group,
give the original an explicit key. Use the handler name to keep its current
identity. For example, change `editor = hug.form(save)` to
`editor = hug.form(save, key="save")`. Do the same for the original table
if you plan to reuse its reader.

```python
editor = hug.form(save, key="save")
return hug.column(
    editor,
    hug.table(recent, key="recent", columns=["title"], refresh_on=editor.success),
)
```

Each additional placement needs a distinct key. Keep the Python name
`editor` for the original form so its [success event](connections.md)
still refreshes the original table. A keyed row or column adds its own
prefix to a child's identity.

## Review a proposed edit

The Rust authoring API works on a snapshot of source files. The first
child of this column has path `&[0]`. Use `&[]` for a root control.

```rust
let proposal = hug_author::set_component_key(
    &files, "app.py", "home", &[0], "save", None,
)?;
```

For a [guarded page](guarded-layouts.md), supply the reviewed provider
as `Some(&actor)`. The proposal changes the original call, including when
the layout refers to it by name. It leaves the handler, provider, public
fields and event links intact. The editor accepts ASCII letters, digits,
underscores and hyphens. It rejects empty keys, collisions, opaque layouts
and an already explicit identical key.

Changing an identity has consequences for existing users.

- Reload open forms before submitting. Session feedback for the old key
  does not follow the new form. Avoid reassigning old keys to different
  actions while older pages may still be open.
- Review bookmarks and links. A URL with an unknown `cursor.recent`
  receives HTTP 400. Reopen the page without that cursor and use the
  new pagination links.

Review the returned file and notes against the original buffers before
saving. Recompute the proposal if the source has changed. The API runs
no application code and writes no files.
