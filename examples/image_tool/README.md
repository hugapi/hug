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
their original dimensions. Try `hug ui png_to_text` and paste the same
base64 string into the PNG field.

For a local file you choose, read it explicitly from your own Python code.
This avoids putting image data in shell history.

```python
from base64 import b64encode
from pathlib import Path
from file import png_to_text

icon = b64encode(Path("icon.png").read_bytes()).decode("ascii")
print(png_to_text(icon, size=16))
```

The callable accepts only standard base64 text for a still PNG, with no
data URL prefix. Use a trusted, non-sensitive icon up to one megapixel and
32,000 encoded characters. Shell and form size limits may be smaller.
Transparency is composited over white. The function reads no paths, fetches
no URLs and returns only text.

Try `hug ui png_to_text` with the same sample. Paste the base64 data on
one line. The [display settings](file.hug.toml) keep the thumbnail aligned
even when the display is narrow. Tab to the result to scroll horizontally.
