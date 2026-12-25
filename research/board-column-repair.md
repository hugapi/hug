# Repair a renamed board column without rewriting stored posts

A board owner wants the table heading to say **Message**, while keeping
the existing **Text** input and saved posts. Change the public row returned
by the reader. The SQLite record, the writer and the form can stay as they
are.

## Start with a split board

With Hug installed, work in an empty directory. Copy
[the board example](../examples/board/board.py) to `board.py`. Move
everything from `@hug.page("/")` to the end into `app.py`. Put these
imports above the decorator in `app.py`.

```python
import hug
from board import create_post, recent_posts
```

In `board.py`, keep the imports, `Post`, collection and `create_post`.
Replace `recent_posts` with the following public row and reader.

```python
@dataclass
class Message:
    created: datetime
    text: str


def recent_posts(cursor: str | None = None, limit: int = 20) -> hug.Page[Message]:
    page = posts.recent(cursor=cursor, limit=limit)
    return hug.Page(
        [Message(post.created, post.text) for post in page.items],
        page.next_cursor,
    )
```

`Message` names both fields a reader may return. The stored `Post`
also holds a private `_email`. The projection does not copy it. The
continuation passes through so paging still uses the store's cursor.

Run these commands once in this trusted example.

```sh
hug check --strict app.py
hug run create_post tester@example.org "Return the book"
hug dev app.py
```

Open the local URL. The table shows **Created** and **Text**. Keep the
server running and use another terminal in the same directory for checks.

## Make the rename visible

In `board.py`, change **only** `Message.text: str` to `message: str`.
Leave `Post.text` and `post.text` alone. The positional constructor still
takes the original creation time and body. Save the file.

```sh
hug check --strict app.py
hug run recent_posts
```

The first command exits 1. `HUG-TABLE-001` points to the old `"text"`
in the table, relates it to the import in `app.py` and names the reader
location in `board.py`. This is a saved-file check. It can follow this
direct sibling import and the reader's declared `hug.Page[Message]`
without importing Python or reading SQLite. The second command executes
the reader. Its JSON shows `created` and `message` with no email.

Reload the page once Hug has reloaded the sibling. The form remains
available. The page returns HTTP 200 with **Could not load this table.**
and a retry link. The development terminal identifies the mismatch.

```text
ValueError: hug.table: missing columns[1] ('text'). Declared public fields: created, message
```

`hug check --runtime app.py` can succeed here. It checks registrations
and does not build the page or perform this read. A status code alone
also misses the broken table.

## Repair the view

Change one line inside `hug.table` in `app.py`.

```diff
-            columns=["created", "text"],
+            columns=["created", "message"],
```

Keep `clear_on_success=["text"]` and `focus_on_success="text"`. Both
refer to the writer's input. Run `hug check --strict app.py` again and
reload the same URL. Look for **Created**, **Message** and the original
**Return the book** row. No second submission is needed.

## Local evidence

On Linux with the installed Hug 3.0.0a2 development wheel, the strict
check exited 0, 1 and 0 across these three states with `HUG_PYTHON` set
to a nonexistent interpreter for those checks alone. One `hug dev`
process served all three states. After each reload a loopback GET
returned 200. The stale table lost the row and reported the diagnostic
above. The repaired page showed the saved body under the new heading.
The test address appeared in none of the page responses. This exercise
covers a simple dataclass and a direct sibling import. It does not check
dynamic reader schemas or a database migration.
