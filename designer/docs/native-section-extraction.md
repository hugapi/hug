> Historical Qt procedure at `7d29a570`. For current desktop builds see the [Flutter editor guide](../flutter/README.md).

# Turn a saved group into a reusable section

Open a public page in [hug studio](native.md). Save or reset any pending
edits and stop the running app. In **Layers**, select a nested row or
column containing only headings, text and other unkeyed display groups.

1. Choose **Page → Create reusable section**.
2. Enter an unused public Python function name such as `pickup`. Use a
   letter first, then ASCII letters, digits or underscores.
3. Choose **Review section**. Check the access notes, Python diff and
   preview. The group moves into a public function in the same file. The
   page calls the new helper at the original location. No route is added.
4. Check that the wording and comments can be shared with anyone who can
   import the helper. Confirm your review and choose **Save page change**.

In the [library example](../../docs/extract-section.md), the second child
of the page becomes `pickup()`. Comments inside the group move with it.
A comment next to the placement stays on the page. To share the same
instructions on another page in this file, choose **Insert shared
section** there. Future edits to the shared definition affect every use.

**Edit → Undo page change** lets you review restoration of the original
group. Review **Redo page change** to restore the helper. If another
editor changes the file, inspect that change and reopen before reviewing
again. A name conflict can also come from code outside the current
selection. Pick a different name and review the new diff.

## Scope

The selected group must sit below the page root. The editor checks the
saved page registration before proposing a public helper. Guarded pages,
keyed groups, unresolved layouts, links, images, shared calls and groups
containing forms or tables cannot be extracted. Keep protected wording
inside the guarded page.

The offscreen tests (`7d29a570:designer/tests/qt_section_extract.py`) use disposable files
and the installed editor to check keyboard use, placement, name conflicts,
review, cancellation, guarded content and stale writes. The editor uses
static source descriptions throughout. The tests do not run the application.

```sh
QT_QPA_PLATFORM=offscreen python -IB designer/tests/qt_section_extract.py -v
```
