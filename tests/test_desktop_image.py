"""The trusted desktop renderer receives bytes only from the shared asset resolver."""

import importlib.util
import inspect
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import hug
from hug import _native
from test_runtime import HUG, request, server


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


def _schedule(protected):
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPushButton

    from hug import _desktop_guard
    from hug._desktop_image import Image

    app = QApplication.instance() or QApplication([])
    if protected:
        _desktop_guard.authorization = lambda start: "demo"

    def exercise():
        (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
        photo, decorative, missing = window.findChildren(Image)
        if not protected:
            before = window.findChild(QPushButton, "link./before")
            after = window.findChild(QPushButton, "link./after")
            before.setFocus()
            QTest.keyClick(before, Qt.Key.Key_Tab)
            assert after.hasFocus()
        deadline = monotonic() + 5
        while (
            photo.pixmap().isNull()
            or decorative.pixmap().isNull()
            or "unavailable" not in missing.text()
        ):
            assert monotonic() < deadline, "Image or feedback did not arrive"
            QTest.qWait(10)
        assert photo.pixmap().width() == 480 and photo.pixmap().height() == 240
        assert photo.accessibleDescription() == ""
        name = QAccessible.Text.Name
        assert QAccessible.queryAccessibleInterface(photo).text(name) == "Return slot"
        assert not QAccessible.queryAccessibleInterface(decorative).text(name)
        assert missing.textFormat() == Qt.TextFormat.PlainText
        assert missing.text() == "Image unavailable. <Map>"
        assert missing.accessibleDescription() == "Image unavailable."
        assert all(
            w.focusPolicy() == Qt.FocusPolicy.NoFocus
            for w in (photo, decorative, missing)
        )
        if not protected:
            assert after.hasFocus()
            QTest.keyClick(after, Qt.Key.Key_Backtab)
            assert before.hasFocus()
        window.close()

    def drive():
        if not any(
            w.isVisible() and w.inherits("QScrollArea") for w in app.topLevelWidgets()
        ):
            QTimer.singleShot(10, drive)
            return
        try:
            QTest.qWait(10)
            exercise()
        except Exception:  # noqa: BLE001 - propagate Qt failures to the parent
            traceback.print_exc()
            app.exit(1)
        else:
            Path("finished").touch()
            app.quit()

    QTimer.singleShot(0, drive)
    return app


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class DesktopImage(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.package = self.root / "project"
        self.public = self.package / "public"
        self.public.mkdir(parents=True)

    def save_png(self, name, width, height):
        from PySide6.QtGui import QImage

        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(0x2277AA)
        self.assertTrue(image.save(str(self.public / name)))

    def exercise(self, protected):
        self.save_png("desk.png", 960, 480)
        (self.package / "__init__.py").write_text(
            "import os\n"
            + inspect.getsource(_schedule)
            + f'\nif os.environ.get("HUG_IMAGE_DRIVER"):\n    _app = _schedule({protected})\n',
            encoding="utf-8",
        )
        page = """
import hug
hug.assets("/art", directory="public")

@hug.page("/before")
def before():
    return hug.text("Before")

@hug.page("/after")
def after():
    return hug.text("After")

def identify(request):
    if request.authorization == "demo":
        return "operator"
    raise PermissionError
"""
        page += (
            '@hug.page("/", provide={"_actor": identify})\ndef home(*, _actor):\n'
            if protected
            else '@hug.page("/")\ndef home():\n'
        )
        page += """    return hug.column(
        hug.image("/art/desk.png", alt="Return slot"),
        hug.image("/art/desk.png", alt=""),
        hug.image("/art/missing.png", alt="<Map>"),
    )
"""
        if not protected:
            page = page.replace(
                "hug.column(", 'hug.column(hug.link("Before", "/before"),'
            ).replace('alt="<Map>"),', 'alt="<Map>"), hug.link("After", "/after"),')
        (self.package / "app.py").write_text(page, encoding="utf-8")
        command = [HUG, "ui", "--native"]
        if protected:
            command.append("--sign-in")
        child = subprocess.run(
            [*command, "project/app.py"],
            cwd=self.root,
            env=dict(
                os.environ,
                QT_QPA_PLATFORM="offscreen",
                HUG_PYTHON=sys.executable,
                HUG_IMAGE_DRIVER="1",
            ),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertTrue((self.root / "finished").exists(), child.stderr)

    def test_public_page_keyboard_and_alt(self):
        self.exercise(False)
        # A separate, explicitly launched server gets the identical project.
        with server(self.root, "project/app.py", dev=True) as host:
            status, _, html = request(host)
            self.assertEqual(status, 200)
            self.assertIn('src="/art/desk.png"', html)
            self.assertIn('alt="Return slot"', html)
            self.assertEqual(request(host, path="/art/missing.png")[0], 404)
            with closing(HTTPConnection(host, timeout=5)) as connection:
                connection.request("GET", "/art/desk.png")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(
                    response.read(), (self.public / "desk.png").read_bytes()
                )

    def test_protected_page_uses_the_same_public_assets(self):
        self.exercise(True)

    def test_dimensions_and_declared_decoder(self):
        from hug._desktop_image import _load

        images = _native.desktop_images([("/art", str(self.public))], [])
        self.save_png("too-wide.png", 8193, 1)
        self.assertIsNone(_load(images, "/art/too-wide.png"))
        self.save_png("too-many.png", 2100, 2100)
        self.assertIsNone(_load(images, "/art/too-many.png"))
        self.save_png("wrong.png", 4, 3)
        (self.public / "wrong.png").rename(self.public / "wrong.jpg")
        self.assertIsNone(_load(images, "/art/wrong.jpg"))

    def test_preview_and_unshown_page_do_not_load_images(self):
        from PySide6.QtWidgets import QApplication

        from hug import _desktop, _desktop_image, _desktop_page

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            app = QApplication.instance() or QApplication([])
        images = _native.desktop_images([("/art", str(self.public))], [])
        with patch.object(_desktop_image, "run_task") as task:
            preview = _desktop.page_widget({"kind": "image", "path": "/art/desk.png"})
            live = _desktop_page.build_page(
                lambda: hug.image("/art/desk.png", alt="Desk"),
                lambda value: value,
                images=images,
            )
            preview.show()
            self.addCleanup(preview.close)
            app.processEvents()
            self.assertTrue(preview.pixmap().isNull())
            self.assertFalse(live.isVisible())
            with self.assertRaisesRegex(ValueError, "hug.assets"):
                _desktop_page.build_page(
                    lambda: hug.image("/elsewhere/desk.png", alt="Desk"),
                    lambda value: value,
                    images=images,
                )
            task.assert_not_called()
