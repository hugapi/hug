"""Try a square avatar or a wide banner on a fictional landscape."""

from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw

from hug import InputError

__all__ = ["compare"]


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


def transform(original, width, frame, mode):
    left, top, right, bottom = {
        "Square": (32, 0, 160, 128),
        "Banner": (0, 16, 192, 112),
        "Full": (0, 0, 192, 128),
    }[frame]
    cropped = original.crop((left, top, right, bottom))
    size = width, round(width * cropped.height / cropped.width)
    return cropped.resize(size, Image.Resampling.LANCZOS).convert(mode)


def preview(image):
    width = 32
    height = round(16 * image.height / image.width)
    small = image.convert("L").resize((width, height))
    lines = [f"{image.width} × {image.height} · {image.mode}"]
    for y in range(height):
        lines.append(
            "".join("@#*+-. "[small.getpixel((x, y)) * 6 // 255] for x in range(width))
        )
    return "\n".join(lines)


def compare(
    width: int = 96,
    frame: Literal["Square", "Banner", "Full"] = "Square",
    mode: Literal["RGB", "L", "1"] = "L",
    export: bool = False,
) -> str:
    """Compare text previews. Export writes a new landscape.png beside this file."""

    if not 16 <= width <= 1024:
        raise InputError("width", "Choose a width from 16 to 1024 pixels.")
    original = landscape()
    result = transform(original, width, frame, mode)
    status = "Preview only"
    if export:
        try:
            with Path(__file__).with_name("landscape.png").open("xb") as stream:
                result.save(stream, "PNG")
        except FileExistsError:
            raise InputError(
                "export", "Move landscape.png first or turn off export."
            ) from None
        status = "Saved landscape.png"
    recipe = (
        "from workshop import landscape, transform\n"
        f"image = transform(landscape(), {width!r}, {frame!r}, {mode!r})\n"
        "image.show()"
    )
    return f"Original\n{preview(original)}\n\n{status}\n{preview(result)}\n\nPython\n{recipe}"
