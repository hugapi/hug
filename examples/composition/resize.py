"""Try hug ui resize.py:resize with Pillow installed."""

from io import BytesIO
from typing import Annotated

from PIL import Image

import hug


def read_file(
    png: Annotated[bytes, hug.File(max_bytes=24000, accept="image/png")],
) -> bytes:
    with Image.open(BytesIO(png), formats=["PNG"]) as image:
        if image.width * image.height > 1_000_000:
            raise hug.InputError("png", "Choose a smaller PNG.")
    return png


@hug.inject(data=read_file)
def decode(data: bytes) -> Image.Image:
    with Image.open(BytesIO(data), formats=["PNG"]) as image:
        return image.convert("RGB")


@hug.inject(image=decode)
def resize(
    image: Image.Image, size: Annotated[int, hug.Range(ge=1, le=512)] = 80
) -> str:
    """Resize a copy and return its dimensions and top-left color."""
    copy = image.resize((size, size))
    return f"{copy.width} × {copy.height} · RGB {copy.getpixel((0, 0))}"
