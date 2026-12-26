# Preview different results

From the matching example folder, open the [shipping calculator](../README.md#browser)
with `hug design --web calculate_shipping` or the [post board](../README.md#inspect-the-post-board)
with `hug design --web board.py:home`. Select the field, form or table you want
to inspect, then choose **Preview**. On a page with several controls,
**Example for** selects one placement.
Use **Preview state** to see what happens to the available space.

- Choose **Long content** and switch to **Phone**. Look for important
  text pushed out of view and wide references that fail to wrap.
- On the shipping form, type a weight and try **Invalid input**. The
  selected field is marked as an illustration. Changing states keeps
  the weight. No validation or submission runs.
- On the board, pick the recent posts table and **Sample rows**.
  **Next** and **Previous** page through 1,000 fictional entries in
  groups of five. The editor creates just the visible rows from the
  table's displayed column labels. Your reader and page size stay
  unchanged. Try **Empty** to see the space without results.
- On a form, compare **Temporarily unavailable** with **Request failed**.
  The first illustrates a handler explicitly raising [`hug.Busy()`](../../research/busy.md)
  before any change. An ordinary request failure can leave the outcome
  unknown. Verify what happened before resubmitting. Neither example
  sends or repeats a request.
- Check **Loading**, **Access denied** and **Request failed**. Each
  example is labeled. Switch to **Default** or return to **Design**
  to clear the example. Escape also leaves the preview when focus is
  inside the canvas.

These examples help with spacing, wrapping and readability. They make
no prediction about who has access, when your handlers run or how they
report an error. The app cannot see the samples. The preview adds no
links, forms, scripts, storage calls or application requests. The editor
continues watching your source for changes.

To test behavior, review the application and its imports in a disposable
copy. Choose **Run locally** only when you trust the project. That starts
Python and can use its configured files, services and credentials. Test
real permissions, input errors and recovery there.

The [browser exercises](../tests/test_editor.py) check sample navigation,
keyboard operation, hidden columns, narrow layouts, unchanged files and
a Python import that would leave a marker if the editor ran it.
