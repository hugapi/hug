# Three tools after a visual edit

Try the [CSV converter](../../../examples/csv_tool/README.md),
[PNG thumbnailer](../../../examples/image_tool/README.md) and
[expense ledger](../../../examples/expenses/README.md) in disposable copies.
Use fictional inputs. The editor draws an inert form. Starting `hug ui`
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
cp designer/research/acceptance/utilities.py "$DEMO/expenses/"
```

## Convert a row, then paste a whole sheet

In `"$DEMO/csv_tool"` run `hug design convert_csv`. In Layers, select
each field and change its label in Properties. Use **Delimited row**,
**Input delimiter**, **Output delimiter** and **Trim spaces**. Change
the button to **Convert row**. Select the result and enter a sample
such as `001,"Oak, Inc.",paid`. Try entering text in Preview, review
the diff and save.

Start `hug ui convert_csv`. Paste `001;"Oak, Inc.";  paid `, choose
semicolon input and comma output, and check Trim spaces. Verify the
leading zeros, quoted name and trimmed final cell. Enter `private.csv`
and confirm the result is the literal name. This function accepts
pasted text. It has no file chooser.

For a spreadsheet block, open `hug design spreadsheet_to_csv`. The
eight-row input comes from `hug.TextArea(rows=8)` in
[app.py](../../../examples/csv_tool/app.py). Rename it **Spreadsheet cells**.
Save and use `hug ui spreadsheet_to_csv` to paste two rows from the CSV
guide. The edited forms live in separate `file.hug.toml` and
`app.hug.toml` files beside their Python sources.

## Compare a PNG preview with a computed result

In `"$DEMO/image_tool"` run `hug design png_to_text`. Rename the
controls **Base64 PNG**, **Maximum pixels** and **Dark background**.
Change the action to **Show thumbnail**. Add a few lines of synthetic
output in the result inspector and save.

Use `hug ui png_to_text` with Pillow and packaging installed. Paste the
[plus-sign sample](../../../examples/image_tool/README.md), choose size
`5` and compare the five text rows with the example. Invert the image.
The first row now reads `@@@@  @@@@`. Try `icon.png` and an excessive
size of `81` separately. Both fail. A local file and a URL are outside
the callable's input contract.

The sample output stays in the editor tab. The Python function returns
the text shown at runtime. On this build the editor rejects invented
`control = "file"` and `result = "image"` properties. Selecting a real file,
uploading it and configuring a persistent visual result are still gaps.
Malformed CSV quotes, bad PNG text and the oversize setting reach Python
and return HTTP 500. These need clearer field-level recovery. The CSV
CLI rejects an unknown delimiter before calling the function.

## File and summarize personal expenses

In `"$DEMO/expenses"` compare `hug design submit` with `hug ui submit`.
The former can save display overrides on a synthetic form. The latter
declines because `submit` already has an authored CLI binding. Changing
a caption cannot expose a new browser endpoint.

The [companion](utilities.py) adds an explicit personal page. Its
`record` action calls the ledger's existing `submit` function. The
operator chooses a fictional account in the environment. Anyone with
access to this local page acts as that account. Protect the unencrypted
database and keep this demo off shared networks.

1. Run `hug design personal`. Select **Edit layout**, change the title to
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
GuiBuilder. The tests watched editor requests for synthetic markers,
checked saved TOML and exact Python changes, exercised the running
forms and tested denial of forged actor arguments and cross-account
filing. These are scripted results. Unaided user time remains unmeasured.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 | `c109d0e7da2389ec00240c11dcd485baa08046808db655a55360f2d4ddf6c78d` |
| hug-designer 0.1.0a1 | `24e133024cf7d65f4e7ad1e82bd063dc0c65c53163e4e4aaa929ebc2d2a35fc8` |
