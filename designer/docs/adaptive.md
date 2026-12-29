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

The overview explains the layout choice. Short forms can share a grid.
A longer form or description may lead to a stack. A grid can also appear
as a single column in a narrow window. Compare the proposed layout and
its explanation with the saved choice in the overview before saving.

## Preview a size without creating an override

The canvas starts with one preview fitted to the available width.
Choose **Phone** or **Tablet** to check a smaller screen, then **Desktop**
to fit the canvas again. **Preview settings** lets you adjust the width
and simulate a platform such as Linux. These choices stay in studio.

Choose **Compare** for two synchronized views. In a narrow window,
switch between them using the preview icons. Choose **Single canvas**
to return to one view.

**Style** starts on **All platforms**. A shared edit applies everywhere
unless a more specific rule overrides that property. To make an exception,
open **Target filters** and choose the target explicitly. **Style sources**
shows which settings apply to the selected layer in each preview.

## Place tools side by side only on wide screens

Use a development build with matching arrangement support in studio,
hug and the Flutter app renderer. Older builds can reject this layout.

1. Insert a **Column**. Put the form and result inside it with **Nest in
   previous container**. Choose **Compare**. Both previews start with the same reading order.
2. Select the column, open **Style** and expand **Target filters**.
   Choose **Width → Wide** and set **Arrangement → Row**. Check the wide
   and narrow previews side by side. **Style sources** in each preview
   shows which rule is active.
3. Review and save. Only the container needs a new setting in
   `hug.layout.toml`. Its children keep their existing identities.
4. Close studio and run `hug ui .` or `hug web .`. Start a draft and
   resize. The wide rule applies from 600 logical pixels. The row can
   still wrap if its contents need more room.
5. To use the column everywhere again, return to the same target and
   choose **Reset target Arrangement**. Other properties such as gap
   and padding stay in place.

A **Grid** can also be chosen for the same items. A row's wrapping
switch only affects a row.

### Put recent entries first on phones

Select the container, open **Style**, expand **Target filters** and
choose **Narrow** under **Width**. Choose **Arrange items**, then drag
the result above the form or use its up arrow. The IDs beside the names
help distinguish duplicate labels. Choose **Apply order** and compare
the two previews before reviewing and saving.

The wide view still starts with the form. The narrow view presents the
result first, including in keyboard and screen reader order. Changing
the width keeps an in-progress draft. Reordering never changes who can
submit the form or which results it refreshes.

Use **Layers** to change the shared order. **Reset target Reading order**
returns to the inherited order without resetting the layout or spacing.

## Show the same records in another part of the layout

Select an automatic result and choose **Add second view**. Choose a
table, cards, list or grid. Move this view in Layers or drag it into a
different container. Use **Show original result** to change which
fields appear. Review and save the layout as usual.

Both views display the same loaded page. Applying a reader filter,
paging or refreshing changes both. Searching within the original is
local to that view. The second view has no submit, refresh or prefill
action. It shows absolute timestamps and follows the original's field
selection and decimal formatting for the current screen.

Keep the reader and a linked writer visible. Use automatic, table,
cards, list or grid on all source targets. Readers with a shared
presentation link or prefill cannot supply a second view. Remove the
second view before changing to an incompatible presentation.

## Copy a connected form and table into a public page

The inferred app already works on its own. Use this step when you want
a separate Python page with a route. Start with a single root module,
a writer and one unfiltered list reader. The module may link them
through `hug.refresh` or use a list that studio recognizes as a passive
snapshot. For a passive list, the new page changes behavior. It calls the
reader on opening and after each successful submission, and starts at the
beginning of the returned list. Review the function's effects first.

1. Open the folder in studio. Leave just the form and table visible.
   If their positions are automatic, choose **Pin form and table**.
   This records their current positions without adding a route. Review
   and save the layout. New eligible tools can still appear automatically.
2. Choose **Copy form and table to page**. Check which function anyone
   can submit, which reader runs on opening and after success, and the
   exact columns it exposes. Choose **Set up page** to continue.
3. Check the new file name, route, inputs, public results and refresh
   connection under **Review Python**. When the table has a saved view,
   check the new section in `hug.layout.toml` too. Cancel or approve the
   exact diff. **Undo** and **Redo** cover both files together.
4. Close studio. Run `hug ui app.py` or `hug web app.py` if you kept
   that filename. The new page imports the existing functions. Editing
   either layout later does not update the other one.

The new page preserves a saved button caption, clear and focus settings,
literal headings, paragraphs, plain rows and columns, and the success
connection. It uses a 20-row table and default field presentation. Flutter
also keeps shared, narrow and wide automatic, table or card settings with
their field order, title and subtitle. HTML keeps the table. **All public
columns are still exposed**, including any omitted from a card.

To trace a saved view, open **Compare page sizes**, select the table under
**Select layer** and open the style sources for each preview. To change
column order or add row editing, first choose **Reset table view** and
review the settings removal. This leaves the original module intact.

Keep the inferred layout for filtered or paged readers, custom result
views, styled containers, confirmation, prefill or private providers.
Review access in Python before making the new route available to anyone.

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

## Choose modules for a project or package

Open a directory with two public modules, choose **Edit layout** and
expand **Modules in this interface**. Clear the checkbox beside
`delivery/south/tools.py`. Under Automatic, new files still join the
picker. Turn on **Only selected modules** to keep the current selection
as a curated list. Clear every checkbox to start with an empty picker.
Review the exact change before saving. For example, the only new line in
an existing project table might be `included_modules = ["delivery/north/tools.py"]`.

Choose a package to narrow its list further. The paths still start at
the project root. Every applicable rule must allow a file. A disabled
choice means a different scope also excludes it. **Reset module choices**
clears just this scope's list and keeps the layout and order. Review the
diff before saving. **Review undo** restores the previous file.

**Run project browser** and **Run package browser** apply the saved rules
to the picker and search. Studio keeps excluded sources available for
editing. Direct launches remain available. Excluding a module does not
prevent imports by other code, including package initializers. Review
the selected module separately before allowing it to execute.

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

## Explore a large folder

When a folder has more than 256 discoverable Python files, both editors
start with **Browse project**. This threshold counts files, including
package initializers, before parsing functions. Navigation reads one
module at a time and may follow public re-exports. It does not import
the Python project. Smaller folders open directly in the editor.

* Select a module to see its definitions. Type in the filter to narrow
  the current list. Inspect the full module path when names repeat.
* If a module contains direct registrations, choose **Registration** to
  see registered definitions or one kind such as GET or CLI. Aliases and
  re-exports do not inherit these labels. A registration alone cannot
  tell you who may use an interface. Choose **Edit project** to inspect
  the authored application.
* Choose **Search project** to search public names, paths, signatures
  and doc summaries across modules. A search returns at most 100 hits.
  Check the skipped count and narrow a broad query. Select a hit to
  check the current module before editing. Search spans all registrations.
  To return to the filtered list without opening a match, use **Back**
  on desktop or **Back to module** on the web.
* Use **Edit function** for an unambiguous definition or **Edit project**
  for the full inventory. Editing first scans the project and checks the
  selection again. An alias can point to another module. Follow the
  displayed origin to edit the definition. Stubs and compiled modules
  are not editable source.
* A full scan can fail on an unrelated syntax error. The browser stays
  available. Fix the indicated file and retry, or open a specific file
  with `hug design path/to/file.py` for a separate, narrower session.

After a successful full scan, the editor uses the regular inventory
until you close the session. Refreshing that inventory checks the
entire tree. When launched on a directory, studio checks for newly
authored pages both before offering a module Run review and before
starting the reviewed application. If a page appears, refresh the
project and inspect that application. A file-only launch stays scoped
to the selected file. Pending saves take priority over the browser. The
[nested trial](../research/acceptance/adaptive-roundtrip.md) and
[discovery measurements](../benchmarks/adaptive_discovery.md) describe
the checks and remaining limits.

## Give a form its own appearance on a Python page

If the same function appears twice, use a distinct key on each form,
such as `hug.form(store, key="first")` and `hug.form(store, key="second")`.
On a public page, open **Style form · second**, choose **Text size**,
then **Compare page sizes**. In the style sources for a preview, check
the current value and the one you would inherit. Review the change
before saving. Moving the controls in Python leaves their styles
attached to the same keys. Use **Reset control styles** to follow the
page and site again. Page spacing belongs to the layout.

This editor supports explicit form and table keys on directly described
public pages. It skips shared sections, guarded pages, ambiguous keys and
children of keyed containers. Saved styles match the effective component
key on that page, even when a later Python edit reuses it as the default
function name. Check the appearance settings before reusing a key.
These choices affect Flutter apps. The HTML website keeps its own CSS.
