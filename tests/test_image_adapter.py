"""Round-trip synthetic PNGs through the example and installed Hug worker."""

import re
import runpy
import shutil
import tempfile
import unittest
from base64 import b64decode, b64encode
from io import BytesIO
from pathlib import Path
from random import Random

from test_preview import PREVIEW, preview
from test_runtime import request, server
from test_utilities import EXAMPLES, HAS_IMAGES, PLUS

if HAS_IMAGES:
    from PIL import Image, PngImagePlugin


def encode(image, **options):
    output = BytesIO()
    image.save(output, format="PNG", **options)
    return b64encode(output.getvalue()).decode("ascii")


def padded(size, fill="A"):
    def pixel(length):
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("Note", fill * length)
        return encode(Image.new("L", (1, 1)), pnginfo=metadata)

    return pixel(size - len(b64decode(pixel(0))))


def noise(side):
    pixels = Random(42).randbytes(side * side)
    return encode(Image.frombytes("L", (side, side), pixels))


class ImagePreview(unittest.TestCase):
    def test_adapter_without_converter_or_interpreter(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ["app.py", "app.hug.toml"]:
            shutil.copy(EXAMPLES / "image_tool" / name, root)
        with preview(root, *PREVIEW, "thumbnail") as fetch:
            status, page = fetch()
            self.assertEqual(status, 200)
            self.assertIn("PNG data", page)
            self.assertIn('<button type="button" disabled>', page)
            self.assertNotIn('type="file"', page)
            self.assertEqual(fetch(method="POST")[0], 405)


@unittest.skipUnless(HAS_IMAGES, "requires hug[scripts] and Pillow")
class ImageAdapter(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ["file.py", "app.py", "app.hug.toml"]:
            shutil.copy(EXAMPLES / "image_tool" / name, self.root)
        self.domain = runpy.run_path(str(self.root / "file.py"))

    def open_form(self):
        self.host = self.enterContext(server(self.root, "thumbnail"))
        status, cookie, self.page = request(self.host)
        self.assertEqual(status, 200)
        self.cookie = cookie.split(";")[0]
        self.assertIn("PNG data", self.page)
        self.assertNotIn('type="file"', self.page)

    def submit(self, png, size=40):
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', self.page)[1]
        status, _, self.page = request(
            self.host,
            {"png": png, "size": size, "_hug_csrf": token},
            Cookie=self.cookie,
        )
        return status

    def correction(self, field, message):
        control = re.search(rf'<input [^>]*name="{field}"[^>]*>', self.page)[0]
        self.assertIn('aria-invalid="true"', control)
        self.assertIn('data-code="input_error"', control)
        identifier = re.search(r'id="([^"]+)"', control)[1]
        self.assertIn(
            f'aria-describedby="{identifier}-error {identifier}-hint"', control
        )
        self.assertIn(f'href="#{identifier}"', self.page)
        self.assertRegex(self.page, rf'id="{identifier}-error"[^>]*>{message}')

    def test_size_correction_then_success(self):
        with self.assertRaises(self.domain["InvalidSize"]):
            self.domain["png_to_text"](PLUS, 0)
        self.open_form()
        self.assertEqual(self.submit(PLUS, 81), 400)
        self.correction("size", "Choose a size from 1 to 80")
        self.assertIn(PLUS, self.page)
        self.assertEqual(self.submit(PLUS), 200)
        self.assertIn("    @@\n    @@\n@@@@@@@@@@\n    @@\n    @@", self.page)
        self.assertNotIn('aria-invalid="true"', self.page)

    def test_reject_bad_images_and_recover(self):
        animated = encode(
            Image.new("L", (2, 2)),
            save_all=True,
            append_images=[Image.new("L", (2, 2), 255)],
        )
        corrupt = bytearray(b64decode(PLUS))
        corrupt[corrupt.index(b"IDAT") + 4] ^= 1
        self.open_form()
        for name, value in {
            "encoding": "bad!",
            "path": "icon.png",
            "prefix": "data:image/png;base64," + PLUS,
            "wrong format": b64encode(b"GIF89a").decode(),
            "corrupt": b64encode(corrupt).decode(),
            "truncated": b64encode(b64decode(PLUS)[:-1]).decode(),
            "animated": animated,
            "dimensions": encode(Image.new("L", (1001, 1000))),
            "bytes": padded(24001),
            "oversize": noise(160),
        }.items():
            with self.subTest(name=name):
                with self.assertRaises(self.domain["InvalidPNG"]):
                    self.domain["png_to_text"](value)
                self.assertEqual(self.submit(value), 400)
                self.correction("png", "Paste a still PNG")
                self.assertNotIn("Traceback", self.page)
        self.assertEqual(self.submit(noise(128)), 200)

    def test_form_limit_is_separate_from_image_limit(self):
        self.open_form()
        for fill, expected in [("A", 200), ("ÿ", 413)]:
            value = padded(24000, fill)
            self.assertEqual(len(b64decode(value)), 24000)
            self.assertEqual(self.domain["png_to_text"](value), "@@")
            self.assertEqual(self.submit(value), expected)
        self.assertIn("<h1>Form too large</h1>", self.page)
        self.assertIn("65536 bytes", self.page)
        self.assertIn("smaller image", self.page)
        self.assertIn("Open a fresh form", self.page)
        self.assertNotIn(value[:40], self.page)
        self.assertNotIn("_hug_csrf", self.page)

    def test_unexpected_exception_stays_private(self):
        (self.root / "file.py").write_text(
            "class InvalidSize(ValueError): pass\n"
            "class InvalidPNG(ValueError): pass\n"
            'def png_to_text(*args): raise ValueError("private detail")\n',
            encoding="utf-8",
        )
        self.open_form()
        self.assertEqual(self.submit(PLUS), 500)
        self.assertNotIn("private detail", self.page)
        self.assertNotIn("input_error", self.page)
