# Adjust a table without changing who sees what

The board in `examples/board/board.py` shows the date before the message,
loads 20 posts per page and checks for new posts every 30 seconds.
For a quieter board, put the message first, show ten rows and turn off
periodic reads. Keep the immediate refresh after a successful post.

```python
hug.table(
    recent_posts,
    columns=["text", "created"],
    page_size=10,
    refresh_on=composer.success,
)
```

The reader and its access rules stay in Python. A visitor who wants to
see someone else's new post can refresh the page. To resume periodic
reads, add `refresh_every=30`. Review the cost of running the reader
for each visitor before enabling polling.

On desktop and in browsers with scripts enabled, a failed read doubles
the delay before the next automatic attempt, up to 32 times the chosen
interval. A successful read restores the original delay. You can still
choose **Refresh** without waiting. Access denial stops automatic reads.

Use an integer from 1 to 100 for `page_size` and an integer from 1 to
`4_294_967_295` seconds for `refresh_every`. Both endpoints are included.
Omit `refresh_every` or set it to `None` to disable polling. Zero,
booleans and fractional values are invalid. Run `hug check --strict`
on the page file to catch out-of-range literals before starting the app.
[HUG-TABLE-002 and HUG-TABLE-003](table-checks.md) identify the option
to change. Python checks computed settings when the page builds.

To let visitors narrow the rows, choose [explicit reader filters](table-filters.md).

## Reuse a paged reader

A reader accepting `cursor` and `limit` can return `hug.Page` or an existing
object with stored `items` and `next_cursor` attributes. Here the table uses
the library's own batch type. The reader decides which rows are visible.

```python
from dataclasses import dataclass
import hug

@dataclass
class Book:
    title: str
    _shelf: str

@dataclass(slots=True)
class Batch:
    items: list[Book]
    next_cursor: str | None

def books(*, cursor, limit) -> Batch:
    if cursor is None:
        return Batch([Book("The Odyssey", "A1")], "second")
    if cursor == "second":
        return Batch([Book("The Histories", "B2")], None)
    raise ValueError("Invalid cursor")

@hug.page("/")
def library():
    return hug.table(books, columns=["title"], page_size=1)
```

Return a plain list or tuple of at most `limit` items. Use nonempty text
for a continuation and `None` for the final batch. The table never consumes
an iterator or calls a property to obtain these values. For a typed
dataclass batch, declare `items` as `list[Book]` or `tuple[Book, ...]` so the
table can check columns even on an empty page. Only the declared public row
fields pass through. An unannotated reader uses each row's runtime shape.

This adapter applies only to tables. A JSON endpoint declaring
`-> hug.Page[Book]` still has to return a real `hug.Page`.

## Propose this edit from an editor

The Rust authoring API takes a snapshot of the project's Python sources.
The board's table is child 2 of the outer column, counting from zero.

```rust
let proposal = hug_author::set_table_options(
    &files, "board.py", "home", &[2],
    &["text".into(), "created".into()],
    10, None, None,
)?;
```

- Supply the existing explicit columns exactly once each in the desired
  order. Changing the visible set or choosing columns for an implicit
  projection requires separate review in Python.
- Choose 1 through 100 rows. An omitted page size defaults to 20.
  Pass `Some(seconds)` to poll or `None` to remove polling.
  Success links, placement keys and neighboring tables stay unchanged.
- For a guarded page, the final argument must identify the exact reviewed
  provider. An unknown provider or an opaque layout blocks the proposal.

Hug reparses the result and compares the layout without running the app.
Review the returned Python diff and the proposed settings. String literals
move with their quotes and escapes. Comments stay in their original
positions, so check any that describe a specific column. An edit that
would erase a comment is refused.

The proposal writes nothing. Compare the original workspace with the
current files before saving. A child index can refer to a different
table after an external edit. On conflict, reopen and reselect it.
