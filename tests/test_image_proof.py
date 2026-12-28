"""Only opted-in local forms can return image previews to their caller."""

import importlib.util
import unittest
from base64 import b64decode
from contextvars import copy_context
from io import BytesIO

from hug._app_session import Session

import hug
from hug._image_proof import capture_images


@unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
class ImageProof(unittest.TestCase):
    def setUp(self):
        from PIL import Image

        self.image = Image.new("RGB", (768, 512), "#a95343")

    def test_snapshot_is_bounded_without_metadata_or_late_changes(self):
        from PIL import Image

        self.image.info["icc_profile"] = b"private"
        with capture_images() as proof:
            hug.preview_image(self.image, label="Before")
            child = copy_context()
            with capture_images() as nested:
                hug.preview_image(self.image, label="Nested")
            self.image.paste("white", (0, 0, 768, 512))
        child.run(hug.preview_image, self.image, label="Too late")
        self.assertEqual([item["label"] for item in nested], ["Nested"])
        self.assertEqual([item["label"] for item in proof], ["Before"])
        self.assertEqual(proof[0]["text"], "768 × 512 · RGB")
        with Image.open(BytesIO(b64decode(proof[0]["png"]))) as image:
            self.assertEqual(image.size, (384, 256))
            self.assertEqual(image.getpixel((0, 0)), (169, 83, 67, 255))
            self.assertNotIn("icc_profile", image.info)

    def test_unsupported_input_and_limits(self):
        class Trap:
            def __getattr__(self, name):
                raise AssertionError(name)

        with capture_images() as proof:
            hug.preview_image(Trap(), label="Not a picture")
            for label in ("", " ", "x" * 161, "\ud800", "One", "Two", "Three"):
                hug.preview_image(self.image, label=label)
        self.assertEqual([item["label"] for item in proof], ["One", "Two"])

    def test_only_successful_private_form_gets_images(self):
        image = self.image

        class Prepared:
            status = "ok"
            calls = 0

            def submit(self, inputs):
                self.calls += 1
                hug.preview_image(image, label="Before")
                return {"status": self.status, "value": "Plain text"}

        prepared = Prepared()
        request = {"action": "submit", "id": "compare", "values": {}}
        for options in ({}, {"preview_images": True, "shared": True}):
            session = Session(**options)
            session.forms["compare"] = (prepared, {}, ())
            self.assertEqual(session.respond(request), {"result": "Plain text"})
        session = Session(preview_images=True)
        session.forms["compare"] = (prepared, {}, ())
        for status in ("invalid", "failed", "denied"):
            prepared.status = status
            self.assertNotIn("images", session.respond(request))
        prepared.status = "ok"
        reply = session.respond(request)
        self.assertEqual(reply["result"], "Plain text")
        self.assertEqual([item["label"] for item in reply["images"]], ["Before"])
        self.assertEqual(prepared.calls, 6)


@unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
class ChosenImage(unittest.TestCase):
    def setUp(self):
        import runpy
        import shutil
        import tempfile
        from pathlib import Path

        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = (
            Path(__file__).resolve().parents[1] / "examples/image_workshop/workshop.py"
        )
        shutil.copyfile(source, self.root / "workshop.py")
        self.open_png = runpy.run_path(str(self.root / "workshop.py"))["open_png"]
        self.output = self.root / "landscape.png"

    def png(self, size, **options):
        from PIL import Image

        stream = BytesIO()
        image = Image.new("RGBA", size, (128, 0, 0, 0))
        image.putpixel((size[0] // 2, size[1] // 2), (0, 55, 98, 255))
        image.save(stream, "PNG", **options)
        return stream.getvalue()

    def test_replay_selected_pixels_and_strip_metadata(self):
        import subprocess
        import sys

        from PIL import Image, PngImagePlugin

        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", "private")
        data = self.png((36, 16), pnginfo=info)
        text = self.open_png(data, width=16, mode="RGB")
        with capture_images() as images:
            self.assertEqual(text, self.open_png(data, width=16, mode="RGB"))
        self.assertEqual(
            [item["text"] for item in images], ["36 × 16 · RGBA", "16 × 16 · RGB"]
        )
        self.assertFalse(self.output.exists())
        self.assertNotIn("private", text)
        result = self.open_png(data, width=16, mode="RGB", export=True)
        with Image.open(self.output) as image:
            self.assertNotIn("Comment", image.info)
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
            self.assertEqual(image.getpixel((8, 8)), (0, 55, 98))
        before = self.output.read_bytes()
        with self.assertRaises(hug.InputError):
            self.open_png(data, export=True)
        self.assertEqual(self.output.read_bytes(), before)
        (self.root / "chosen.png").write_bytes(data)
        code = result.split("\nPython\n", 1)[1]
        (self.root / "replay.py").write_text(
            code + '\nassert Image.open("landscape.png").tobytes() == image.tobytes()\n'
        )
        subprocess.run(
            [sys.executable, "-B", "replay.py", "chosen.png"],
            cwd=self.root,
            timeout=10,
            check=True,
        )

    def test_invalid_input_does_not_export(self):
        from PIL import Image

        animated = self.png(
            (20, 15), save_all=True, append_images=[Image.new("RGBA", (20, 15))]
        )
        valid = self.png((32, 28))
        with capture_images() as images:
            for data in (
                b"bad",
                valid[:-3],
                valid + b"junk",
                b"x" * 49_153,
                animated,
                self.png((1001, 1000)),
            ):
                with self.assertRaises(hug.InputError) as error:
                    self.open_png(data, export=True)
                self.assertEqual(error.exception.field, "png")
            with self.assertRaises(hug.InputError) as error:
                self.open_png(self.png((1, 1000)), frame="Full", export=True)
            self.assertEqual(error.exception.field, "width")
        self.assertEqual(images, [])
        self.assertFalse(self.output.exists())
