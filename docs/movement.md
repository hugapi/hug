# Move a control between groups

A page can place its form beside an explanation and show the results
in a separate column. To put the results above the form instead,
move the form reference. Keep the writer, reader and event subscription.

For example, consider this page in `app.py` next to the
[board example](2.-message-board.md).

```python
import hug
from board import create_post, recent_posts

@hug.page("/")
def home():
    editor = hug.form(create_post)
    feed = hug.table(recent_posts, columns=["text"], refresh_on=editor.success)
    return hug.column(
        hug.row(editor, hug.text("Share an update")),
        hug.column(hug.heading("Recent posts"), feed),
    )
```

An editor can propose the move with the Rust authoring API.

```rust
let proposal = hug_author::move_component(
    &files, "app.py", "home", &[0, 0], &[1], 2, None,
)?;
```

Pass the exact current files in a `Workspace`. The caller returns
`Result<_, Vec<String>>`. Both paths and the gap refer to the **original**
layout. The form is the first child of the first row, at `[0, 0]`.
The second group is at `[1]`. Gap 2 follows both of its children.
Only the placement changes.

```python
    return hug.column(
        hug.row(hug.text("Share an update")),
        hug.column(hug.heading("Recent posts"), feed, editor),
    )
```

The assignment for `editor` still precedes the table definition.
`feed` still listens to `editor.success`. Moving the table itself works
the same way. A [repeated form](repeated-forms.md) keeps its own key and
feedback. On a [guarded page](guarded-layouts.md), replace `None` with
`Some(&provider)` for the exact provider already attached.

## Check before saving

Review keyboard order, headings and the order of table reads. The planner
checks the resulting layout and links without running the application.
It returns a draft for review. Verify the source revisions before saving
and re-read the layout before the next move.

- Gap 0 means first. The original child count means last. The two gaps
  touching a component in its own group would leave it in place.
- Move a child or a whole nested group. Keep at least one child in the
  original group. A group cannot move inside itself.
- Unkeyed rows and columns share their parent's component identities.
  Moving a control into or out of a keyed group would change those
  identities, so the planner declines. It also declines opaque layouts,
  uncertain separators and ambiguous comments adjoining the selection.
- Comments inside an expression travel with it. Named control definitions
  and their comments stay put. The [source boundaries](insert.md) for
  UTF-8 and line endings also apply here.
