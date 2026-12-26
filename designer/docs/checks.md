# Check reading order and behavior

On the [desktop](native-checks.md), choose **Edit → Accessibility and behavior**.
In the browser choose **Accessibility and behavior** below Layers. It uses the current
preview, including unsaved changes. If the preview is updating or an edit
failed, resolve the edit or undo it before opening the review.

## Follow a form submission

In **Design**, select a form in Layers. A solid blue outline marks
the selection. A dashed outline marks a table that refreshes after a
successful submission. A dotted outline marks a table that becomes
stale. Select a table to see its writer. In the inspector, use the
named connection buttons to travel in either direction. Repeated
placements show their keys. Two placements of the same Python function
can have different connections.

**Preview** hides the outlines. No reader runs. Follow the links in
Python to check access and side effects, and test failed submissions
in the running application.

## Find a skipped heading

1. In a copy of [the board](../../examples/board/board.py), add
   `hug.heading("Contribute", level=3),` after the page heading.
   Open `hug design --web board.py:home`.
2. Open the review. Under **Items to review**, activate **Check heading
   level**. Focus returns to that layer. Choose **Edit layout** and set
   its level to Heading 2. Reopen the review to see the new order.
3. Under **Actions and updates**, select the reader. Check the writer,
   page size and polling interval. The order shown follows the layout,
   including groups. Change the viewport and check for horizontal
   overflow. Verify focus and corrections separately in the live app.
4. Review the Python diff before saving. The review tool itself never
   saves changes, runs Python or submits preview inputs.

For an ordinary function, give two fields the same label. The review
links the repeated label to its field. Press Enter to select the layer,
then edit its label or add a hint. Keep the labels distinct even when
only one is required. A large report shows 40 entries per group. Choose
**Show more** to continue with keyboard focus on the next item.

## Scope

A heading jump or repeated label is a prompt for judgment. The editor
can recognize authored headings inside supported shared sections and
point back to the call. It excludes placeholder headings, sample states
and generated result headings. A page without an authored H1 may receive
a generated title. Dynamic content can change the reading order. The
form check compares primary public labels and ignores sample values.

The sketch can show field lists and known success options. It cannot
prove runtime tab order, accessible names for dynamic widgets, contrast
over every state, or authorization. In a trusted copy, use a keyboard
and screen reader to test labels, task completion, errors, reading order
and result announcements. Exercise narrow windows, large text, focus
after submission and updates while a second form has an unfinished
draft. Check both permitted and denied actions.
