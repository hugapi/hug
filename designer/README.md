# hug studio for hug 3

Open a project with `hug design .` or `hug design --web .`. Select a form,
field or result on one canvas. Switch between **Desktop**, **Tablet** and
**Phone**, or choose **Compare** to see the same draft at two sizes.
Styles apply to all platforms unless you set an explicit override.
[Try the activities walkthrough](VISUAL_AUTHORING.md) or
[start with a blank folder](flutter/README.md). Preview is static.
Run imports trusted Python and may have lasting effects.

The private Linux build uses Flutter for both hosts. Install a matched
set of hug, hug-studio and hug-flutter wheels in a fresh environment.

```sh
python -m pip install --no-index --find-links designer/wheelhouse --pre "hug[app,studio]"
```

Run these commands from the project directory. Replace `TARGET` with a function name such as
`calculate_shipping` or a page module such as `board.py`.

| Task | Desktop | Browser |
| --- | --- | --- |
| Open the editor | `hug design TARGET` | `hug design --web TARGET` |
| Run trusted Python | `hug ui TARGET` | `hug web TARGET` |

Either editor can launch a desktop window or a browser app for an
ordinary function or composed page. The [run guide](docs/run.md) covers
registered forms and access checks. To inspect
an ordinary form without importing Python, try `hug web --preview TARGET`.
For older development builds,
follow the [replacement instructions](tools/README.md#moving-from-the-earlier-editor-name).

On desktop, press **F1** for [keyboard shortcuts and a first edit](docs/native-keyboard.md).
For help while editing in the browser, open **Using hug studio** under Layers.
The guide works offline. Open **Keyboard shortcuts** beside it to find
commands for moving, copying and reviewing changes.

In the native or web editor, press **F8** for **Extension panels**.
The Flutter dialog lists all installed panels together. Scroll to read
their documentation and press Escape to return. Panels show text and related public
operations. For example, the task panel describes how to review a project
plan without submitting jobs. Reopen the browser editor after installing,
disabling or removing an extension. Use `hug extensions check` if a panel
is missing or unavailable.

Try [calendar.isleap](docs/libraries.md) to inspect a Python library or [save a regression example](docs/examples.md#save-a-regression-example) for the shipping calculator.

For a self-guided exercise, try the [owner walkthrough](research/trials/owner.md).

## Start in an empty folder

With the matching development pair installed, run `hug design` on desktop
or `hug design --web` in the browser. Choose
**New function** to define inputs and preview the resulting form. Review
the generated Python before saving. Use your editor to replace the
placeholder. Follow [the typed function tutorial](docs/functions.md)
through a real submission in an installation with hug alone. To create
both a function and its own page, try [a print studio quote](research/acceptance/paired.md).
That option adds an unguarded route. Review both files before saving.

## Open several tools together

From the folder containing your Python files, try `hug design .` or
`hug design --web .`. A short pair of ordinary functions opens together
when both qualify for forms. Select a field or result to edit it.
With a larger set, search by Python name, relative path, signature or
summary. Use the folder or module name to distinguish repeated names.
See [layout preferences and running the selected module](docs/adaptive.md).

## Try the shipping calculator

### Desktop

With the desktop installation above, copy the plain calculator into
an empty folder and open it by name.

```sh
WORK=$(mktemp -d)
cp examples/shipping/file.py "$WORK/"
cd "$WORK"
hug design calculate_shipping
```

Select **Weight** and change **Label** to **Package weight (kg)**.
Choose **Review changes**. Check that only `file.hug.toml` changes,
then save. Close the editor and run `hug ui calculate_shipping`.
A weight of 10 should give 12.5, or 45 with **International** selected.
Close that window and try `hug web calculate_shipping` to check
the same label in the browser. Both versions run the saved Python.

For a page, try [finding a function](docs/palette-native.md) and
[extracting a reusable section](docs/native-section-extraction.md).

### Browser

Build the two wheels from the same complete checkout using the
[installation rehearsal](tools/README.md). The following commands assume
a POSIX shell and CPython 3.12 at the repository root. The build needs the
development tools listed in that guide. Installing the resulting wheels
in a fresh environment needs no network connection or frontend toolchain.

```sh
ROOT="$PWD"
WORK=$(mktemp -d)
python3.12 -m venv "$WORK/venv"
. "$WORK/venv/bin/activate"
python -m pip install --pre --no-index --find-links "$ROOT/designer/wheelhouse" hug-studio
mkdir "$WORK/shipping"
cp examples/shipping/file.py "$WORK/shipping/"
cd "$WORK/shipping"
hug design --web calculate_shipping
```

Use `--no-open` to get a private local link. Keep it to yourself. The
editor session can write to the selected project. Stop it with Ctrl+C.

1. Select **Weight** on the canvas. Type **Package weight (kg)** in
   **Label** and **Include packaging.** in **Hint**.
2. Select the last layer, the submit button, and change its caption to
   **Get quote**. Try **Phone** and **Preview**. Enter a sample weight.
   The disabled button cannot submit. Change the example result by
   selecting **Result** in Design mode. Try [preview states](docs/examples.md)
   for long results and invalid inputs. Samples stay in the tab.
3. Select a field in Layers. Use Alt+↓ to move it, then Ctrl+Z to undo.
   Ctrl+S opens **Review changes**. Use Command on macOS. Check the diff
   for `file.hug.toml`, then choose **Save changes**. No Python changes
   are needed for this form.

The resulting companion contains only the choices that differ from hug's
defaults. A new file for this exercise looks like this.

```toml
[calculate_shipping]
button = "Get quote"

[calculate_shipping.fields.weight]
hint = "Include packaging."
label = "Package weight (kg)"
```

Stop the editor. In this **trusted copy** run `hug web calculate_shipping`.
This imports Python. Enter 10 and leave International unchecked. **Get
quote** should return 12.5. Stop it and reopen hug studio. Select the
first layer, restore inferred properties, and review the diff. Saving
removes these settings. A companion can hold other functions, so review
the scope before deleting any file by hand.

For multiline inputs, [try the CSV converter](docs/text.md). You can
adjust the height of a text area and keep wide result lines together.

When you add or rename Python functions outside hug studio, open
**Choose a function or page** and [refresh the list](docs/rescan.md).
A single-function launch stays scoped to its original name and file.

Use [Accessibility and behavior](docs/checks.md) to check labels and
headings, follow updates and jump to a layer before saving.

## Customize an address inside a record

Open the [nested shipping example](../docs/records.md) with
`hug design --web quote`. Select **Zip Code** inside **Address**. Check the
path `parcel.address.zip_code` in the inspector and change its label to
**Destination ZIP**. Review the quoted field name in the companion.

```toml
[quote.fields."parcel.address.zip_code"]
label = "Destination ZIP"
```

Use Alt+↑ or Alt+↓ in Layers. Moving past a sibling input changes their
order. Moving past the boundary of **Address** moves the address together.
Moving past the boundary of **Parcel** moves the entire parcel.
In a page form, choose an individual input for clear or focus after success.
A group has no single input to receive focus.

## Format numbers in a result

Select the result for a list of records. Choose **Automatic**, **Table**,
**Cards**, **List** or **Grid**. Under **Number display**, set decimal
places for a visible integer or float. **Original** shows the source
number. The display uses a decimal point and rounds ties away from zero.
Search matches the visible text on the loaded page. The underlying
numbers stay unchanged.

Try two decimal places in **Shared**, then **Original** in **Narrow**.
A target override replaces the full set of number formats for that target.
**Reset decimals** returns to inheritance. Review the layout diff to see
exactly which fields change.

## Reuse a result view

Suppose `stock()` and `reserved()` return lists of the same dataclass.
Choose the table, card or custom view for **Stock Result**. Select
**Reserved Result**, choose **Use another result view**, then **Follow
stock**. The reserved results now use the stock display rules at every
width. The link replaces the previous mapping on the destination. Check
the columns in each preview, especially any that were previously hidden.

The link shares presentation only. Each function keeps its own access
checks, records and refresh schedule. In the running app you can search
one table without filtering the other. Use **Edit view on stock** to
change both. Choose **Detach and keep appearance** to make a separate
copy, then edit it independently.

Both readers must be visible in the same module with matching public
field names, order and types. Studio offers only readers with a saved
or drafted view. Disconnect prefills first. You cannot follow a reader
that already follows another. If a type changes, review the proposed
unlink before saving. An automatic replacement view can show additional
public fields. Missing or ambiguous readers can require a manual edit.

## Inspect the post board

```sh
mkdir "$WORK/board"
cp "$ROOT/examples/board/board.py" "$WORK/board/"
cd "$WORK/board"
hug design --web board.py:home
```

Select the form. Choose **Show table** to follow its connection. With
one writer, use **Connect form**. With several writers, **Table events**
lets you check every form that should trigger a read. Choose **Mark stale**
and one form to show a notice instead. Polling continues independently.
**Disconnect** removes all success connections to this table. Review
the Python diff before saving. A table that notifies other signed-in
users needs a Python edit so you can check who receives the notice.

To trace a fixed public destination in the same file, choose **Design**
by the form or link. The destination lists its incoming connections.
Choose **Show success from** or **Show link from** to return to the
exact component. These controls inspect source without submitting forms.

Use [Success settings](docs/layout.md#reset-a-shared-kiosk-after-each-post)
to choose which fields clear and where focus returns. Follow the link
to the table. [Table options](docs/table.md) lets you reorder columns,
change the page size and adjust automatic refresh. To let visitors choose a category,
switch to the [two-book filter example](docs/filters.md). The board reader
has no category input. On the board, choose **Preview** and **Sample rows** to
check the column headings with fictional data. For two independent tables,
try the [notebook exercise](docs/repeat.md). The layout is a sketch. It has no live rows,
session or working submission. Choose **Edit layout** to change the
heading, add display text or set a caption. **Review changes** now shows
a Python diff. Save only when it matches your intent. Check the result in
your normal editor. The [board walkthrough](docs/layout.md) explains the
allowed edits and why some code remains read-only.

To try the trusted board outside the editor, use `hug web --no-open board.py`
and visit the printed address. Stop it with Ctrl+C. With desktop support,
run `hug ui board.py` to open the same board in a window. Submitting in
either app stores a post in the local database.

## Build a page

Use `hug design --web .` in a disposable project. Start with **New page** and
choose a heading, module, function and route. Add a heading or text, or
select an ordinary function from the component list. A table needs an
explicit set of columns. A form can trigger a table refresh after a
successful submission. Inspect the Python, imports, guards and effects
before saving. Opening or previewing a draft never starts the app.

For a saved literal page, **Manage page** offers route changes, copying,
removal, adding another page and changing a table's refresh connection.
These operations can change who can reach the same underlying data. Check
callers, links and access before saving. See the
[board creation tutorial](docs/creation.md), [page management guide](docs/manage.md),
[source navigation](docs/jump.md),
[optional creation history](docs/history.md) and [trusted local run](docs/run.md).
Use **Run locally** only after reviewing the application and its environment.

## Style an application

For a link inside the page, try [a guarded staff desk](docs/links.md).
Try the [print studio](examples/studio/app.py) with `hug design --web app.py`
from a disposable copy of its folder. Open **welcome** and select
**This week at the press**. Choose **Edit this use** and check the Python
diff. The second page keeps its own title and uses the same schedule.

For local media, [add an image and describe its purpose](docs/images.md).

Open a composed page with **Manage page** → **Site appearance**.
Choose **Classic blue** for serif headings and a deep blue accent, or
set the accent, typography and spacing independently. Each option applies
to the composed pages in this module. The default app starts with your
content. hug studio branding stays in the editor.

Use [a reusable Python section](docs/components.md) to give two pages
the same layout and different hours. Edit one call or review a shared
reminder across both pages.

Add links in the order readers should see them. Anyone who can see the
menu can learn the labels and paths, including links to guarded pages.
Keep the list empty for a theme with no navigation. Preview and review
the resulting `hug.site` declaration before saving. Try the
[portfolio tutorial](docs/site.md), then [share a studio notice across
pages](docs/sections.md) and preview each use before changing it.

For existing controls see [insertion](docs/insert.md),
[removal](docs/remove.md), [guarded captions](docs/guarded-display.md)
and [renamed fields](docs/page-repair.md).

## Further reading

- [Design principles](VISION.md), [roadmap](ROADMAP.md) and [research](RESEARCH.md)
- [Architecture](ARCHITECTURE.md), [hug compatibility](INTEGRATION.md) and [security](SECURITY.md)
- [Contributing](CONTRIBUTING.md), [timings](BENCHMARKS.md) and [maintenance trials](research/trials/README.md)
- [Board with two readers, draft preservation and a real refresh interval](research/acceptance/board-watch.md)
- [Two-desk library exercise](research/acceptance/README.md)
- [Personal expenses and approval queue](research/acceptance/expenses.md)
- [Reporting and reviewing issues with separate access checks](research/acceptance/issue-desk.md)
- [CSV conversion](research/acceptance/converters.md) and [choosing a PNG](research/acceptance/png-picker.md)
- [Reusable components with documented inputs](docs/components.md)
