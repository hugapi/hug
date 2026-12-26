# Arrange a project in hug studio

Start with the [shipping example](../../examples/shipping/file.py) in a
disposable directory. Add this second function to the same file.

```python
def sum(number1: int, number2: int) -> int:
    """Adds 2 numbers together"""
    return number1 + number2
```

Open the directory with `hug design .` or `hug design --web .`. Both forms
use sample controls. Select Weight to change a label, or select the result
to add guidance. Review and save the changes to `file.hug.toml`. Return to
the overview to arrange the two forms. A named launch like
`hug design file.py:sum` stays on the one function.

## Follow the layout through a package

Imagine two files named `delivery/north/tools.py` and
`delivery/south/tools.py` with the same calculator names. Start in the
directory containing `delivery`. Open the project layout and choose a grid.
Select `delivery/north` and choose a stack. Finally select the northern
`tools.py`, choose a sidebar and move Sum first. Review each proposed order
and its exact diff. After saving, the root `hug.layout.toml` might contain
the following preferences.

```toml
[project]
layout = "grid"

[packages."delivery/north"]
layout = "stack"

[modules."delivery/north/tools.py"]
layout = "sidebar"
order = ["delivery/north/tools.py:sum","delivery/north/tools.py:calculate_shipping"]
```

A local **Automatic** layout asks hug to choose for this group. Inheriting
the parent layout follows later parent edits. The displayed source tells
you which setting applies. Order is independent. A local list places the
named forms first, keeping inherited order for the rest. New forms can
join without editing that list. Reset the local settings to follow the
package again. Undo and redo each need their own review. An external
change can invalidate that review, even in another Python file. Refresh
the project and compare with disk before saving again.

Open a directory to change shared settings. A file-only session has no
authority to change the parent layout. Existing authored pages take
priority over generated previews. A private name, unresolved input or
provider requirement cannot be made runnable by reordering it.

## Group forms and hide a tool

In either editor open the project folder and select the northern module.
Edit its layout, select Calculate shipping and give it the group name
**Shipping**. Select Sum and give it the group name **Arithmetic**.
Move Sum first. Review the two groups and the exact TOML changes before
saving. A single review can include the group names, order and layout.

Clear the checkbox for Sum, review and save again. Its group stays on
disk. Sum disappears from the generated module and its Run list. Select
the module in the layout editor and check the box again to restore Sum.
At least one form must remain visible. To see how new tools fit, add a
third public function with typed inputs in Python and refresh. It joins
the ungrouped tools. The first visible member determines each group's
position.

**Hiding a tool does not restrict access.** Someone can still use its
explicit name, for example `hug ui delivery/north/tools.py:sum`. Running
the module still imports Python. Keep access checks in your application.

If a Python rename leaves old names in the module settings, use the
module reset and review exactly what will be removed. This resets the
local layout, order, visibility and groups together. Other modules and
the function's field presentation remain separate.

## Run just the reviewed module

Select a saved module in the overview. **Run desktop** and **Run browser**
each show the file and the functions that will be available. Check the
whole source and its dependencies before trusting the launch. Python can
execute package initializers and imports before you submit a form. Imported
code runs with your account's permissions. Canceling the review leaves
Python unstarted. Use **Stop** before changing the shared layout.

To try the result independently, close studio and run these commands
separately from the project root.

```sh
hug ui delivery/north/tools.py
hug web delivery/north/tools.py
```

Check that the sum of 12 and 8 remains 20 while the shipping price for 10
changes from 12.5 to 45 with International selected. Try the other module
and verify that it still uses the project layout.

The editor indexes the Python tree when opening the project and when
refreshing the list. A large project can take time to scan. The sidebar
opens a selected preview on demand. The [nested trial](../research/acceptance/adaptive-roundtrip.md)
records tested combinations and remaining limits.
