# Suggest a refresh from shared storage

Imagine the [board](2.-message-board.md) with the line
`refresh_on=composer.success` removed. A successful submission writes a post.
The table still polls every 30 seconds. A developer might also want an
immediate refresh in the browser that submitted the form.

An editor can call `hug_author::connection_hints(&files, "board.py", "home")`
on that draft. The suggestion names the form `composer` and the table at
child path `[2]`. Its explanation points to the evidence in the code.
`create_post` calls `posts.add`, and `recent_posts` returns rows from
`posts.recent`. Both use the same collection binding. Renaming either
function leaves the evidence intact.

For a generated `app.py` with `from board import create_post, recent_posts`,
supply both files and select the page in `app.py`. The inspector follows
the two imports into the supplied `board.py`. The suggested form name and
table position belong to `app.py`. Existing links on another page in
`board.py` have no effect on this choice.

## Review the suggestion

Every hint has `review_required = true`. Check who may see the rows,
whether a successful submission should trigger the refresh and whether
the reader can safely run again. The inspector never executes Python,
opens the database or saves a change. It verifies a possible connection
in memory and discards that draft.

If the developer chooses the link, pass `&hint.table` and
`Some(&hint.form)` to [connect](connections.md) on the same snapshot.
Show the resulting diff before saving. Recompute hints if any file changes.

## When hints stay silent

The initial check recognizes one directly assigned
`store.sqlite(...).collection(...)` using `from hug import store`.
All controls must target functions declared in the page module or
imported directly from the same standalone sibling.
The check needs one named writer on the page and a
direct paginated read returning the page or the board's `hug.Page` wrapper.
It checks up to eight candidate tables in layout order.

Existing `refresh_on` and `invalidate_on` links are left alone. Guarded
pages, aliases, conflicting import sources, repeated writers and indirect calls
require an explicit decision. Matching names alone never trigger a hint.
Static evidence cannot establish the behavior of arbitrary Python code.
