# Paste a spreadsheet and keep the columns aligned

Use the [installation rehearsal](../tools/README.md). Copy just
`examples/csv_tool/file.py` into an empty directory and run
`hug design --web convert_csv` there. The example in the repository also
includes a ready-made companion file. Leave it behind to try the edits.

1. Select the top layer. Set **Form title** to **CSV converter**.
   The browser tab uses this title too. Select **Text**. Change **Visible rows** from a single line to
   **8 rows**. This controls the height. People can enter more rows.
   Set **Hint** to “Paste rows here and choose the delimiter they use.”
2. Select **Result**. Set **Result heading** to **Converted rows**.
   Add a **Result hint** of “Copy the rows into your spreadsheet.”
   Change **Line wrapping** to **Keep lines together**.
   Paste a few lines with tabs into **Sample output**. Try the phone
   preview. A long line can scroll inside the result. In a running app
   the result accepts keyboard focus for scrolling.
3. In **Preview**, choose **comma** for Source and **tab** for Target.
   Paste two sample lines into the text area. These are visual examples.
   Nothing is submitted. Return to **Design** and set the submit
   caption to **Convert CSV**.
4. Review the exact changes and save. Your companion should contain
   these settings. Order and spacing may vary.

```toml
[convert_csv]
title = "CSV converter"
result_label = "Converted rows"
result_hint = "Copy the rows into your spreadsheet."
button = "Convert CSV"
wrap_result = false

[convert_csv.fields.text]
rows = 8
hint = "Paste rows here and choose the delimiter they use."
```

Reopen the form. Check each saved setting and the empty sample. To test
the transformation, stop the editor and run `hug ui --web convert_csv` on
the trusted copy. This executes Python. Submit the following with
**comma** and **tab** selected.

```text
code,city,parcels
001,Portland,15
002,Tacoma,12
```

Expect the leading zeros, row boundaries and one tab between columns.
Spreadsheet programs decide their own column types. Inspect the text
before importing into another tool.

## Restore a single line

Choose **Reset** beside **Visible rows**. This removes only the height
setting. Reset next to **Line wrapping** restores default wrapping.
Resetting the whole result also removes its heading and hint. Check the diff
for preserved unrelated hints, labels and other functions before saving.
Choosing **Always wrap** records an explicit true value.

hug accepts 2 through 40 visible rows for plain text and nullable text.
A choice, number or checkbox cannot have this setting. If a text input
becomes numeric in Python while the form is open, review the suggested
removal of the incompatible row count. Check the field order too.
[Repair](repair.md) requires a previous valid version in the same session.
If you open already incompatible settings, review the companion in a text
editor. These controls apply to the ordinary function form. A form on a
composed page has its own Python configuration.
