# Let visitors filter a table

Save this as `app.py` and run `hug dev app.py`. Pick **fiction** and
choose **Apply**. Only *Frankenstein* remains. Choose **all** to see
both books again. The form works without JavaScript.

```python
from typing import Literal

import hug


def books(*, category: Literal["all", "fiction", "history"] = "all"):
    rows = [
        {"title": "Frankenstein", "category": "fiction"},
        {"title": "The Histories", "category": "history"},
    ]
    return [row for row in rows if category == "all" or row["category"] == category]


@hug.page("/")
def library():
    return hug.table(
        books,
        key="mybooks",
        columns=["title"],
        filters=["category"],
    )
```

The reader chooses the rows. `columns` selects what appears in each row.
`filters` lists the reader arguments visitors can change in display order.
Omit it to use the reader's defaults without showing any controls.

## What becomes public

Visitors can see the choices and default. The address can include
`/?filter.mybooks.category=fiction`. Treat these values as public in
bookmarks, history and logs. Keep access decisions in the reader and
check them for every selection, including the default.

Use a public keyword-only string `Literal` with a default from its choices.
Each choice must be printable and contain more than whitespace. List each
name once. Keep credentials, private inputs, `cursor` and `limit` out of
the filter list. Run `hug check --strict app.py` to catch invalid literal
selections with `HUG-TABLE-006`. Static checks leave unresolved code for
review. They never call the reader.

Give repeated tables distinct keys. Each selection belongs to one
placement. A parent with `key="desk"` adds its name to the path, as in
`filter.desk.mybooks.category`. Applying a filter starts that table at
its first page and keeps other tables' selections and page positions.
Unknown filters, duplicate values and choices outside the list return
HTTP 400 before any table reader or form action runs.

## Review an editor change

The Rust authoring API lists eligible arguments with
`LayoutNode::available_filters()` and authored selections with
`selected_filters()`. In the example, use the following proposal to
remove the filter from the root table.

```rust
let proposal = hug_author::set_table_filters(
    &files, "app.py", "library", &[], &[], None,
)?;
```

To restore it, pass `&["category".into()]` as the fifth argument. Review
the Python diff and the effect on saved links. For a guarded page supply
the matching provider as the last argument. A preview shows the chosen
labels and public defaults without fetching rows. The proposal writes
nothing. Follow the [table editing guide](table-options.md) to review
the workspace before saving.

For a new page, start with `plan` or `plan_with_actor`. Overlay its proposed
files on a copy of the project in memory. Apply `set_table_filters` to
that copy for each selected table, carrying forward every proposed change
and review note. Show the final diff before writing any file. The
`repeated_tables --filtered` authoring fixture does this twice on one
guarded page. Each placement keeps its own choices, cursor and success link.
