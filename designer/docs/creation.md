# Build a message board from two Python functions

Start with a writer and a reader. Use hug studio to put them on the
same page, refresh the table after a successful post and keep the
sender's email out of the public list. The result is an ordinary hug
app with a SQLite database. Use fictional messages in this local demo.

## Start without a page

Activate an environment with the [paired hug and hug studio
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


def recent_posts(cursor: str | None = None, limit: int = 20) -> hug.Page[Post]:
    """Read public messages, newest first."""
    return posts.recent(cursor=cursor, limit=limit)
```

`create_post` validates its inputs through hug and writes a row.
`recent_posts` reads newest first. The underscore marks `_email` as
private for hug's output projection. The address **is still stored**
in `board.sqlite3`. This example has no sign-in or row access checks.

## Make the draft

Run `hug design --web .` in that folder. Keep the editor address private.
It opens a browser session with permission to change the project.

Use Tab and Shift+Tab to move between controls, Enter on buttons and
Space on checkboxes. Use the arrow keys to choose a value in a list.
The insert buttons work from the keyboard. The preview uses no live rows.

1. From the forms overview choose **Browse project** then **New page**.
   Set **Page heading** to **Neighborhood board**.
   Keep `app.py`, `home` and `/`. For this disposable public board leave
   **Page access** set to **No access provider**. Choose **Create draft**.
2. In **Search components**, enter `create_post`. Choose the **Form**
   entry for `posts.py`. In its properties set **Button caption** to
   **Share a post**. Under **Clear on success**, check only `text`. Set
   **Focus on success** to `text`. This lets a sender reuse the address.
3. Replace the component search with `recent_posts`. Choose its **Table**
   entry. Under **Declared field**, choose `created` and press **Add column**.
   Repeat with `text`. Check **Public columns** reads `created, text`.
   Choose **Add table**. Keep **Rows per page** at 20. The choices come
   from the annotated row type. The editor never calls the reader to
   discover columns. You can also type public column names directly.
4. Set **Refresh after** to `create_post_form.success`. The form's local
   name is `create_post_form`. A successful write should refresh the reader.
   For posts by other people, set **Refresh interval in seconds** to `30`.
   The interval is a separate reason to run the reader.

Check the order in **Layers**. From top to bottom you should see the
heading, the form and the table inside a column. Ctrl+Z undoes a draft
edit. Ctrl+Shift+Z redoes it. Use Command on macOS.

## Reuse a group in a draft

To move an existing layer with its connections intact, use
[Cut and paste](cut.md). The layer stays in place until the move succeeds.

Select the form in **Layers** and choose **Wrap in row**. Select the
table, choose the new row under **Move into**, then **Move to end**.
You can also drag a layer onto a different row or column in **Layers**
or on the [design canvas](layout.md#move-a-layer-on-the-canvas).
A group always keeps at least one child.

Copy the row with Ctrl+C in **Layers**. Select the outer column and
press Ctrl+V. You can also choose **Copy**, then choose a **Position**
and **Paste row**. The copy stays inside this draft and never uses the
system clipboard. Its forms have distinct bindings. A copied reader
follows the copied form when both were inside the group. Check each
**Refresh after** value before saving. Ctrl+D duplicates a layer and
Delete removes it. Text inputs keep their normal clipboard shortcuts.

For the single-board example, undo the paste, move and wrap before
continuing.

## Review the Python

Press Ctrl+S or choose **Review changes**. Compare the proposed
`app.py` with the following code. hug studio writes this file for you.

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

Choose **Run locally** and leave **Run on** set to **Web**. Check the
file, page function and route.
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
3. Return to hug studio and choose **Stop app**. Closing the application
   tab alone leaves the worker running.

## Undo the file creation

Stay in the same editor session. Choose **Undo page creation**, read
the full deletion diff and choose **Remove created file**. Confirm that
`posts.py` and `board.sqlite3` remain. Undo cannot retract a submitted post.
Choose **Redo page creation**, review the addition and choose **Restore
created file**. If a file changed in another editor, preserve the newer
work and compare it with the proposal before retrying.

To try the restored board with hug alone, run `hug web --no-open app.py`
and visit the printed address. End the local server with Ctrl+C. With
desktop support, `hug ui app.py` opens a window on the same board.
To add a separate archive, continue with [Manage pages](manage.md).

## Protect a different page

For an application with an existing [request provider](../../docs/providers.md),
open the whole project with `hug design --web .`. When creating a page or
adding one to a file, use **Page access** to select the provider by name,
file and line. For example, `identify` could be a public, synchronous
`def identify(request) -> str` in `auth.py`. A matching signature tells
the editor how the function can be called. Read its implementation to
verify that it authenticates each request, returns the verified account
and raises `PermissionError` on denial.

Check for `provide={"_actor": identify}` in the proposed `@hug.page` and
a required `_actor` parameter in the page definition. A writer such as
`def save(text: str, *, _actor: str)` must decide whether the verified
account may perform that operation. The form should offer only `text`.
A [shared reader](../../docs/guarded-readers.md) must be safe for every
account admitted to the page. For a [scoped reader](../../docs/scoped-readers.md),
accept a required `_actor: str` keyword argument and restrict the query
to that account before applying pagination. hug passes the verified
identity. The reader must still decide which records to return.

On reopen, check **Identity provider** and **Provider source** against
the Python definition. Select each form and table. **Account** distinguishes
**Passed as _actor** from **Shared function**. Compare the file and line
with the source. A [resolved literal layout](../../docs/guarded-layouts.md)
can appear as a read-only sketch. An ambiguous declaration or conditional
body can leave the page opaque. Recheck the Python before proceeding.
An absent identity label cannot establish that the page is public.

The [protected-page tests](../tests/test_actor_runtime.py) use fictional
accounts. They exercise two forms calling the same writer with distinct
keys, a shared count and a success event connected to only one form.
Another variant shows each user only their own entries. It checks a
change of account with the same browser cookie, forged input and revoked
membership. Run these checks with the [paired environments](runtime.md).

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_actor_runtime.py" -v
```

All seven protected-page tests passed on Linux x86-64 with CPython 3.12.16
and hug revision `3e292eb2`. These are the wheel digests for this separate
exercise.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `bf97b26ed3b7075e9118d12db96b9022455026ac6e2154fc41820f38401b2fe5` |
| hug-studio 0.1.0a1 | `30c3e01b61a92e6357cb641234aaad9e761ad75851a7e99470ea17669f29661e` |

## Verification

On 25 December 2026 a local Chromium rehearsal used keyboard controls
for draft creation, review, save, run, stop, undo and redo. Both Python
files matched the snippets above. A malformed post returned HTTP 400.
A valid message appeared in the table, the address stayed in the form
and the cleared text field regained focus. Undo and redo left both
`posts.py` and the database byte-for-byte unchanged. The restored page also ran under hug alone. This used the
[installed management pair](manage.md#repeat-the-installed-checks).

The [protocol exercises](../research/acceptance/creation.md) also check
invalid submissions, separate sessions, older messages and a restart
with a small two-row page. These are automated checks. They provide no
human task times or deployment evidence.
