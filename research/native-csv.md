# Copy a CSV result from the native desktop

Try [the standalone converter](../examples/csv_tool/file.py) with its
[presentation settings](../examples/csv_tool/file.hug.toml). Install the
[native extra](../docs/installation.md#add-just-the-features-you-use) and run
`hug ui --native convert_csv` in a directory containing those two files.
The default conversion reads comma-separated rows and writes tab-separated
rows. Paste this example, including the newline inside the quoted cell.

```csv
001,"Café, Inc.","line 1
line 2"
002,"雪 ""tea""","notes"
```

Choose **Convert CSV**. The read-only **Converted rows** area receives
focus. Select all and copy to transfer the result as plain text. The first
code is still `001`. If a spreadsheet displays `1`, check how that program
imports numeric-looking text. Select **tab** as the input and **comma** as
the output to try the reverse conversion.

## What the check establishes

Run from the checkout with an installed wheel and PySide6.

```sh
python -IB -m unittest discover -s tests -p test_desktop_csv.py -v
```

The test (`7d29a570:tests/test_desktop_csv.py`) copies the unchanged example
and sidecar into a temporary package. A timer in the package initializer
drives the installed CLI. Clipboard operations run in the child process
only after Qt reports its offscreen platform. The trial compares Ctrl+A,
Ctrl+C on the output with a direct Python call on the same input. It also
checks Ctrl+V, delimiter choices, trim, a trailing empty cell, embedded
tabs, escaped quotes, a nonbreaking space and a multiline quoted field.
A long result scrolls horizontally with `wrap_result = false`. An invalid
submission hides and clears the previous result.

On Linux with PySide6 6.11.2, the default Qt plain-text copy converted a
nonbreaking space to an ordinary space and a CRLF record separator to LF.
This matters when the same result contains a quoted LF inside a cell.
The result control (`7d29a570:python/hug/_desktop_result.py`) keeps the original
text until the document changes. Copying the entire selection supplies
that text, including the converter's CRLF separators. Copying part of a
result uses the selected text with LF paragraph breaks. The trial selects
a cell containing a non-BMP character and a nonbreaking space to check
that adjacent cells stay out of the selection.

Input uses a multiline editor. Pasting CRLF or CR line endings into it
can turn them into LF before Python receives the data, including inside
quoted cells. Use the Python function directly for exact input line
endings. The trial uses LF input and checks Qt's in-process clipboard.
It does not measure OS clipboard conversions or another program's import.
