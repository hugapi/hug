# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///

"""Optional field corrections for the pasted PNG example."""

from file import InvalidPNG, InvalidSize, png_to_text

import hug


def thumbnail(png: str, size: int = 40, invert: bool = False) -> str:
    """Paste one line of base64 PNG text. Invert for a dark background."""
    try:
        return png_to_text(png, size, invert)
    except InvalidSize:
        raise hug.InputError("size", "Choose a size from 1 to 80.") from None
    except InvalidPNG:
        raise hug.InputError(
            "png",
            "Paste a still PNG as one line of base64 text without a data URL prefix. "
            "Use up to 24,000 bytes and one megapixel.",
        ) from None
