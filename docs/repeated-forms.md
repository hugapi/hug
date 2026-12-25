# Use the same action twice on a page

A long board can offer a place to post above and below the messages.
Give each form its own key so Hug can tell which one was submitted.
Save this as `app.py` beside the [board example](2.-message-board.md).
The example allows anyone who can reach it to post. Use fictional data.

```python
import hug
from board import create_post, recent_posts


@hug.page("/repeated")
def repeated():
    upper = hug.form(create_post, key="upper", button="Share above")
    lower = hug.form(create_post, key="lower", button="Share below")
    return hug.column(
        upper,
        hug.table(recent_posts, columns=["text"], refresh_on=upper.success),
        lower,
    )
```

Run `hug dev app.py` and visit `/repeated` on the printed server. Both
forms write to the same SQLite collection. Each has separate feedback.
With JavaScript enabled, submitting the upper form also refreshes the
table. Submitting the lower form leaves that table alone until the next
page load. With JavaScript disabled, either successful submission
redirects to a full page that reads the updated table.

## In an editor

When two or more forms use the same function in the same file, the Rust
page generator turns each form's local binding into its explicit key.
Each placement needs a distinct name, including the first one.
A single placement keeps the default key derived from the function.
Connect each table to the specific form whose success should refresh it.

The generator rejects a name shared across modules or roles, such as
using the same function as both a submit action and a table reader.
Keys identify placements. Permission checks still belong in the
[provider and action](providers.md).

## Repeat a reader in a second group

When a draft places the same reader twice, the generator gives both
tables explicit keys such as `recent_posts_1` and `recent_posts_2`.
Each table has its own cursor and success subscription. Copying a group
can therefore show two views of the same rows. Check which form each
view follows and review the extra reads, especially if polling is enabled.

A [move](movement.md) keeps the assigned keys. When copying a saved group,
[review both placements](insert.md) in a single Python diff. Hug can
spell out an existing default key without changing its value.

## Keep a draft while checking another table

With JavaScript enabled, paging one table or submitting its linked form
leaves the other form's draft and table position intact.

With scripts disabled, **open Older or Refresh in a new tab** while
writing. The new tab requests the page without sending your draft. Return
to the original tab to finish it. A same-tab link or submission loads a
full page. It keeps the other table's cursor, but unsent text can disappear.
If you navigated away by accident, try Back. In the
[copied groups exercise](application-authoring.md), Back restored the text
in Chromium and WebKit on Linux and left the field empty in Firefox.
