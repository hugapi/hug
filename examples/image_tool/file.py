# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///

"""Preview a small PNG in a text terminal."""

from base64 import b64decode
from io import BytesIO

from PIL import Image


def png_to_text(png: str, size: int = 40, invert: bool = False) -> str:
    """Turn base64 PNG text into a shaded thumbnail. Invert for a dark terminal.

    >>> sample = "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAAAAABX3VL4AAAADklEQVR4nGNg+M/EwAAABAgBAveh/HQAAAAASUVORK5CYII="
    >>> print(png_to_text(sample))
    @@
    @@
    """
    if not 1 <= size <= 80:
        raise ValueError("Choose a thumbnail size from 1 to 80.")
    if len(png) > 32_000:
        raise ValueError("Choose a smaller PNG (up to 32,000 base64 characters).")
    try:
        contents = b64decode(png, validate=True)
        with Image.open(BytesIO(contents), formats=["PNG"]) as image:
            if image.width * image.height > 1_000_000 or image.is_animated:
                raise ValueError
            # Flatten transparency onto white before turning brightness into text.
            paper = Image.new("RGBA", image.size, "white")
            paper.alpha_composite(image.convert("RGBA"))
    except (ValueError, OSError, Image.DecompressionBombError):
        raise ValueError(
            "Paste one base64-encoded still PNG of at most one megapixel."
        ) from None
    paper.thumbnail((size, size))
    gray = paper.convert("L")
    shades = " .:-=+*#%@" if invert else "@%#*+=-:. "
    rows = []
    for y in range(gray.height):
        # Two columns per pixel approximate square pixels in a terminal.
        row = "".join(
            shades[gray.getpixel((x, y)) * 9 // 255] * 2 for x in range(gray.width)
        )
        rows.append(row.rstrip())
    return "\n".join(rows)
