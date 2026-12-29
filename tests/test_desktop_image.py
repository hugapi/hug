"""The trusted desktop renderer receives bytes only from the shared asset resolver."""

import tempfile
import unittest
from pathlib import Path

from hug import _native


class MountedImages(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.mounts = [("/art", str(self.root))]
        self.images = _native.desktop_images(self.mounts, ["/"])

    def test_only_explicit_local_rasters_within_the_size_budget(self):
        path = self.root / "desk.PNG"
        path.write_bytes(b"desk")
        self.assertEqual(self.images.read("/art/desk.PNG"), b"desk")
        self.assertIsNone(self.images.read("/art/absent.jpg"))
        with path.open("wb") as stream:
            stream.truncate(8 * 1024 * 1024 + 1)
        self.assertIsNone(self.images.read("/art/desk.PNG"))
        for url in (
            "/photos/desk.png",
            "/artist/desk.png",
            "/art/site.css",
            "/art/a.svg",
            "https://example.org/art/desk.png",
        ):
            with self.subTest(url=url):
                with self.assertRaisesRegex(ValueError, "hug.assets"):
                    self.images.check(url)
                with self.assertRaisesRegex(ValueError, "hug.assets"):
                    self.images.read(url)

    def test_mounted_paths_cannot_also_be_routes_or_nested_mounts(self):
        with self.assertRaises(ValueError):
            _native.desktop_images(self.mounts, ["/art/{photo}"])
        with self.assertRaises(ValueError):
            _native.desktop_images([*self.mounts, ("/art/gallery", str(self.root))], [])
