# Move a draft layer with Cut and Paste

In the browser editor, open a new page draft. Select a form, table,
heading, text or group in **Layers**. Press Ctrl+X or choose **Cut**
in Properties. The original stays in place until the move succeeds.
Use Command on macOS.

1. Choose the destination in Layers. Use the arrow keys or **Search
   layers**. A row or column accepts the layer at the end. A leaf
   accepts it immediately after that leaf.
2. To choose another position, select the destination and set
   **Position** in Properties. The list describes the layout before
   the move.
3. Press Ctrl+V in Layers or choose **Paste** in Properties. Check the
   new selection on the canvas. A successful move clears the layer
   search and focuses the moved layer. Ctrl+Z undoes the whole move.
   Ctrl+Shift+Z restores it.
4. Review the Python with Ctrl+S before saving. The move preserves
   existing bindings and connections. Check the order of the controls
   and which action refreshes each reader.

## Try it on a message board

Follow [Make the draft](creation.md#make-the-draft) up to the first
review. Select the table and choose **Wrap in row**. In Layers, cut
the form, select the row and set **Position** to before the table.
Choose **Paste form**. The row should contain one form and one table.
Select the table. **Refresh after** should still show
`create_post_form.success`. Review the diff and confirm there is only
one call to `hug.form`.

## Change your mind or recover

- Press Esc in Layers or choose **Cancel cut** to leave the page as it
  was. There is no undo step for a canceled move.
- Keep at least one child in every group. The outer column stays in
  place. Choose a destination outside the layer being moved and a
  position different from the current one.
- If you edit the draft before pasting, select and cut the layer
  again. A successful layout change clears a pending move.
- If a referenced Python function disappears and hug refuses the
  move, the layer remains at its original location. Resolve the
  missing reference before retrying. A retry still needs review.

Layer shortcuts act inside this tab. They leave the system clipboard
alone. Text fields keep their editing shortcuts. Use [Move](move.md)
to rearrange an already saved page. See the
[installed browser tests](../tests/test_cut.py) for connection,
selection, conflict and recovery checks.
