"""Run with a matched core via python -IB flutter/test_mounted_image.py."""

import base64
import runpy
import tempfile
import unittest
import zlib
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

runtime = runpy.run_path(str(Path(__file__).with_name("test_visual_runtime.py")))[
    "runtime"
]

DOT = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNQcGgAAAFkAOHHE8n2AAAAAElFTkSuQmCC"
PNG = base64.b64decode(DOT)
SOURCE = """\
import hug

hug.assets("/icons", directory="icons")

def identify(request):
    if request.authorization != "Fiction":
        raise PermissionError
    return "member"

@hug.page("/")
def public():
    return hug.column(
        hug.image("/icons/dot.png", alt="Workbench"),
        hug.image("/icons/dot.png", alt=""),
        hug.image("/icons/missing.png", alt="Hinge"),
    )

@hug.page("/member", provide={"_actor": identify})
def member(*, _actor):
    return hug.image("/icons/dot.png", alt="Approved diagram")
"""


class MountedImage(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        Path("icons").mkdir()
        Path("icons/dot.png").write_bytes(PNG)
        self.path = Path("app.py")
        self.path.write_text(SOURCE, encoding="utf-8")

    def session(self, guarded=False):
        path, names, text, settings = runtime.select("app.py")
        session = runtime.Session()
        if guarded:
            settings.update(page="/member", sign_in=True)
        module = runtime._worker._load(path)
        runtime._worker._async_worker(
            lambda aw: runtime.prepare(session, module, path, names, aw, text, settings)
        )
        return session

    def test_accessible_and_decorative_nodes_without_paths(self):
        session = self.session()
        reply = session.respond({"action": "open"})
        self.assertEqual(
            reply["root"]["children"],
            [
                {"kind": "image", "alt": "Workbench", "png": DOT},
                {"kind": "image", "alt": "", "png": DOT},
                {"kind": "image", "alt": "Hinge"},
            ],
        )
        self.assertNotIn("icons", str(reply))
        self.assertNotIn(
            DOT, str(session.respond({"action": "image", "path": "/icons/dot.png"}))
        )

    def test_guarded_web_access_waits_for_sign_in(self):
        session = self.session(guarded=True)
        accounts = runtime._WebAccounts(session)
        self.addCleanup(accounts.close)
        with patch.object(session, "images", wraps=session.images) as images:
            self.assertEqual(
                accounts.respond({"action": "open"}), {"sign_in": "/member"}
            )
            self.assertEqual(
                accounts.respond({"action": "sign_in", "authorization": "Other"}),
                {"denied": True},
            )
            images.read.assert_not_called()
            result = accounts.respond({"action": "sign_in", "authorization": "Fiction"})
            self.assertEqual(
                result["root"], {"kind": "image", "alt": "Approved diagram", "png": DOT}
            )
            images.read.assert_called_once_with("/icons/dot.png")

    def test_unmounted_or_non_png_sources_do_not_trigger_reads(self):
        session = self.session(guarded=True)
        with patch.object(session, "images", wraps=session.images) as images:
            for name in (
                "/icon/dot.png",
                "/icons/dot.jpg",
                "/icons/../dot.png",
                "https://example.test/x.png",
            ):
                with self.assertRaises(runtime.Unsupported):
                    session.component(("image", name, ""))
            images.read.assert_not_called()

    def test_link_missing_and_malformed_are_inert(self):
        Path("bad.png").write_bytes(PNG)
        Path("icons/link.png").symlink_to(Path("../bad.png"))
        Path("icons/error.png").write_bytes(b"bad")
        session = self.session(guarded=True)
        for name in ("link", "missing", "error"):
            self.assertEqual(
                session.component(("image", f"/icons/{name}.png", "Alt")),
                {"kind": "image", "alt": "Alt"},
            )
        for _ in range(21):
            self.assertIn("png", session.component(("image", "/icons/dot.png", "")))
        self.assertNotIn("png", session.component(("image", "/icons/dot.png", "")))

    def test_boundaries(self):
        def chunk(tag, data):
            return (
                len(data).to_bytes(4, "big")
                + tag
                + data
                + zlib.crc32(tag + data).to_bytes(4, "big")
            )

        for bad in (
            PNG + b"tail",
            PNG[:-1],
            PNG[:33] + chunk(b"acTL", b"") + PNG[33:],
            PNG[:8] + chunk(b"IHDR", (8193).to_bytes(4, "big") + PNG[20:29]) + PNG[33:],
            PNG[:33] + chunk(b"tEXt", bytes(1024 * 1024)) + PNG[33:],
        ):
            self.assertIsNone(runtime._still_png(bad))


if __name__ == "__main__":
    unittest.main()
