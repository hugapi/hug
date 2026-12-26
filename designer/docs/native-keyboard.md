# Use the native editor from the keyboard

Press **F1** or choose **Help → Keyboard shortcuts and guide** on the
welcome screen or in the editor. The guide shows shortcut names for
your platform. A command in the guide can be unavailable for the current
selection.

Use Left and Right on the tabs. Press Tab to enter a topic, then Page Down
or Page Up to scroll. Shift+Tab returns to the tabs. Esc closes the guide
and returns you to the editor. Opening help keeps your current edits and
any pending layer placement.

## Try one change

1. Open the [shipping example](native.md) and use Alt+1 to reach Layers.
   If focus is in Search, press Tab to reach the tree. Select Weight with
   the arrow keys.
2. Press Alt+3 to reach Properties. Change **Label** to `Weight (kg)`.
   Press Alt+2 to check the canvas. The preview uses examples and never
   calls the function. You can also select Result to
   [try a long sample](native-samples.md).
3. Choose **Review changes** using the shortcut shown on the **Save and
   run** tab. Check the TOML diff. Esc returns to the draft. To write the
   change, open the review again and choose **Save changes**.

The shortcut for Undo can apply to text while an input has focus.
Use **Edit → Undo** to undo a draft change. If another editor changed
the file, [compare with disk](native-comparison.md) before deciding what
to keep.

## Place a layer on a saved page

Clear the layer search. In Layers or Canvas, use Alt+Up or Alt+Down to
move among siblings. On a standalone form this changes the draft order.
On a saved page it opens a review.

For another destination, use Cut or Copy on an eligible layer, select
a group to append to it or a single layer to insert after it, then Paste.
Check the Python changes and access notes before you save. Cut leaves the
source intact until you save. Esc in Layers or Canvas cancels the pending
placement. This operation leaves the system clipboard alone.

To add something new, choose **Page → Insert component** and use
[Find](palette-native.md) to search by name, role or file.

## Run only trusted code

Choose **File → Run app** (Ctrl+Return) to open a trust review for the
desktop. Choose **File → Run web app** to review a browser launch.
Check the file, function or route and the project's imports. Approving
runs Python with your permissions. It can change files, contact services
or expose data. Cancel if you are unsure.

Let pending work finish. Close a desktop app normally when possible.
Use **Stop app** to end a local server. Closing a browser tab leaves the
server running. A forced stop can interrupt writes.
