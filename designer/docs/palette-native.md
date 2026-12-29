> Historical Qt procedure at `7d29a570`. For current desktop builds see the [Flutter editor guide](../flutter/README.md).

# Find a component in the native editor

On a saved page, select a layer and choose **Page → Insert component**
(Ctrl+I on Linux). Use the **Component** list directly or press the
Find shortcut shown above it (Ctrl+F on Linux). Search works on the
current project list without importing Python.

Type part of a component name, function name, source filename or role.
Use spaces to combine words in any order. For example, `tasks table`
finds table readers from `tasks.py`. Check the role and file, especially
when two modules use the same function name.

| From | Key | Result |
| --- | --- | --- |
| Search | Down or Enter | Focus the first matching row. With no matches, stay in Search. |
| Results | Up or Down | Browse candidates. |
| Results | Enter | Choose the focused row and return to its settings. |
| Palette | Escape | Keep the original settings and return to the previous field. |

The **Use selection** button also works after selecting a row. Choosing
a row keeps **Parent** and **Position**. It opens the relevant field,
such as **Public columns** for a table. A search never registers a
function, chooses public columns or enables a success event. Changing
readers clears previous columns and refresh links. A second copy still
needs confirmation.

## Try a guarded task list

With the [native installation](native.md) active, run this from the
checkout root in a POSIX shell. It creates a private copy of the
[task fixture](../tests/test_insert_runtime.py) with an existing form.
The test provider uses synthetic headers. Keep it local and use the
editor without **Run**.

```sh
DEMO=$(mktemp -d) || exit 1
python -IB - "$DEMO" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, str(Path("designer/tests").resolve()))
from test_insert_runtime import AUTH, SHIPPING, TASKS, WITH_FORM

files = {"app.py": WITH_FORM, "auth.py": AUTH, "tasks.py": TASKS, "shipping.py": SHIPPING}
for name, data in files.items():
    (Path(sys.argv[1]) / name).write_bytes(data)
PY
(cd "$DEMO" && hug design .)
```

1. Open `home` and select the form below **My tasks**. Open Insert
   component and search for `table mine`. Press Down then Enter on
   **Table reader · mine · tasks.py**.
2. Enter `text` for **Public columns** and `10` for **Rows per page**.
   Select `editor.success` for **Refresh after**. Check the table is
   positioned after the form.
3. Choose **Review insertion**. Check **Access and effects** for
   `auth.identify` and `tasks.mine`. In `tasks.py` verify that `mine`
   limits rows to the current account. Inspect the import and the
   `refresh_on=editor.success` link in **Python changes**.
4. After checking the route and effects, acknowledge the review and
   choose **Save page change**. The page reopens with the table.
   **Edit → Undo page change** offers a separate review of the reversal.

Open `quotes` to try the public page. Select **Rates per kilogram**,
open Insert component and find `shipping form`. Choose
`calculate_shipping` and check its binding and placement in the review.
Cancel the review. Try `form save tasks` instead. A function can appear
as a candidate even when its account requirements rule out this page.
Review should refuse `save` on the public page because it requires
`_actor`. Check the Python source before deciding who should have access.

## When a choice is missing

- Open the project folder with the page and its sibling modules. After
  adding a file, use **Open → Refresh list**. The function list excludes
  private names, nested paths, registered surfaces, standalone-only
  functions and the page's current provider.
- Table candidates can have `cursor`, `limit` and declared filters as
  public inputs. Check the reader and every public column in Python.
- Images need a declared asset mount. Links need a verified destination.
  Use **Page → Insert shared section** for [reusable helpers](components.md).
  A computed or shared layout can rule out ordinary insertion.
- If a file changes during review, reopen the current source and review
  the new proposal.

## Automated check

From the checkout root, use an environment containing the installed
native editor.

```sh
QT_QPA_PLATFORM=offscreen python -IB designer/tests/qt_insert.py -v
```

The Qt tests (`7d29a570:designer/tests/qt_insert.py`) exercise keyboard selection and
cancellation, public review and refusal, a guarded table save with
exact Python bytes, and visible focus in a 340 × 290 insertion window.
A separate test checks module selection among 1,000 synthetic entries
with the same function name. Discovery performance and human screen
reader use need separate trials.
