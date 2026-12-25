# Choose a still PNG and print a thumbnail

The [image example](../../../examples/image_tool/README.md) has two
standalone forms. `thumbnail` accepts pasted base64. `upload_thumbnail`
accepts one selected file and passes its bytes to the same Python
converter. Both produce text for a fixed-width font.

## What you send

Choose a public sample. Selecting a file leaves its bytes in your
browser. **Submitting sends the file, including embedded metadata and
the filename, to the local server.** Hug passes the bytes to Python
and ignores the filename. The converter checks the contents. An
`image/png` picker suggestion by itself cannot tell whether a file
really contains a still PNG.

The [application](../../../examples/image_tool/app.py) explicitly
requests this input.

```python
png: Annotated[bytes, hug.File(max_bytes=24_000, accept="image/png")]
```

Review that declaration and the code that receives the bytes. Use
[Hug's file guide](../../../docs/file-input.md) for the type restrictions.
A field label, a file extension or a TOML setting grants no permission
to read a file.

## Start with a scratch copy

With [matching environments](../../docs/runtime.md), run the following
from the checkout root in a POSIX shell. The sample is the public
five-pixel plus sign in the example README. The command writes it
inside the disposable directory.

```sh
"$CHECK/only/bin/python" -m pip install packaging pillow
DEMO=$(mktemp -d)
cp -R examples/image_tool "$DEMO/"
cd "$DEMO/image_tool"
python -IB - <<'PY'
import base64
import re
from pathlib import Path

guide = Path("README.md").read_text(encoding="utf-8")
text = re.search(r"hug run png_to_text (\S+)", guide)[1]
Path("plus.png").write_bytes(base64.b64decode(text, validate=True))
PY
"$CHECK/both/bin/hug" design upload_thumbnail
```

1. Select **PNG file** in Layers. Check the limit and picker hint
   in the binding. Set the label to **Local icon**.
2. Enter **Preview**. The picker remains disabled. Try invalid input
   for the selected layer. It should mark the file field. A preview
   cannot select an image or call the converter.
3. Return to design. Select **Result** and set **Result heading** to
   **Printable icon**. Review and save. Check that `app.hug.toml`
   changes the `upload_thumbnail` presentation and leaves `thumbnail`
   alone. Reopen to confirm that the picker is still disabled.

## Send it deliberately

Stop the editor and inspect the example before running it. In the
same directory use `"$CHECK/only/bin/hug" ui upload_thumbnail`.

1. Choose `plus.png`. Enter **81** for Size and press **Send PNG and
   convert**. Follow the Size error link. No file is selected now.
2. Change Size to **5**, choose `plus.png` again and submit. Expect
   **Printable icon** above the following output.

```text
    @@
    @@
@@@@@@@@@@
    @@
    @@
```

3. Try a non-image with a `.png` suffix. Follow the correction back
   to the picker. The example accepts still PNGs up to 24,000 bytes
   and one megapixel. Lowering Size changes the output dimensions.
   It cannot shrink an oversized upload.
4. For a request larger than 65,536 bytes, including multipart
   overhead, **Open a fresh form** starts over. Choose a smaller file
   and submit deliberately. No file is restored automatically.

## Compare with the paste form

The [paste study](converters.md) includes two one-pixel PNGs of
24,000 bytes each. One of the pasted strings expanded to a 95,861-byte
submission and received HTTP 413. The native picker sends binary
multipart data. Both original files fit and render as `@@`. The paste
form retains the string on field corrections. The picker clears the
file after both a correction and a success.

## Repeat the checks

From the checkout root, use the [browser setup](../../docs/runtime.md)
and the image dependencies above.

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
for engine in chromium firefox webkit
do
    GUIBUILDER_BROWSER="$engine" "$CHECK/both/bin/python" -IB \
        designer/research/acceptance/test_png_picker.py -v || break
done
```

The [installed checks](test_png_picker.py) use the README plus sign
and the [same synthetic files](png_cases.py) as the paste study.
Playwright selects, clears and replaces in-memory files in the native
control. It does not exercise an operating system's file browser.
The live pages use a 320-pixel viewport with JavaScript disabled.

| Input or action | Observed result |
| --- | --- |
| Preview and edit one label and the result heading | No import marker. The other TOML table stayed unchanged. The disabled, unnamed picker could not submit. |
| Choose, clear or replace a file | No POST. Submitting an invalid size kept the number and checkbox but cleared the file. |
| Wrong form token | HTTP 403 before a handler call. |
| File over the entire form limit | HTTP 413 before a handler call. The fresh form accepted a new choice. |
| 24,001-byte file or noise at 160 × 160 | HTTP 400 with `file_too_large` before a handler call. |
| Damaged, animated, wrong format or more than one megapixel | HTTP 400 from Python with `input_error`. The correction link focused the empty picker. |
| Plus sign, 128 × 128 noise and both padded pixels | HTTP 200. Text including spaces matched the direct Python converter. |
| Unexpected exception containing synthetic private bytes | HTTP 500. The marker, filename and traceback were absent from the rendered error. |

To count calls, the checks instrument a separate, disposable copy
which writes a single digit per invocation. The exercise with the
edited settings runs the original Python. The tests generate fixtures
in memory from public and synthetic data. Check the application's own
logs and return values separately. The
[Hug checks](../../../tests/test_file_input.py) separately inspect
worker error output for known markers.

On 25 December 2026 all six tests passed in Chromium 161.0.8219.4,
Firefox 162.0.1 and WebKit 27.2 on Linux x86-64, CPython 3.12.16
and Playwright 1.66.1. The runtime had Pillow 13.0.0 and packaging
26.4. The editor had neither. Canvas selection and the reading order
review both pointed to the file layer. Starting Preview moved focus
to Size, the first enabled input. The invalid example marked the
selected file field. A proposed composed page with this file function
was refused. The paste function in the same module was eligible.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `659740ae` | `5c491f3af57414ffbc924875eccab70a636b12f6b2869b4672b4e0fcf07979c5` |
| hug-designer 0.1.0a1 | `0a253dffd771db9131f40df7bd7dbf2acd283e8b3d787a1861bf977326ba4d56` |
