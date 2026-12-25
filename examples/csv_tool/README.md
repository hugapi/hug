# Convert a spreadsheet export

With the native extra installed, run `hug ui spreadsheet_to_csv` from this
directory. For the browser, run `hug ui --web spreadsheet_to_csv`.
Paste a small block of spreadsheet cells into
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

The optional form in `app.py` uses Hug's `TextArea` hint. It calls
the standard-library converter in `file.py`. You can copy that file alone
to use the converter without Hug.

## Pick the direction

Each function keeps the same defaults in the CLI, desktop window and browser.

| Function | Input | Output |
| --- | --- | --- |
| `spreadsheet_to_csv` | Tab-separated cells | Comma-separated CSV |
| `convert_csv` | Comma-separated CSV | Tab-separated cells |

Try the reverse trip with `hug ui convert_csv` on the desktop or
`hug ui --web convert_csv` in the browser. Paste the CSV result above,
press **Convert CSV** and copy the tab-separated output back into a sheet.

For other delimiters, try the general command with a semicolon export.

```sh
hug run convert_csv '001;"Oak, Inc.";  paid ' --source semicolon --target comma --trim
```

Expected output is `001,"Oak, Inc.",paid`. Without `--trim`, spaces are
part of the data. Both options accept `comma`, `semicolon` and `tab`.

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

In `hug ui --web spreadsheet_to_csv`, choose semicolon input and tab output.
Paste `001;"Oak` and submit. The form points to the text and keeps the
two delimiter choices. Add the missing quote and submit again. The
result contains `001`, a tab and `Oak`. `app.hug.toml`
sets the labels, hint and horizontally scrollable result.

The wrapper translates only the converter's `InvalidCSV` exception into
public guidance. You can also try `hug ui --web convert_csv` with the general
converter's comma input and tab output defaults. Its eight-row editor
comes from `file.hug.toml`. Use the wrapper when you want
field corrections for malformed rows.
