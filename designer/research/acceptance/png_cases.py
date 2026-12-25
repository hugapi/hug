"""Generate only synthetic cases for test_converters in the separate Pillow worker."""

import json
import sys
from base64 import b64decode, b64encode
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "examples/image_tool")]
from file import InvalidPNG, png_to_text
from PIL import Image
from test_image_adapter import PLUS, encode, noise, padded


def cases():
    # Reuse the exact encodings in Hug's installed adapter study.
    damaged = bytearray(b64decode(PLUS))
    damaged[damaged.index(b"IDAT") + 4] ^= 1
    samples = {
        "plus": PLUS,
        "noise128": noise(128),
        "padded": padded(24000),
        "expanded": padded(24000, "ÿ"),
        "extra": padded(24001),
        "noise160": noise(160),
        "animated": encode(
            Image.new("L", (2, 2)),
            save_all=True,
            append_images=[Image.new("L", (2, 2), 255)],
        ),
        "damaged": b64encode(damaged).decode("ascii"),
        "wrong_format": b64encode(b"GIF89a").decode("ascii"),
        "dimensions": encode(Image.new("L", (1001, 1000))),
    }
    for name, value in samples.items():
        try:
            answer = png_to_text(value)
        except InvalidPNG:
            answer = None
        yield name, (value, answer)


if __name__ == "__main__":
    print(json.dumps(dict(cases())))
