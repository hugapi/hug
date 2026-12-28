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
