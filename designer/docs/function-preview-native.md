# Preview a new function before saving

Run `hug design` in an empty folder with the [native editor](native.md)
installed. Choose **New function**. The starting example proposes
`calculate_shipping` in `actions.py`.

1. Choose **Review function**. **Python changes** shows the proposed file.
   Open **New file** to check the signature, defaults and placeholder.
2. Select **Form preview**. Weight is a required number and International
   is a checkbox. The preview uses sample values. The submit button stays
   disabled and no application code runs.
3. Choose **Back to inputs**. To try a menu, add a `str` input named
   `delivery`. Enter `standard` and `express` on separate lines under
   **Choices**. Select **Use a value** and choose `express`. Review the
   function again. Check the selected menu item in the preview and the
   `Literal` annotation in the Python.
4. To try a different design, return to the inputs again. To keep this
   one, review the Python, confirm that you will implement the function
   body and choose **Save function**. Previewing writes no files.

Use Tab to reach the review tabs and Left or Right to switch between
them. The editor checks the proposed Python each time you review. If it
cannot verify the controls, it returns to your inputs.

## Include a public page

Choose **Create a page for this function** and enter the page details.
Choose **Review both files**. **Page layout** shows the heading and form
as they will appear together. Check the input types and defaults under
**Function source**. The numbers and text in the layout are examples.

Anyone who can reach the running page can submit this function. Check the
route, imports, permissions and both diffs before saving. Keep the page
option off if access must be restricted. See [page access](native.md#change-a-saved-page)
for a separate page workflow.

## Finish the function

After saving, use **Python source** (F4) to find the file. Replace
`raise NotImplementedError` in your Python editor. The
[shipping calculation](functions.md) shows one implementation. If you
added a delivery menu, decide how each choice changes the price.
Only [run the saved application](native.md#run-a-saved-application)
once you trust the project and its imports.
