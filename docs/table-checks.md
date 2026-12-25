# Check a table before starting the app

Run `hug check --strict examples/board/board.py` from the checkout.
The checker reads Python source without importing the app, calling a
reader or opening the board database. Add `--json` to see the location
and suggested correction for each finding.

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
| HUG-TABLE-003 | `refresh_every=0` | Use positive whole seconds or omit polling. |
| HUG-TABLE-004 | Add `invalidate_on=composer.success` alongside `refresh_on` | Choose one response to a successful submission. |
| HUG-TABLE-005 | `refresh_on=missing.success` | Check the form name and placement. This reference is unresolved. |

The first four codes report errors. An unresolved finding also fails
`--strict`. Computed arguments, unpacked keywords and indirect event
references may be valid at runtime. For direct event checks, assign
`hug.form(...)` to a local name and place it once in the same layout
as the table. They can occupy separate columns in a `hug.row`. The
checker follows literal `hug.column` and `hug.row` children and stops at aliases,
branches or bindings in other functions.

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
