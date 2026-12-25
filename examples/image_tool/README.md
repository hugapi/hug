# Preview a PNG in the terminal

Turn a small icon into a text thumbnail. From this directory, start with
`hug inspect png_to_text`. Hug reads the inline script requirements without
importing Pillow. The example requires Python 3.11 or later.

To run it, use an environment with the Hug 3 development wheel, its
`scripts` extra and Pillow. If the development wheel is already installed,
you can add the two Python dependencies explicitly.

```sh
python -m pip install packaging pillow
hug test png_to_text
hug run png_to_text iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAAAAACoBHk5AAAAFElEQVR4nGP8z8D4n4GJAQEYkUQASl4EBTRI6jYAAAAASUVORK5CYII=
```

The sample is a five-pixel-wide plus sign.

```text
    @@
    @@
@@@@@@@@@@
    @@
    @@
```

Use `--invert` for a dark background or `--size 16` to fit within 16 by
16 pixels. Each pixel takes two character columns. Smaller images keep
their original dimensions. The [display settings](file.hug.toml)
keep the thumbnail aligned on narrow screens. Tab to the result to scroll
horizontally.

## Choose a PNG in the browser

Run `hug ui upload_thumbnail`. Choose a small, non-sensitive PNG, then
press **Send PNG and convert**. Selecting a file alone does not send it.
Submission sends the entire file, embedded metadata and filename to the
local worker. Hug ignores the filename and passes the bytes to the
[adapter](app.py). The example saves nothing to disk.

The picker suggests PNG images. The converter checks the actual data
and accepts a single still PNG up to 24,000 bytes and one megapixel.
If you get a correction, choose the file again before submitting.

The browser sends the original bytes in a multipart form. The adapter
encodes them for the existing Python converter. Both 24,000-byte sample
images in the installed tests fit within the 65,536-byte request limit.
For a command-line tool, keep using `png_to_text`. The file picker is
available only on a standalone `hug ui` function.

## Correct a pasted image in the browser

Run `hug ui thumbnail` and paste the sample string above into **PNG data**.
Set **Size** to 81 and press **Convert PNG to text**. Follow the error link
to **Size**, enter 40 and submit again. The plus sign should appear.

The [optional adapter](app.py) translates two expected failures into field
corrections. `InvalidPNG` identifies a problem with the pasted image and
`InvalidSize` identifies the requested thumbnail size. Both are subclasses
of `ValueError` in [file.py](file.py), which still works without Hug.
Unexpected errors stay outside this correction path.

Use a trusted, non-sensitive still PNG up to 24,000 bytes and one megapixel.
Paste standard base64 on one line, up to 32,000 characters, without a data
URL prefix. The form sends the entire encoded image, including metadata,
and shows the pasted text again after submission. Some images near the
limit exceed the 65,536-byte request limit because form encoding expands
characters such as `+` and `/`. **Form too large** (HTTP 413) means the
encoded request exceeded the limit before the converter ran. Follow
**Open a fresh form** and paste a smaller PNG. Reducing **Size** only
changes the output dimensions. It cannot reduce the request size.
Shell commands may have their own length limits.

## Call the converter directly

For a local file you choose, read it explicitly from your own Python code.
This avoids putting image data in shell history.

```python
from base64 import b64encode
from pathlib import Path
from file import png_to_text

icon = b64encode(Path("icon.png").read_bytes()).decode("ascii")
print(png_to_text(icon, size=16))
```

Transparency is composited over white. The function reads no paths,
fetches no URLs and returns only text.
