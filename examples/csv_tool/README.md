# Convert a spreadsheet export

From this directory, with the development wheel installed, run
`hug ui spreadsheet_to_csv`. Paste a small block of spreadsheet cells into
the eight-row text area. For example, copy these tab-separated rows.

```text
code	company
001	Oak, Inc.
002	Cedar
```

The result is CSV. The company name containing a comma is quoted, and
the account numbers keep their leading zeros.

```csv
code,company
001,"Oak, Inc."
002,Cedar
```

The optional browser task in `app.py` uses Hug's `TextArea` hint. It calls
the standard-library converter in `file.py`. You can copy that file alone
to use the converter without Hug.

For other delimiters, try the general command with a semicolon export.

```sh
hug run convert_csv '001;"Oak, Inc.";  paid ' --source semicolon --target comma --trim
```

Expected output is `001,"Oak, Inc.",paid`. Without `--trim`, spaces are
part of the data. The source defaults to commas and the output to tabs.
Both options accept `comma`, `semicolon` and `tab`.

Try `hug inspect convert_csv` and `hug test convert_csv`. You can also
call the converter directly in Python.

```python
from file import convert_csv

print(convert_csv('code,name\n001,"Oak, Inc."\n002,Cedar'))
```

The function uses the standard library. It treats every input as text, even
if it looks like a path. It never opens files or evaluates formulas. Review
untrusted formulas before opening converted data in a spreadsheet. Use
non-sensitive sample data in shell commands and local forms.

## Choose both delimiters in the browser

Run `hug ui convert_csv` to paste several lines, choose the source and
target delimiters and optionally trim cells. The eight-row editor and
horizontally scrollable result come from the sibling
[file.hug.toml](file.hug.toml). The converter still works as plain Python.
