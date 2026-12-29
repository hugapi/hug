> Historical Qt implementation. See the [Flutter editor guide](../flutter/README.md) for current builds.

# Try the native editor

Use a fresh virtual environment. Put matching protocol 28 hug and hug studio
wheels, PySide6-Essentials (6.8 to below 7) and matching shiboken6 wheels
for your Python and platform in a trusted wheelhouse. With that folder
available as designer/wheelhouse, install from the checkout root.

```sh
python -m pip install --no-index --find-links designer/wheelhouse --pre "hug[native,studio]"
cd examples/shipping
hug design file.py:calculate_shipping
```

The desktop opens by default. Use `hug design --web file.py:calculate_shipping`
for the browser editor. Add `--no-open` to print its private address.
A missing Qt installation stops desktop startup. Either editor can run
an ordinary function or a composed page on the desktop or the web.

Press **F1** for the [keyboard guide](native-keyboard.md). It works on
the welcome screen and inside the editor.

Work in a copy if you intend to save changes. Select Weight, change Label,
then choose Review changes. The preview is inert. Review the exact TOML
diff and save. Open the same file in the browser editor. The new label
should appear there too. To run a **trusted** example from the terminal,
use `hug ui calculate_shipping` or `hug web calculate_shipping`.
Running loads Python and can perform effects.

In an empty directory run `hug design`. **New function** lets you start
from typed inputs. **New page** starts with a route and layout. **Open**
can rescan the directory after you add a file in another editor.

In narrow windows, switch between Layers, Canvas and Properties with
Alt+1, Alt+2 and Alt+3. The **More** menu holds commands that do not
fit on the toolbar. Their File and Edit menu shortcuts still work.

To make a page, choose **New page**.
Enter the heading and route, then Preview page. Inspect the proposed
Python and access notes before approving the write. An empty project
has no provider and the new route is public. Only connect functions
safe for everyone who can reach that route. In an existing project,
choose the public option or a specific provider if offered. Check the
provider implementation in Python. Its signature cannot establish how
it will deny access or handle a request.
Use File → Undo page creation to review removal during this session.
Any changes to the saved file can prevent removal.

Open searches the current catalog without reading more files. Choose
Refresh list after adding or renaming a Python function. If you have a
draft, returning to the same function keeps your changes and Undo history.
When a source file disappears, check the path before reloading.

For a renamed input on a standalone function, choose Repair form settings.
Review which label and hint to transfer or discard. Choose what to do
with field order separately. Review the TOML diff and switch to the form
preview before saving. If the project opened with invalid settings, the
editor has no verified old field list and will ask you to check the file.

## Connect a form and a table in one save

Start with a module containing the [board functions](../../examples/board/board.py)
through `recent_posts`, before the page decorator. In that directory run
`hug design` and choose **New page**. For a local trial use fictional data.

1. Enter **Post board** as the heading. Check the new filename, route and access.
2. Select `create_post` as the form action and enter `Share a post` as the
   button caption. Under **Clear after success**,
   check only `text`. Set **Focus after success** to `text` to keep the
   address in place while preparing another message.
3. Pick `recent_posts` as the table reader. Add `created` and `text` in
   that order. Keep 20 rows per page. Check **Refresh table after success**.
4. For updates from other visitors, enter 30 seconds. Leaving the interval
   blank turns polling off. Changing the reader or page access resets the
   interval, page size, visitor filters and refresh connection.
5. Choose **Preview page**. Confirm that the address stays out of the
   table and check which functions run when a visitor submits or refreshes.
   Review the Python before saving. With the default filename, run
   `hug ui app.py` for a desktop window or `hug web --no-open app.py`
   to print the board's browser address.

If a reader offers visitor filters, use Space to check them in display
order. Uncheck and recheck one to move it to the end. Its choices and
default will be visible to visitors. Browser selections can appear in
URLs. Keep private values out of filter choices.

## Change a saved page

Open the whole Python file to work on links between its pages. To add
a route to it, use Page → Add page to this file. The destination module
stays fixed. Choose access explicitly for each new page, even when the
page you started from already has a provider.

In Layers,
select a form or table and open its options in the Page menu. Choose the
fields to clear or focus after success. For a table, review the visible
column order, row count, refresh event and polling interval. Polling
invokes the reader repeatedly when the app is running.

Choose a table and use Table key and filters to adjust its URL key or
choose the public filters offered to visitors. Review each change
separately. Filter choices can appear in browser history and server logs.
Choose a link to edit its label and local destination. For an image,
choose a mounted path and write alternative text or mark it decorative.
The desktop preview uses verified public input types and shows only
the filters a page selects. Unknown field types need inspection in
Python. No preview fetches media. Right-click a layer or open Page for the list
of commands.

Select the form on the board to see its connections in Properties.
Follow **Select recent_posts** to the table or select the table first
and follow the connection back. A dashed outline means a successful
submission triggers a read. A dotted outline means it marks the table
stale. Selecting a connection never calls either function. The editor
only traces unambiguous, explicitly named success events.

Use Page to insert content, change the address, or copy or move a layer.
Drag on the canvas or in Layers. Escape cancels a canvas drag.
Alt+Up and Alt+Down request a move among siblings. Clear the layer search
first. On a standalone function, reordering fields changes the TOML draft.
On a page, inspect the Python diff and access notes before you save.
Edit → Undo page change opens another review for the last saved operation.

If you change a form input in Python, Page → Repair form inputs can
offer to update affected clear and focus settings. Choose a replacement
for each old reference. Check all files in the diff. Undo restores the
old references and leaves your Python implementation alone. For a shared
form, keep the same page open while editing the writer. The desktop
needs a previous verified view to identify the former input.

Choose Insert shared section to place a verified display, table or form
helper. Select the destination and enter its arguments. Check the provider,
fields and effects in the review. If the command is disabled, open the
whole file and choose a saved group with a verified helper.

Select an existing call and choose Edit section text. “This use” changes
one argument. “Every use” changes a literal in the shared definition.
For a shared change, switch between the affected pages in the review.
Check who can see each one. Turning a shared literal into an input keeps
the old wording at existing calls. The editor refuses that operation if
it cannot account for all uses.

Site appearance keeps existing navigation unless you change it. Every visitor
can see the labels and paths in that menu. The destination still checks access.
Open the full file if a saved destination falls outside a single-page selection.

## Start from a Python signature

Use New function in an empty folder. Review the example shipping signature
or change the inputs and their order. Choose **Review function** and
switch to [Form preview](function-preview-native.md) to see the disabled
controls. Check the diff and the proposed source before saving.
Press F4 to find the new function's placeholder body. Use a
[configured editor](jump.md) or copy the location. Implement the body
in Python before running it. Undo function creation requires a separate
review and refuses to remove the function once it has changed on disk.

To create a page at the same time, enable the optional public page
in New function. Review both Python files and the unguarded route.
Save opens the function so you can implement it first. Use Open to
switch to the page. Reversing an unchanged pair reviews both files
again before removing or restoring them.

## Run a saved application

Select a saved ordinary function or a verified page with a fixed address.
Choose **File → Run app** (Ctrl+Return) for a desktop window or **File →
Run web app** for a browser. Review the file, destination and page address
before granting trust. For a web run, select the address in the status
bar to open it in your browser. For a registered standalone `@hug.ui`
form, choose **Run web app**. This starts `hug dev` with all the
application's web routes and source reload. See
[what each command runs](run.md#know-what-will-run).

On the desktop a guarded page opens a sign-in prompt. Canceling that
prompt does not call the identity provider. Check the application
window after launch. A process can start and exit with an error before
the window appears. The editor does not relay private console output or
automatically retry. Use a virtual environment with Python and hug installed
together. On Windows the native launcher starts with only the system
directory on the executable search path. Qt may add its own library directory.

Use the application's own close command after pending work finishes.
Stop app can force termination, interrupt writes and leave external
effects in place. The editor does not automatically restart a running
desktop application after changes. Stop it before grouped writes.
To open another desktop page with a different provider, stop the
running app, select the second page and review Run again. This starts a
new application with its own sign-in. From the terminal, use
`hug ui --page /review app.py` for a public page at `/review`, or
`hug ui --page /review --sign-in app.py` if the page requires sign-in.
Use `hug web --page /review --no-open app.py` to print the browser address.

If opening the project reveals an interrupted save, follow the recovery
guide. Back up the project first. The guide shows relative marker names
and does not open or restore the staged contents. Refresh the list after
manual comparison and repair. File → Recovery reopens the guide.

## How it works

Qt Widgets provides the menus, shortcuts, tree, preview, property controls
and dialogs. A single worker exchanges UTF-8 JSON lines with the installed
Rust editor over private pipes. The desktop consumes static descriptions,
never HTML or JavaScript. Both editors check the source revision and
reviewed digest at save. Neither loads the project for discovery or preview.
A clean editor reloads an external change. With unsaved edits, choose
**File → Compare with disk** (Ctrl+Shift+R). Compare the original,
the latest disk settings and your draft. **Keep draft** leaves everything
untouched. **Reload** discards your draft after confirmation.

For matching function inputs, **Reapply and review** keeps independent
settings from disk and uses your draft for any named conflicts. The
field order counts as one setting. On a public page, only wording,
button captions and heading levels can be reapplied, and only when
the visible structure and controls still match. Read the Python again
before running it. The editor checks a fresh preview, then shows the
new diff. Going back from review lets you undo to the latest disk
settings. A competing write during comparison or review blocks saving.

## Evidence and limits

Linux x86-64, CPython 3.15.2, Qt and PySide6 6.11.2, hug wheels from 3c0635de and c36c5871.
The installed desktop tests (`7d29a570:designer/tests/qt_desktop.py`) run offscreen.
They exercise a canceled diff, label undo and redo, explicit save,
a board heading, external conflicts, a new page and reviewed removal
and restoration. A web editor API test reads the saved native label,
writes another label and observes native reload. The canvas checks (`7d29a570:designer/tests/qt_canvas.py`)
include long forms, wide tables, inert file inputs and opaque controls.
The linked board round trip (`7d29a570:designer/tests/qt_roundtrip.py`) creates Python in
the native editor, changes a heading and button through the web API,
rejects a stale save and reopens in a fresh native session. It checks
the public columns and the writer's success connection.
The page dialog checks (`7d29a570:designer/tests/qt_create.py`) include a linked reader
and refusal of an account-bound writer on a public route. They also
exercise an attached guarded route and a provider change before save.

The section checks (`7d29a570:designer/tests/qt_section_edit.py`) cover local and shared
wording, parameterization, and refusal after a dependency changes.
The installed round trip also reviews both a guarded and a public
placement before saving and undoing a shared change.

These automated checks do not establish full parity or human usability.
Accessibility, performance and platform verification remain release work.

### Moving and copying saved layers

In Layers or Canvas, use the system Cut or Copy shortcut on a saved layer.
Choose a group to append to it, or a leaf to insert after it. Paste opens
the Python diff. Cutting alone leaves the source in place. Cancel the review
to try another destination, or press Escape in Layers or Canvas to discard
the placement. This reference is private to the current saved page revision.
It never replaces the system clipboard. Saving, changing the draft or opening
another page clears it. An external edit invalidates the reviewed source.

See [comparing disk and draft settings](native-comparison.md) for conflicts
and reopening changed files.

### Previewing, inserting and closing

Use [Sample output](native-samples.md) to test wrapping with local text.
On a saved page, [search components](palette-native.md) by role or source
file. To close the native editor, close its window. On Unix, Ctrl+C in the
launching terminal requests the same checks. A pending save or open dialog
can block closure. Finish or cancel the current operation and close again.
Canceling a discard prompt leaves the draft open.

On an eligible public page, [create a reusable section](native-section-extraction.md)
from a nested group of headings and text. Review the new public function and
the replacement call together.

To check dialog cleanup across suites, run the installed wheel in a fresh
Qt environment from the checkout root.

```sh
QT_QPA_PLATFORM=offscreen python -IB -m unittest discover -s designer/tests -p 'qt_*.py'
```

The shared process can expose a dialog left open by an earlier test.
For example, closing a function review returns to editing, so tests must
also dismiss the underlying form. Run individual files separately when
isolating a failure. The shared Linux run with wheel `3eb31770` passed
185 tests and left no active modal dialog after any case.

### Review the current preview

Choose [Edit → Accessibility and behavior](native-checks.md) to inspect heading order,
form inputs, visible columns and connections. Select a finding and press
Return to jump to its layer. While a preview is pending or invalid,
correct or undo the edit first. Run the app separately to test focus,
permissions and the actual submission. The static review cannot verify
these properties.

Only one recovery check can run at once. A late response leaves an open
dialog alone. Dismiss the dialog and choose **File → Recovery** again
to check for interrupted saves. Removing a page clears the selection,
layer search, preview data and connection outlines.
