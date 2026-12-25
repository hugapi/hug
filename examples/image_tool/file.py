# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///

"""Preview a small PNG in a text terminal."""

from base64 import b64decode
from io import BytesIO

from PIL import Image

# Only the text interface can be called directly from the shell.
__all__ = ["png_to_text"]


class InvalidPNG(ValueError):
    """The supplied image cannot be used as a small still PNG."""


class InvalidSize(ValueError):
    """The requested thumbnail size is outside the supported range."""


def png_to_text(png: str, size: int = 40, invert: bool = False) -> str:
    """Turn base64 PNG text into a shaded thumbnail. Invert for a dark terminal.

    >>> sample = "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAAAAABX3VL4AAAADklEQVR4nGNg+M/EwAAABAgBAveh/HQAAAAASUVORK5CYII="
    >>> print(png_to_text(sample))
    @@
    @@
    """
    if len(png) > 32_000:
        raise InvalidPNG("Choose a smaller PNG (up to 32,000 base64 characters).")
    try:
        contents = b64decode(png, validate=True)
    except ValueError:
        raise InvalidPNG("Paste one base64-encoded still PNG.") from None
    return render_png(contents, size, invert)


def render_png(contents: bytes, size: int = 40, invert: bool = False) -> str:
    """Render a small still PNG from its original bytes."""
    if not 1 <= size <= 80:
        raise InvalidSize("Choose a thumbnail size from 1 to 80.")
    if len(contents) > 24_000:
        raise InvalidPNG("Choose a PNG of at most 24,000 bytes.")
    try:
        # Pillow's checksum pass stops at the start of the final IEND chunk.
        if not contents.endswith(bytes.fromhex("00000000 49454e44 ae426082")):
            raise ValueError
        with Image.open(BytesIO(contents), formats=["PNG"]) as image:
            if image.width * image.height > 1_000_000 or image.is_animated:
                raise ValueError
            image.verify()
        # Pillow requires a fresh image after verifying the chunks.
        with Image.open(BytesIO(contents), formats=["PNG"]) as image:
            pixels = image.convert("RGBA")
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        raise InvalidPNG("Choose a still PNG of at most one megapixel.") from None

    # Flatten transparency onto white before turning brightness into text.
    paper = Image.new("RGBA", pixels.size, "white")
    paper.alpha_composite(pixels)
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
