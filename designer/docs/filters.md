# Give a reader a category filter

Start with the [two-book example](../../docs/table-filters.md). Save it
as `app.py` without the line `filters=["category"],`. In the same directory
run `hug design --web app.py:library`. The table shows titles. The reader still
uses its default category.

1. Select the table in **Layers**. Choose **Table filters**.
2. Check the choices and default, then press Space on **category**.
   When you have several options, check them in the order visitors should
   see them. Uncheck and recheck one to move it to the end.
3. Choose **Review filters**. Check that only the intended table gains
   `filters=["category"]`. Check access for each category. A visitor can
   change the URL by hand. The choices, default and current selection are
   public information and can appear in bookmarks, history and logs.
4. Acknowledge the change and save. Check the preview. It shows the
   control without calling the reader or fetching a book.
5. In a trusted copy run `hug web --no-open app.py`. Open the printed
   address. Select **fiction** and **Apply**.
   Check that only Frankenstein remains, including with JavaScript off.
   Select **all** to restore both books.

To remove the control, uncheck **category**, review the removal and save.
Check any links you shared that included the old filter. For repeated
tables, search **Layers** by placement key. Each table has its own selection
and cursor. Applying a filter resets the cursor on that table.

## Create a page with a filter

Save just the imports and `books` function from the example in `catalog.py`.
Run `hug design --web .` and choose **New page**, then **Create draft**. Search
components for `books`, choose its table and enter `title` in **Public
columns**. Choose **Add table**. In **Visitor filters** check **category**.
The filter belongs to that table if you rearrange the draft. Review the
complete Python file, its route, reader import, public choices and access
before saving. The same steps work when adding a page to an existing module.

The reader needs a public keyword-only string `Literal` with a default
among its choices. Keep permissions and row selection in Python. A filter
cannot add visible columns, grant access or turn a private input into a
public control. The [installed tests](../tests/test_table_runtime.py)
exercise independent selections, removal, guard changes, undo and redo.
