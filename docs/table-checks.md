# Check a table before starting the app

Run `hug check --strict examples/board/board.py` from the checkout.
The checker reads Python source without importing the app, calling a
reader or opening the board database. Add `--json` to see the location
and suggested correction for each finding.

In a copy of the [message board](2.-message-board.md), try changing the
second column from `"text"` to `"txet"`. Run `hug check --strict board.py`.
`HUG-TABLE-001` points to the misspelling and back to `recent_posts`.
Its `hug.Page[Post]` annotation lets Hug check the columns even before
you save the first message. Restore `"text"` and check again.

This check needs a direct reference to a public, undecorated reader
returning `hug.Page[T]` or `list[T]` and a simple local dataclass `T` with
known fields. The reader can live in the same file or come from a
direct import such as `from board import recent_posts as feed` in an
adjacent non-package module. A diagnostic points to the local import and
names the reader's file and line. An editor can opt into checking open
sibling buffers. An isolated stdin buffer never reads adjacent files.

Use the source check for layout errors. The separate `--runtime` mode
checks live registrations and never invokes the page to discover columns.
For a wrapped reader, a dictionary, an ambiguous import or a dynamic
result, verify the columns with a real read.

To check the table wiring in isolation, save this as `view.py` and run
`hug check --strict view.py`. The caller supplies the writer and reader.

```python
import hug

def board(create_post, recent_posts):
    composer = hug.form(create_post)
    return hug.column(
        composer,
        hug.table(
            recent_posts,
            columns=["created", "text"],
            page_size=20,
            refresh_on=composer.success,
        ),
    )
```

Try changing one option at a time. A duplicate column points back to
its first occurrence. A private name stays out of the diagnostic text.

| Code | Example change | Correction |
| --- | --- | --- |
| HUG-TABLE-001 | `columns=["_email"]` | Choose distinct, nonblank public names in a list or tuple. |
| HUG-TABLE-002 | `page_size=101` | Choose an integer from 1 to 100. |
| HUG-TABLE-003 | `refresh_every=0` | Use 1 to `4_294_967_295` whole seconds or omit polling. |
| HUG-TABLE-004 | Add `invalidate_on=composer.success` alongside `refresh_on` | Choose one response to a successful submission. |
| HUG-TABLE-005 | `refresh_on=missing.success` | Check the form name and placement. This reference is unresolved. |

The first four codes report errors. An unresolved finding also fails
`--strict`. Computed arguments, unpacked keywords and indirect event
references may be valid at runtime. For direct event checks, assign
`hug.form(...)` to a local name and place it once in the same layout
as the table. They can occupy separate columns in a `hug.row`. In a
composed `@hug.page`, you can also give each table a local name.

```python
@hug.page("/")
def home():
    composer = hug.form(create_post)
    summary = hug.table(recent_posts, key="short", page_size=3, refresh_on=composer.success)
    history = hug.table(recent_posts, key="full", invalidate_on=composer.success)
    return hug.row(hug.column(composer, summary), history)
```

Keep the assignments together and place the original controls directly
in the returned layout. The checker follows literal `hug.column` and
`hug.row` children. If the form is reassigned after creating the table,
the table still refers to the earlier form. An alias, a branch or a
binding in another function can leave that relationship unresolved.

A clean source check cannot verify which fields a reader actually
returns, or who can access them. Test [the page](2.-message-board.md)
with representative data and review access decisions separately.

## Check a form after renaming an action input

A working table can share a page with a broken form. Suppose `app.py`
imports `create_post` from a neighboring `board.py`. You rename the input
from `text` to `message_body` while keeping the stored post's `text` field.

Save both files and run `hug check --strict app.py` **before submitting
a post**. Expect a separate `HUG-FORM-001` for each leftover reference.
Each finding points to the option in the form. Its correction names the
original function, the sibling file and line, and the public inputs. The
related location takes you to the import, including any local alias.

If the new input should clear and regain focus, change both options.

```diff
-        clear_on_success=["text"],
-        focus_on_success="text",
+        clear_on_success=["message_body"],
+        focus_on_success="message_body",
```

Keep `columns=["created", "text"]` if those are still the reader's public
fields. Rerun the check and [test the repaired board](repair.md).
If the checker reports `HUG-FORM-002`, review the
[limits of sibling checks](troubleshooting.md#my-form-uses-a-function-from-another-file)
before changing a field.

## Place the same reader twice

Give both tables stable, distinct keys so they can keep separate page
positions. The key describes where a table appears. The reader still
controls which rows are available.

```python
import hug
from board import recent_posts

@hug.page("/")
def home():
    return hug.row(
        hug.table(recent_posts, key="summary", columns=["text"], page_size=3),
        hug.table(recent_posts, key="history", columns=["created", "text"]),
    )
```

Run `hug check --strict app.py` after changing the layout. Removing either
key produces `HUG-KEY-003`. Giving both tables the same key produces
`HUG-KEY-002` with a related location for the first placement.

- `HUG-KEY-001` flags an invalid literal key. Use a nonempty string of
  letters, numbers, underscores or hyphens.
- `HUG-KEY-002` flags two components claiming the same key. A keyed row
  or column claims a key in its parent and starts a new namespace for
  its children. An unkeyed group shares its parent's namespace.
- `HUG-KEY-003` requires explicit keys on every use of the same handler
  in a namespace. Create separate form instances even across namespaces
  so each form has its own success event.
- `HUG-KEY-004` marks a computed key as unresolved. It fails strict
  checks. Verify runtime values or use a literal.

The checker follows literal rows and columns returned by a composed
`@hug.page` and simple local form and table assignments. It can compare
a literal key with the implicit name of a uniquely declared, undecorated
local function. Imported names, aliases, computed layouts and conditional
placements can hide collisions. Check those cases in the running app.

## Let other signed-in tabs know a table may be stale

In a disposable copy of the [team workshop](workshop-team.md), find
`notify_peers="workshop"` beside `refresh_on=(begin.success, change.success)`
in the Recent table. Keep the page's actor provider and the table's filters.
Run `hug check --strict app.py`. Start one `hug web --sign-in app.py`
with the two temporary codes configured. Use matching hug and hug-flutter
builds.

1. Open the same private launch link in two browser profiles and sign in
   separately. Once each has read Recent, check **Watch for changes** in
   the first and start a session in the second.
2. The submitting profile follows its own refresh link. In the other,
   look for a notice without switching tabs. With Watch off, return to
   the tab or choose **Check for changes**. A notice marks
   the current rows stale. Edit on stale rows waits for a fresh read.
   Unsaved inputs stay put.
3. Choose **Refresh** to read the same page with the last applied filters.
   An existing correction still needs its original revision. A conflict
   asks you to review the new entry before saving again.

**Choose the audience deliberately.** Every signed-in session in that
audience with the same table and linked writer can learn that a save
happened, even when a filter would hide the changed row. Use it only
where sharing that fact is allowed. Keep access checks in the provider,
reader and writer. Never use a credential as an audience name.

The check runs the identity provider and rechecks the page layout. Keep
that work side-effect free. It sends a yes/no notice without reading rows,
naming the writer, returning the audience or extending idle expiry. A
successful table read clears its pending notice. Losing access ends the
session. There is no background timer. Only linked form successes in this
one signed-in Flutter web server can send notices. Changes from other
processes, scripts, native windows or outside the session history still
need a manual refresh. A missing notice cannot establish freshness.

Use `refresh_on` or `invalidate_on` and omit `refresh_every`. Choose
1–64 ASCII letters, digits, hyphens or underscores. `HUG-TABLE-004`
flags invalid literal combinations. A computed audience is unresolved
in static checks. Review audience and writer changes in Python.
