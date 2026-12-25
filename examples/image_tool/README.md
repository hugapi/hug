# Turn a PNG into a text thumbnail

From this directory, run `hug ui --web upload_thumbnail` to choose a file in
the browser. Use Python 3.11 or later with Hug 3, its `scripts` extra and
Pillow. If you already have the development wheel, add the dependencies
and start the form with these commands.

```sh
python -m pip install packaging pillow
hug ui --web upload_thumbnail
```

Choose a small, non-sensitive PNG and press **Send PNG and convert**.
Selecting a file alone does not send it.
Submission sends the entire file, embedded metadata and filename to the
local worker. Hug ignores the filename and passes the bytes to the
adapter in `app.py`. The example saves nothing to disk.

For a desktop window install the native extra and run
`hug ui upload_thumbnail`. The picker reads a bounded snapshot
of the chosen file. Only its bytes reach the function when you submit.
Clear removes a selection. After each attempt, choose a file again.

The picker suggests PNG images. The converter checks the actual data
and accepts a single still PNG up to 24,000 bytes and one megapixel.
If you get a correction, choose the file again before submitting.

Run `hug inspect upload_thumbnail` to see the limits without importing
Pillow. The browser sends the original bytes on submission. Both the
picker and the pasted text version use the same PNG checks and renderer.
Transparent pixels appear over a white background.

## Call the converter directly

For a local file you choose, read it explicitly from Python. The renderer
works without Hug, reads no paths and fetches no URLs.

```python
from pathlib import Path
from file import render_png

print(render_png(Path("icon.png").read_bytes(), size=16))
```

## Try a sample in the terminal

Use `png_to_text` for base64 text. It decodes the text once and calls
`render_png`. The `__all__` list in `file.py` keeps the byte helper out of
Hug's command list. Use only sample data in shell history.

```sh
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
their original dimensions. The display settings in `file.hug.toml`
keep the thumbnail aligned on narrow screens. Tab to the result to scroll
horizontally.

## Correct a pasted image in the browser

Run `hug ui --web thumbnail` and paste the sample string above into **PNG data**.
Set **Size** to 81 and press **Convert PNG to text**. Follow the error link
to **Size**, enter 40 and submit again. The plus sign should appear.

The optional adapter in `app.py` translates two expected failures into field
corrections. `InvalidPNG` identifies a problem with the pasted image and
`InvalidSize` identifies the requested thumbnail size. Both are subclasses
of `ValueError` in `file.py`, which still works without Hug.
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
