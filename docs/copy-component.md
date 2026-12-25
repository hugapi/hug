# Copy a form and its results together

A desk page can have two independent forms for the same operation. Each
copy should refresh its own results. Put the related controls in a group.

```python
@hug.page("/")
def home():
    editor = hug.form(save)
    return hug.row(
        hug.column(editor, hug.table(recent, columns=["text"], refresh_on=editor.success)),
    )
```

Given the full module including `save` and `recent`, an editor can propose
a sibling at gap 1. Both paths refer to the same original snapshot.

```rust
let proposal = hug_author::copy_component(
    &files, "app.py", "home", &[0], &[], 1, None,
)?;
```

Look for a second form named `editor_copy` and a second column with
`key="column_copy"`. The new table listens to `editor_copy.success`.
The original stays linked to `editor.success`. The two forms still call
the same Python function. The columns separate component state and
feedback. They provide no separation of stored data or user permissions.

- Check the proposed Python and review each extra read. Polling on both
  tables can double the work. [Adjust the interval](table-options.md) on
  the copy if necessary.
- Copy a linked reader with its writer. Copying only a writer leaves
  existing readers connected to the original. A repeated control may
  need its current implicit key written out at the destination.
- Copying a [section call](section-arguments.md) keeps the shared function
  and duplicates its literal arguments. To share a group of text for the
  first time, [extract a helper](extract-section.md).
- Supply the reviewed request provider as the final argument for a guarded
  page. Copying stays within that page. Opaque components and stale
  providers block the edit.

The planner never calls a handler or saves the proposal. Compare against
the original files before applying the edit. If anything changed, reopen
the page and reselect both the source and the destination.
