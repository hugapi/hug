# Start offline in a blank folder

In the private beta terminal, run `cd ../blank` from shipping.
If you already have work there, create a fresh folder instead.
Use fictional data. Run `hug docs --manual` for local help and press
Ctrl+C to return to the prompt.

1. Save one [typed function](1.-first-steps.md#add-an-option) in `file.py`.
   Import `Literal` from `typing` for choices. Use an empty string default
   for optional text. Run `hug list` to check what Hug found.
2. Run `hug ui file.py` for the desktop or `hug web file.py` for the browser.
   After edits, close the window or stop the server with Ctrl+C, run
   `hug check --strict file.py` and launch again.
3. For saved history, see the [board source](2.-message-board.md#board-source).
   It records UTC time on save, stores rows in local SQLite and connects
   `hug.table` to the form's success event on a page at `/`.
   To [correct one record](2.-message-board.md#correct-a-saved-record),
   pass its ID, observed revision and the fields to change. Review the
   latest row before resolving a conflict.
4. Decide [what clears and where focus returns](form-success.md).
   Try an invalid entry, correct it and check that exactly one row appears.

Add another choice. Reopen from the same folder in the other interface
and check that earlier entries still appear.
