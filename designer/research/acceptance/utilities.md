# Three tools after a visual edit

Try the [CSV converter](../../../examples/csv_tool/README.md),
[PNG thumbnailer](../../../examples/image_tool/README.md) and
[expense ledger](../../../examples/expenses/README.md) in disposable copies.
Use fictional inputs. The editor draws an inert form. Starting `hug ui --web`
or `hug dev` runs trusted application code and submitting a form sends
its inputs to that local server. Submitted text can reappear after errors.

From the checkout root with [both wheels installed](../../docs/runtime.md),
make a scratch directory. Keep the same shell for these exercises.

```sh
DEMO=$(mktemp -d)
for app in csv_tool image_tool expenses
do
    mkdir "$DEMO/$app"
    cp "examples/$app/"*.py "$DEMO/$app/"
done
for app in csv_tool image_tool
do
    cp "examples/$app/"*.hug.toml "$DEMO/$app/"
done
cp designer/research/acceptance/utilities.py "$DEMO/expenses/"
```

## Convert a spreadsheet without breaking long lines

Start with the supplied [CSV settings](../../../examples/csv_tool/file.hug.toml).
To try making these settings yourself, follow [the text
guide](../../docs/text.md) in another directory.

1. In `"$DEMO/csv_tool"` run `hug design --web convert_csv`. Select **Text**.
   Change **Visible rows** from 8 to 12. Keep the existing hint. Set
   the four labels to **Delimited rows**, **Input delimiter**, **Output
   delimiter** and **Trim spaces**. Change the button to **Convert rows**.
2. Select **Result**. Try **Always wrap**, then restore **Keep lines
   together**. Enter a sample such as `001,"Oak, Inc.",paid`. Try text
   in Preview. Inspect the changes and save. Check `file.hug.toml` for
   `rows = 12`, `wrap_result = false` and the original hint. The
   synthetic result should be absent.
3. Close the editor. Start `hug ui --web convert_csv`. Paste the two lines
   below and choose semicolon input, comma output and **Trim spaces**.

```text
001;"Oak, Inc.";  paid
002;Meadow Press and the Pacific Northwest Natural History Society; new
```

Check for **CSV converter** and **Converted rows**. The first result
line should be `001,"Oak, Inc.",paid`. Narrow the
window until the second line overflows. Tab to the result and press
Right Arrow. The result should scroll horizontally within the page.
Enter `private.csv` and confirm the result is the literal name. This
function accepts pasted text. It has no file chooser.

For a different input, open `hug design --web spreadsheet_to_csv`. Its
eight-row input comes from `hug.TextArea(rows=8)` in
[app.py](../../../examples/csv_tool/app.py). The inspector leaves the
height to Python. Keep **Spreadsheet cells**, choose **Always
wrap** for the result and save. In `hug ui --web spreadsheet_to_csv` enter
`"Oak` with an opening quote only. The spreadsheet field should keep
your input and point to a correction about quotation marks and cell
lengths. Keep tab input and comma output. Paste the tab-separated
spreadsheet from the CSV guide and submit again. Check that the error clears and CSV appears. Verify that
`app.hug.toml` has `wrap_result = true` and `file.hug.toml` still has
the first form's settings.

## Compare a PNG preview with a computed result

In `"$DEMO/image_tool"` run `hug design --web png_to_text`. Rename the
controls **Base64 PNG**, **Maximum pixels** and **Dark background**.
Keep the single-line input and the [existing
hint](../../../examples/image_tool/file.hug.toml). Change the action
to **Show thumbnail**. Select **Result** and compare the two wrapping
choices with a few lines of synthetic output. Restore **Keep lines
together** and save. Leading spaces align the columns.

Use `hug ui --web png_to_text` with Pillow and packaging installed. Paste the
[plus-sign sample](../../../examples/image_tool/README.md), choose size
`5` and compare the five text rows with the example. Check the **PNG
to text** heading and **Text thumbnail** result label. Invert the image.
The first row now reads `@@@@  @@@@`. Try `icon.png` and an excessive
size of `81` separately. Both fail. A local file and a URL are outside
the callable's input contract.

The sample output stays in the editor tab. The Python function returns
the text shown at runtime. On this build the editor rejects invented
`control = "file"` and `result = "image"` properties. This workflow has
no upload control or pixel preview. For a file you select explicitly,
use the separate [standalone PNG picker](png-picker.md).

The spreadsheet wrapper translates a known CSV error into [field
feedback](../../../docs/input-errors.md) with HTTP 400. The plain
`convert_csv` form still returns HTTP 500 for malformed quotes.
Likewise, invalid PNG data and an excessive size return HTTP 500.
The CSV CLI rejects an unknown delimiter before calling the function.
Use [the two browser adapters](converters.md) to choose both delimiters,
correct a PNG or recover from an oversized submission without replaying it.

## File and summarize personal expenses

In `"$DEMO/expenses"`, run `hug design --web submit`. You can save
display overrides on a synthetic form. Then try `hug ui --web submit`.
It declines because `submit` already has an authored CLI binding.
Changing a caption cannot expose a new browser endpoint.

The [companion](utilities.py) adds an explicit personal page. Its
`record` action calls the ledger's existing `submit` function. The
operator chooses a fictional account in the environment. Anyone with
access to this local page acts as that account. Protect the unencrypted
database and keep this demo off shared networks.

1. Run `hug design --web personal`. Select **Edit layout**, change the title to
   **Personal expenses** and the last form button to **Calculate totals**.
   Review the two changed Python literals and save.
2. Run `EXPENSES_ACTOR=alex hug dev utilities.py`. Record a train fare of
   `50000` cents and lunch of `850` cents. Note the IDs shown. File the
   train under **Travel**. Leave lunch unfiled.
3. From a second shell in the same directory, run
   `EXPENSES_ACTOR=max hug run expenses.py approve 1`, replacing `1` with
   the train ID. Approval remains in the original CLI. The example's
   manager limit includes exactly 50,000 cents.
4. Refresh the expense list. Run each summary again. **All** shows
   50,850 cents. **Pending** shows 850 unfiled cents. **Approved** shows
   50,000 travel cents.

The table shows the twenty newest personal expenses in pages of ten.
The summary includes older expenses too. Filing is a separate action
after submission. A failure leaves the expense available for filing.
The `filing` table stores one category per expense, independently of
purpose or approval. The same SQL statement checks team and submitter
before inserting or replacing a category. A manager cannot change a
teammate's filing. This companion shares the example's private `_actor`
and `_ledger` helpers and its database schema. Maintain these together.

## Run the acceptance suite

Follow [the two-environment setup](../../docs/runtime.md). Add
[Playwright and Chromium](../../benchmarks/browser.md) to the combined
environment. Add the image dependencies only to the Hug-only worker.
Start at the repository root with `CHECK` still pointing to those
environments.

```sh
"$CHECK/only/bin/python" -m pip install packaging pillow
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
"$CHECK/both/bin/python" -IB designer/research/acceptance/test_utilities.py -v
```

All five [automated tests](test_utilities.py) passed on 25 December 2026
on Linux x86-64 with CPython 3.12.16, Playwright 1.66.1 and Chromium
161.0.8219.4. The separate worker used packaging 26.4 and Pillow 13.0.0.
Both environments used the same Hug executable. The worker lacked
hug studio. Disposable copies of the CSV and PNG modules would have
created a file on import, even before loading Pillow. That file stayed
absent during visual edits. The tests checked the complete settings,
unchanged Python and editor requests for synthetic samples before
restoring and running the original modules. At 320 CSS pixels the
wide CSV scrolled with Right Arrow while the page fit the viewport.
The PNG result preserved spaces and line breaks. The expense cases
checked forged actor arguments and cross-account filing. These are
scripted results. Unaided user time remains unmeasured.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `b069a986` | `4ec6ed7ea6085e46ec0b6ac9e0caec8e239aad673143ffc5922feb8ff63890b0` |
| hug-studio 0.1.0a1 | `11486e93c18f1ab5e40a63188857b5fdf7ebe32996e538a06be55fe0e0be796b` |
