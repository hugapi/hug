# Build a message board from two Python functions

Start with a writer and a reader. Use GuiBuilder to put them on the
same page, refresh the table after a successful post and keep the
sender's email out of the public list. The result is an ordinary Hug
app with a SQLite database. Use fictional messages in this local demo.

## Start without a page

Activate an environment with the [paired Hug and GuiBuilder
wheels](../tools/README.md). Create an empty folder and work there.
For example, in a POSIX shell run the following.

```sh
DEMO=$(mktemp -d)
cd "$DEMO"
```

Save this as `posts.py`. It is the [board example](../../examples/board/board.py)
up to the first page declaration. If you copy from that example, stop
before `@hug.page`.

```python
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

import hug
from hug import store


@dataclass
class Post:
    _email: str
    text: str
    created: datetime


posts = store.sqlite("board.sqlite3").collection("posts", Post)


def create_post(
    email: Annotated[str, hug.Email()],
    text: Annotated[str, hug.NonEmpty()],
):
    """Share a message."""
    posts.add(Post(email, text, datetime.now(UTC)))


def recent_posts(cursor: str | None = None, limit: int = 20):
    """Read public messages, newest first."""
    page = posts.recent(cursor=cursor, limit=limit)
    return hug.Page(page.items, next_cursor=page.next_cursor)
```

`create_post` validates its inputs through Hug and writes a row.
`recent_posts` reads newest first. The underscore marks `_email` as
private for Hug's output projection. The address **is still stored**
in `board.sqlite3`. This example has no sign-in or row access checks.

## Make the draft

Run `hug design .` in that folder. Keep the editor address private.
It opens a browser session with permission to change the project.

Use Tab and Shift+Tab to move between controls, Enter on buttons and
Space on checkboxes. Use the arrow keys to choose a value in a list.
The insert buttons work from the keyboard. The preview uses no live rows.

1. Choose **New page**. Set **Page heading** to **Neighborhood board**.
   Keep `app.py`, `home` and `/`. Choose **Create draft**.
2. In **Search components**, enter `create_post`. Choose the **Form**
   entry for `posts.py`. In its properties set **Button caption** to
   **Share a post**. Under **Clear on success**, check only `text`. Set
   **Focus on success** to `text`. This lets a sender reuse the address.
3. Replace the component search with `recent_posts`. Choose its **Table**
   entry. Enter `created, text` under **Public columns** and choose
   **Add table**. Keep **Rows per page** at 20.
4. Set **Refresh after** to `create_post_form.success`. The form's local
   name is `create_post_form`. A successful write should refresh the reader.
   For posts by other people, set **Refresh interval in seconds** to `30`.
   The interval is a separate reason to run the reader.

Check the order in **Layers**. From top to bottom you should see the
heading, the form and the table inside a column. Ctrl+Z undoes a draft
edit. Ctrl+Shift+Z redoes it. Use Command on macOS.

## Review the Python

Press Ctrl+S or choose **Review changes**. Compare the proposed
`app.py` with the following code. GuiBuilder writes this file for you.

```python
import hug
from posts import create_post, recent_posts


@hug.page("/")
def home():
    create_post_form = hug.form(
        create_post,
        button="Share a post",
        clear_on_success=["text"],
        focus_on_success="text",
    )
    return hug.column(
        hug.heading("Neighborhood board"),
        create_post_form,
        hug.table(
            recent_posts,
            columns=["created", "text"],
            page_size=20,
            refresh_on=create_post_form.success,
            refresh_every=30,
        ),
    )
```

- Check that `posts.py` stays untouched. A new file called `app.py` is
  the only source change. If it already exists, keep that file intact and
  start this exercise in a fresh folder.
- **Anyone who can reach this page can read and post.** The route
  reserves GET and POST at `/`. Restricting visible columns cannot
  authorize the underlying read or write. For a private board, review
  [access in Python](../../docs/providers.md) before running anything.
- Check the imports, public inputs, displayed columns and both reasons
  the reader can run. Esc returns to the draft. When satisfied, check
  the review acknowledgement and choose **Save changes**. Leave optional
  [history across restarts](history.md) off for this exercise.

At this point the files are saved. The editor has neither submitted a
post nor created the database.

## Run the trusted copy

Choose **Run locally**. Check the file, page function and route.
Running imports Python with your user permissions. Loading the page
can read data. Submitting it can write data. If you trust this copy
and its dependencies, choose **Trust and run**, then **Open running app**.
See [how the local process works](run.md).

1. Try a malformed address and a message containing only spaces. Correct
   the field errors. No message should appear in the table.
2. Use `alex@example.org` and **Community garden opens on Saturday at 10.**
   Choose **Share a post** once. Look for the timestamp and message
   without the address in the table. The form should keep the address,
   clear the message and return focus to the message field.
3. Return to GuiBuilder and choose **Stop app**. Closing the application
   tab alone leaves the worker running.

## Undo the file creation

Stay in the same editor session. Choose **Undo page creation**, read
the full deletion diff and choose **Remove created file**. Confirm that
`posts.py` and `board.sqlite3` remain. Undo cannot retract a submitted post.
Choose **Redo page creation**, review the addition and choose **Restore
created file**. If a file changed in another editor, preserve the newer
work and compare it with the proposal before retrying.

The restored `app.py` also runs with `hug dev app.py` in an environment
with Hug alone. End local servers with Ctrl+C. To add a separate archive
to a board, continue with [Manage pages](manage.md).

## Verification

On 25 December 2026 a local Chromium rehearsal used keyboard controls
for draft creation, review, save, run, stop, undo and redo. Both Python
files matched the snippets above. A malformed post returned HTTP 400.
A valid message appeared in the table, the address stayed in the form
and the cleared text field regained focus. Undo and redo left both
`posts.py` and the database byte-for-byte unchanged. The restored page also ran under Hug alone. This used the
[installed management pair](manage.md#repeat-the-installed-checks).

The [protocol exercises](../research/acceptance/creation.md) also check
invalid submissions, separate sessions, older messages and a restart
with a small two-row page. These are automated checks. They provide no
human task times or deployment evidence.
