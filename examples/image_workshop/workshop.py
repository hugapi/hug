"""Try a square avatar or a wide banner on a fictional landscape."""

from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal

from PIL import Image, ImageDraw

import hug
from hug import InputError

__all__ = ["compare", "open_png"]

FRAMES = {"Square": (1, 1), "Banner": (2, 1), "Portrait": (3, 4)}


def landscape():
    image = Image.new("RGB", (192, 128), "#f8c679")
    brush = ImageDraw.Draw(image)
    brush.ellipse((68, 16, 124, 72), fill="#fff7d1")
    brush.polygon(
        [(0, 90), (45, 45), (142, 115), (192, 75), (192, 128), (0, 128)], fill="#a95343"
    )
    brush.polygon(
        [(0, 115), (145, 55), (192, 98), (192, 128), (0, 128)], fill="#253449"
    )
    return image


def load_png(png):
    """Verify a single small PNG, then detach the pixels from the stream."""
    try:
        # Pillow verifies preceding chunk checksums but stops at the IEND header.
        end = bytes.fromhex("00000000 49454e44 ae426082")
        if len(png) > 49_152 or not png.endswith(end):
            raise ValueError
        with Image.open(BytesIO(png), formats=["PNG"]) as image:
            if image.width * image.height > 1_000_000 or image.is_animated:
                raise ValueError
            image.verify()
        with Image.open(BytesIO(png), formats=["PNG"]) as image:
            return image.copy()
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        raise InputError(
            "png", "Choose a still PNG up to 49,152 bytes and one megapixel."
        ) from None


def crop_box(original, frame):
    width, height = original.size
    if frame == "Full":
        return 0, 0, width, height
    x, y = FRAMES[frame]
    w = min(width, max(1, round(height * x / y)))
    h = min(height, max(1, round(width * y / x)))
    left, top = (width - w) // 2, (height - h) // 2
    return left, top, left + w, top + h


def on_white(image):
    """Flatten transparency and keep embedded metadata out of exports."""
    pixels = image.convert("RGBA")
    paper = Image.new("RGB", image.size, "white")
    paper.paste(pixels, mask=pixels.getchannel("A"))
    return paper


def transform(original, width, frame, mode):
    if not 16 <= width <= 1024:
        raise InputError("width", "Choose a width from 16 to 1024 pixels.")
    cropped = on_white(original.crop(crop_box(original, frame)))
    height = max(1, round(width * cropped.height / cropped.width))
    if height > 2048:
        raise InputError(
            "width", "Reduce the width or choose a crop for a shorter image."
        )
    return cropped.resize((width, height), Image.Resampling.LANCZOS).convert(mode)


def preview(image):
    width = 32
    height = max(1, min(24, round(16 * image.height / image.width)))
    small = on_white(image).convert("L").resize((width, height))
    lines = [f"{image.width} × {image.height} · {image.mode}"]
    for y in range(height):
        lines.append(
            "".join("@#*+-. "[small.getpixel((x, y)) * 6 // 255] for x in range(width))
        )
    return "\n".join(lines)


def compare(
    width: int = 96,
    frame: Literal["Square", "Banner", "Portrait", "Full"] = "Square",
    mode: Literal["RGB", "L", "1"] = "L",
    export: bool = False,
) -> str:
    """Compare a crop with the original. Turn on Save to export a new PNG."""

    source = "from workshop import landscape\noriginal = landscape()\n"
    return _proof(landscape(), width, frame, mode, export, source)


def open_png(
    png: Annotated[bytes, hug.File(max_bytes=49_152, accept="image/png")],
    width: int = 96,
    frame: Literal["Square", "Banner", "Portrait", "Full"] = "Square",
    mode: Literal["RGB", "L", "1"] = "L",
    export: bool = False,
) -> str:
    """Choose a still PNG before each comparison. Transparency prints on white."""

    source = (
        "import sys\n"
        "from workshop import load_png\n"
        "with open(sys.argv[1], 'rb') as stream:\n"
        "    original = load_png(stream.read(49_153))\n"
    )
    return _proof(load_png(png), width, frame, mode, export, source)


def _proof(original, width, frame, mode, export, source):
    result = transform(original, width, frame, mode)
    status = "Preview only"
    if export:
        try:
            output = Path(__file__).with_name("landscape.png").open("xb")
        except FileExistsError:
            raise InputError(
                "export", "Move landscape.png first or turn off export."
            ) from None
        except OSError:
            raise InputError(
                "export", "Check write access to the app folder or turn off export."
            ) from None
        with output:
            result.save(output, "PNG")
        status = "Saved landscape.png"
    hug.preview_image(original, label="Original")
    hug.preview_image(result, label=f"{frame} · {status}")
    recipe = (
        "from PIL import Image\n"
        "from workshop import on_white\n"
        f"{source}"
        f"box = {crop_box(original, frame)!r}\n"
        "crop = on_white(original.crop(box))\n"
        f"size = {result.size!r}\n"
        "image = crop.resize(size, Image.Resampling.LANCZOS)\n"
        f"image = image.convert({mode!r})\n"
        "print(image.size, image.mode)"
    )
    return f"Original\n{preview(original)}\n\n{status}\n{preview(result)}\n\nPython\n{recipe}"
