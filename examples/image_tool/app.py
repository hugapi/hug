# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///

"""Receive a small PNG as a chosen file or pasted base64 text."""

from base64 import b64encode
from typing import Annotated

from file import InvalidPNG, InvalidSize, png_to_text

import hug


def upload_thumbnail(
    png: Annotated[bytes, hug.File(max_bytes=24_000, accept="image/png")],
    size: int = 40,
    invert: bool = False,
) -> str:
    """Choose a still PNG and submit it to make a text thumbnail."""
    try:
        return png_to_text(b64encode(png).decode("ascii"), size, invert)
    except InvalidSize:
        raise hug.InputError("size", "Choose a size from 1 to 80.") from None
    except InvalidPNG:
        raise hug.InputError(
            "png", "Choose a still PNG of at most 24,000 bytes and one megapixel."
        ) from None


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
