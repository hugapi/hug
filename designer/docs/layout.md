# Review a literal page edit

The [board](../../examples/board/board.py) separates the action that adds
a post from the page that arranges the controls. To work on the page,
open the file from the board directory and select `home`. Opening the
`create_post` function on its own addresses a temporary form instead.
That separate workflow keeps [presentation changes in TOML](storage.md).

```sh
hug design --web board.py
```

## Navigate Layers

With a page layer focused, use ↑ and ↓ for adjacent items, ← for the
parent and → for the first child. Home and End select the first and
last listed layers. A selection clears the layer search and reveals
the item in the full hierarchy. Press Enter for its first editable
property or action. On a wide screen, clicking the canvas also scrolls
the selected layer into view without transferring keyboard focus to it.

## Move a layer on the canvas

In **Design**, drag **Post board** onto the form below it. A blue line
shows where the heading will land. Press Escape before releasing to
cancel. On a saved board, the review shows the final position and the
Python diff. Moving a heading past the form can appear in the diff as
moving `composer` above the heading. Check the preview and cancel or
save. In **Edit layout**, moving a display item updates the draft.
Ctrl+Z undoes that move. Use Command on macOS.

To move among siblings without dragging, focus the item in **Layers**
and use Alt+↑ or Alt+↓. For a saved page, **Move component** lets you
choose the destination and position. A blue outline around an entire
group means a drop will append the item inside it. A group needs at
least one remaining child. For a narrow screen or an offscreen
destination, use the position controls.

On a standalone form, dragging a field onto another field updates
the field order in the draft. Review the TOML before saving. Switch
to **Preview** to try sample inputs without rearranging them.

## What a change means

Suppose you want a heading of **Dispatches**, a **Share** button and an
instruction above the form. Compare these changes with the original
source before saving.

```diff
         clear_on_success=["text"],
         focus_on_success="text",
+        button="Share",
     )
     return hug.column(
-        hug.heading("Post board"),
+        hug.heading("Dispatches"),
+        hug.text("Use fictional posts."),
         composer,
         hug.table(
```

The caption belongs to the existing `hug.form` call. The page positions
that form by referring to `composer`. Its success event still refreshes
the table. The selected columns, reset and focus behavior, route, post
validation and storage remain as written in Python.

hug's [inert sketch](../../docs/page-preview.md) shows declared labels and
structure. A form shows its submit caption below the inputs. Selecting
the caption selects its form. The caption stays out of the heading list.
The preview does not call the page function, submit a form, fetch data
or prove authorization. Only start a trusted application deliberately.
With the editor closed, run `hug web --no-open board.py` and open the
printed address to exercise your own copy.

## Reset a shared kiosk after each post

Select the saved form, open **Success settings** and check **email**
as well as **text**. Choose **email** under **Focus after success**.
Review the exact changes to `clear_on_success` and `focus_on_success`.
Check the action, the account provider and the inputs the next person
will see. Acknowledge and save. The table connection stays in place.

In a trusted local copy, submit a blank message with a valid fictional
email. Correct the message and post again. Only the successful post
should clear both inputs and return focus to email. The browser's
autofill history and the stored post are separate from these controls.
**Undo page change** lets you review the previous behavior. To turn
off explicit resets, uncheck every field and choose **No explicit focus**.

Choose an individual control for focus. A record such as `parcel` can
group several inputs. Review nested controls and unresolved annotations
in Python. Existing unrecognized choices remain untouched.

The [browser test](../tests/test_editor.py) opens a separate local worker
after comparing all source bytes. The [provider test](../tests/test_actor_runtime.py)
checks two placements of one action, an invalid field, an attempted
account-field edit and a provider change between review and save.

## Editing boundaries

[The Rust transformer](../src/layout.rs) accepts a specific page and
ordered operations on the current draft. Each operation addresses the
result of the preceding one. The root is `[]` and the second child of
the first group is `[0, 1]`. The browser supplies intentions. Only hug's
import-free description supplies source offsets.

| Operation | Scope |
| --- | --- |
| Text | Replace one literal heading or text value. |
| Level | Change a heading's level from 1 to 6, adding the keyword when needed. |
| Button | Rename a form caption, adding a missing keyword when unambiguous. |
| Insert | Place a heading or text in an existing row or column at a chosen index. |
| Move | Place a heading or text at its final index among its siblings. |
| Duplicate or remove | Copy a literal display item beside itself or remove it from its parent. |
| Wrap | Place a heading or text inside an unkeyed row or column. |

Editing changes individual byte ranges and reparses the entire draft
after each operation. It verifies the route, order of forms and tables,
keys, bindings, public selections and event references. Move and copy
operations cannot add or remove actions or data readers. To change logic,
edit the Python yourself and review the resulting page again.

A page with an ambiguous route, conditional branch, unsupported call,
shared heading variable or other opaque expression stays read-only.
Use UTF-8 source without a byte-order mark. A comment between siblings
or extra grouping parentheses can block structural changes. Ordinary
literal replacements can still preserve a nearby comment. Display edits
take nonempty single-line text. New strings use double quotes and escape
embedded quotes and backslashes. A batch accepts at most 128 operations
and 256 KiB of draft growth. Review smaller batches for larger changes.

## Evidence and limits

Run `cargo test --locked layout::tests` from the designer directory.
The board test compares the exact bytes of the change above, reparses a
second edit and checks that the form still refreshes the same table.
Other cases cover nested insertion, two forms using the same callable,
Unicode, CRLF, hostile strings, stale paths, comments, protected pages,
ambiguous definitions and unsupported operations.

Run the [installed page checks](../tests/test_layout_runtime.py) in the
[two environments used for the form suite](runtime.md).

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_layout_runtime.py" -v
```

Four checks passed on Linux with CPython 3.12 and a separate hug-only
worker at 4f264394. They compare exact bytes through preview, review,
save and reopen. The second edit changes **Share** to **Send**. An
import marker stays absent. A conditional page remains opaque, including
when a client tries to change it through the form editor. External edits
to Python or TOML invalidate a pending save.

Only after checking the saved bytes does the suite start the trusted
original and edited boards in separate temporary directories. Each denied
a submission without a session, returned field errors without creating
a database, accepted 21 posts and paged through them in another session
without exposing the email. Markup retained the email and requested focus
on the empty message. A fresh CLI process returned the public fields of
the newest 20 posts.

That rehearsal checks trusted application behavior separately from
editing. It provides no browser focus, unaided usability or deployment
evidence. See the [maintenance study](../research/layout-edits.md) and
[HOPE 313](https://github.com/hugapi/HOPE/blob/087fbe4c9665e737840cbda24aefd98b1ce7b3f0/all/HOPE-313--Visual-Interface-Authoring.md)
for the wider evaluation.
