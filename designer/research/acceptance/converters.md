# Recover a conversion without losing the other inputs

Convert a catalog from semicolon-separated rows to CSV. Then turn a
small PNG into a text thumbnail. Both exercises start with visual edits,
try six preview states, then run the saved forms on Hug alone.

Use only public or invented samples. A submission sends the pasted
text to the local server, including image metadata. Successful forms
and field corrections show it again. An edited caption cannot
change what a Python function accepts.

## Prepare two trusted copies

Use [matching installations](../../docs/runtime.md). Install Pillow
and packaging in the Hug-only environment. hug designer can draw the
image form without either package. From the checkout root, use a
POSIX shell.

```sh
"$CHECK/only/bin/python" -m pip install pillow packaging
DEMO=$(mktemp -d)
cp -R examples/csv_tool "$DEMO/"
cp -R examples/image_tool "$DEMO/"
(cd "$DEMO/csv_tool" && "$CHECK/both/bin/hug" design spreadsheet_to_csv)
```

The [spreadsheet adapter](../../../examples/csv_tool/app.py) defaults
to reading tab-separated cells and writing CSV. You can choose both
delimiters. It delegates conversion to `convert_csv` and translates
only `InvalidCSV` into a field correction. The [other utility
checks](utilities.md) also cover the plain Python converter and
how to set the height of a plain text field in the inspector.

## Edit the catalog form

1. Select the form in the outline. Set **Form title** to **Convert a
   catalog**. Rename the fields **Catalog rows**, **Remove surrounding
   spaces**, **Read as** and **Write as**. Python's `hug.TextArea`
   specifies eight visible rows, so the inspector omits the height
   selector.
2. Change the button to **Reformat catalog**. Select **Result**. Set
   **Result heading** to **Converted catalog**, **Result hint** to
   **Review formulas before importing into a spreadsheet.** and **Line
   wrapping** to **Keep lines together**.
3. Enter a sample in **Sample output**. In **Preview**, choose
   **Phone** and type a second sample into the first field. Use
   **Preview state** to inspect invalid input, loading, failure, denied
   access, no results and a long result. These messages are synthetic.
   Changing the state keeps the typed sample. No conversion runs.
4. Return to design, review and save. Check `app.hug.toml`.
   Neither sample belongs in the settings. Reopen the editor to check
   that the saved captions return and your samples are gone.

Close hug designer, review the trusted sources and run the form.

```sh
(cd "$DEMO/csv_tool" && "$CHECK/only/bin/hug" ui spreadsheet_to_csv)
```

Choose **semicolon** input, **tab** output and remove surrounding
spaces. Submit `001;"Oak`. The error summary links back to **Catalog
rows**. Follow the link with Enter. Check that focus returns to the
input and the two choices and checkbox survive. Replace the text with
these three lines.

```text
001;"Oak, Inc.";  paid
002;"Birds
and Bees";   =1+2
```

The tab-separated result should have two records and preserve the
newline in the second name. Change the output to **comma** and submit
again without retyping the rows. The converter treats `=1+2` as text. Review formulas before
opening someone else's data in a spreadsheet.

```csv
001,"Oak, Inc.",paid
002,"Birds
and Bees",=1+2
```

## Edit the image form

Stop the catalog server. Launch the [thumbnail adapter](../../../examples/image_tool/app.py).

```sh
(cd "$DEMO/image_tool" && "$CHECK/both/bin/hug" design thumbnail)
```

1. Use the title **Print a small icon**, the labels **Paste PNG data**,
   **Maximum side** and **Invert shading**, and the button **Render text**.
   Preserve the two [existing hints](../../../examples/image_tool/app.hug.toml).
2. Use the heading **Shaded thumbnail** and the hint **Copy into a
   fixed-width font. Whitespace matters.** Keep lines together so that
   leading spaces align the columns. Try the same six preview states.
   The preview cannot read a file or compute pixels. Review and save
   `app.hug.toml`. The plain `png_to_text` has its own settings.
3. Stop the editor. Run the trusted adapter.

```sh
(cd "$DEMO/image_tool" && "$CHECK/only/bin/hug" ui thumbnail)
```

Try `sample.png`. The field asks for a still PNG pasted as base64.
Copy the public [plus sign](../../../examples/image_tool/README.md)
from the example, enter **81** as the maximum side and submit. Follow
the **Maximum side** error link. Correct it to **5** without retyping
the image. Expect five rows with four leading spaces on the short ones.

```text
    @@
    @@
@@@@@@@@@@
    @@
    @@
```

Invert the shading and submit again. The first line becomes
`@@@@  @@@@`, and the middle row is empty. These are text results.
A filename, URL, binary upload and pixel preview are outside this
function's interface.

## Limits and recovery

- **Request limit.** Two PNGs of exactly 24,000 bytes produced very
  different POST sizes. Percent encoding expands characters such as
  `/`. One submission exceeded the 65,536-byte request limit and
  returned HTTP 413. **Form too large** explains that the action did
  not run. Use **Open a fresh form** for a blank form and choose a
  smaller image. Both exercises now check that this link performs
  a GET without replaying the rejected submission. The rejection
  page includes neither the pasted text nor a form token.
- **Data handling.** A pasted PNG returns in full on success and field
  errors. For a local icon, the [standalone file picker](png-picker.md)
  keeps the selected file out of the response. Its Python adapter
  receives bytes. The [earlier picker study](../../../research/authoring/png-picker.md)
  explored a base64 control. A TOML change alone cannot enable file
  reading.
- **Expected errors.** Both adapters translate only known conversion
  failures into [field feedback](../../../docs/input-errors.md). Calling
  the original functions directly still exposes their original error
  behavior. The editor cannot decide what exception text is safe to show.

## Repeat the browser checks

Use [Playwright](../../docs/runtime.md) on the editor side. Run from
the checkout root. The [checks](test_converters.py) create their own
temporary copies. The [fixture helper](png_cases.py) uses the Hug-only
worker to reproduce the local [PNG cases](../../../tests/test_image_adapter.py).
No assets are fetched. Set `GUIBUILDER_MEASURE=1` to print only the
case name, byte counts, encoded length and status for each fixture.

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
for engine in chromium firefox webkit
do
    GUIBUILDER_BROWSER="$engine" GUIBUILDER_MEASURE=1 \
        "$CHECK/both/bin/python" -IB \
        designer/research/acceptance/test_converters.py -v || break
done
```

All three browsers gave the following results using the standard
`thumbnail` settings and default size 40. The POST count includes the
form token. Successful rendered results matched direct Python output
including whitespace.

| Fixture | PNG or input bytes | Base64 characters | POST bytes | HTTP |
| --- | ---: | ---: | ---: | ---: |
| Plus sign | 77 | 104 | 193 | 200 |
| Grayscale noise, 128 × 128 | 16,580 | 22,108 | 23,703 | 200 |
| Pixel padded with A | 24,000 | 32,000 | 32,087 | 200 |
| Pixel padded with ÿ | 24,000 | 32,000 | 95,861 | 413 |
| Pixel with one extra A | 24,001 | 32,004 | 32,097 | 400 |
| Grayscale noise, 160 × 160 | 25,828 | 34,440 | 36,801 | 400 |
| Two-frame PNG | 197 | 264 | 353 | 400 |
| Damaged plus sign | 77 | 104 | 193 | 400 |
| GIF header | 6 | 8 | 95 | 400 |
| 1,001 × 1,000 pixels | 1,051 | 1,404 | 1,497 | 400 |

On 25 December 2026, all three tests passed in Chromium 161.0.8219.4,
Firefox 162.0.1 and WebKit 27.2 on Linux x86-64 with CPython 3.12.16,
Playwright 1.66.1, Pillow 13.0.0 and packaging 26.4. The editor had
no Pillow. Import markers remained absent and the editor sent neither
synthetic sample. The live checks used JavaScript-disabled browser
pages at 320 pixels. Tokenless submissions returned HTTP 403. The five
[earlier checks](test_utilities.py) also passed in Chromium.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `b069a986` | `4ec6ed7ea6085e46ec0b6ac9e0caec8e239aad673143ffc5922feb8ff63890b0` |
| hug-designer 0.1.0a1 | `11486e93c18f1ab5e40a63188857b5fdf7ebe32996e538a06be55fe0e0be796b` |
