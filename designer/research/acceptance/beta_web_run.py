"""Browser editor → trusted desktop and web, entirely on disposable shipping.

Run with a Playwright Python. Set HUG_STUDIO_BETA_PYTHON to the absolute
Python path in the Qt-enabled installation containing the sibling hug CLI.
Only the temporary package initializer drives Qt, and only offscreen.
"""

import json
import os
import re
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_runtime import EXAMPLES, NAME, SUFFIX, server

# The example file is unchanged. Importing its scratch package records
# the trust boundary. Wait through the temporary opening event loop until
# a real form exists, then leave it open so studio must stop it.
PROBE = r"""
import json
import os
from pathlib import Path
from time import monotonic

root = Path(__file__).parent
(root / "imported").touch()
if os.getenv("QT_QPA_PLATFORM") == "offscreen":
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QAbstractButton, QApplication, QLabel, QLineEdit, QPlainTextEdit,
        QPushButton, QScrollArea,
    )

    app = QApplication.instance()
    if app is None or app.platformName() != "offscreen":
        raise RuntimeError("Expected an isolated desktop worker")
    app.aboutToQuit.connect(lambda: (root / "closed").touch())
    deadline = monotonic() + 12

    def _poll():
        window = next((w for w in app.topLevelWidgets()
                       if isinstance(w, QScrollArea) and w.isVisible()), None)
        if window is not None:
            weight = window.findChild(QLineEdit, "weight")
            submit = window.findChild(QPushButton, "submit")
            result = window.findChild(QPlainTextEdit, "result")
            if weight and submit and result:
                if not weight.text() and weight.hasFocus():
                    QTest.keyClicks(weight, "10")
                    submit.setFocus()
                    QTest.keyClick(submit, Qt.Key.Key_Space)
                if result.isVisible() and result.toPlainText() and submit.isEnabled():
                    report = dict(title=window.windowTitle(), weight=weight.text(),
                                  result=result.toPlainText(), submit=submit.text(),
                                  labels=[w.text() for kind in (QAbstractButton, QLabel)
                                          for w in window.findChildren(kind) if w.isVisible()])
                    (root / "quote.tmp").write_text(json.dumps(report))
                    (root / "quote.tmp").replace(root / "quote.json")
                    return
        if monotonic() < deadline:
            QTimer.singleShot(25, _poll)

    QTimer.singleShot(0, _poll)
"""
BRAND = re.compile(r"\bhug\b", re.IGNORECASE)


class BrowserRun(unittest.TestCase):
    def review(self, surface):
        page = self.studio
        page.locator("#run").press("Enter")
        dialog = page.get_by_role("dialog", name="Run trusted Python?")
        choice = dialog.get_by_role("combobox", name="Run on")
        expect(choice).to_be_enabled()
        expect(choice).to_have_value("web")
        if surface == "native":
            choice.select_option("native")
            expect(dialog).to_contain_text("desktop window")
        else:
            expect(dialog).to_contain_text("live form on loopback")
        expect(dialog).to_contain_text("Running imports Python")
        expect(dialog).to_contain_text(NAME)
        self.assertFalse((self.package / "imported").exists())
        return dialog

    def stop(self):
        self.studio.get_by_role("button", name="Stop app").press("Enter")
        expect(self.studio.locator("#run")).to_have_text("Run locally")
        expect(self.studio.locator("#status")).to_have_text("Stopped")

    def native_quote(self):
        page = self.studio
        self.review("native").get_by_role("button", name="Cancel").press("Enter")
        self.review("native").get_by_role("button", name="Trust and run").press("Enter")
        dialog = page.get_by_role("dialog", name="Running locally")
        expect(dialog).to_contain_text("desktop process has started")
        expect(dialog.get_by_role("link")).to_have_count(0)
        try:
            quote = self.package / "quote.json"
            deadline = time.monotonic() + 15
            while not quote.exists():
                self.assertLess(
                    time.monotonic(), deadline, page.locator("#body").inner_text()
                )
                page.wait_for_timeout(50)
            report = json.loads(quote.read_text())
            self.assertEqual(report["title"], "Calculate Shipping")
            self.assertEqual(report["submit"], "Calculate Shipping")
            self.assertEqual((report["weight"], report["result"]), ("10", "12.5"))
            self.assertNotRegex(" ".join(report["labels"]), BRAND)
            self.assertEqual(len(page.context.pages), 1)
            self.assertFalse((self.package / "closed").exists())
        finally:
            self.stop()
        if os.name != "nt":  # Windows stops the supervised tree with taskkill.
            self.assertTrue((self.package / "closed").exists())
        (self.package / "imported").unlink()

    def web_quote(self):
        page = self.studio
        self.review("web").get_by_role("button", name="Trust and run").press("Enter")
        link = page.get_by_role("link", name="Open running app")
        expect(link).to_be_visible()
        try:
            target = urlsplit(link.get_attribute("href"))
            self.assertEqual((target.scheme, target.hostname), ("http", "127.0.0.1"))
            self.assertTrue(target.port)
            self.assertNotIn(target.netloc, self.listeners)
            self.listeners.add(target.netloc)
            with page.context.expect_page() as opened:
                link.press("Enter")
            app = opened.value
            expect(app).to_have_title("Calculate Shipping")
            expect(app.locator("main h1")).to_have_text("Calculate Shipping")
            expect(app.locator("body")).not_to_contain_text(BRAND)
            weight = app.get_by_role("textbox", name="Weight")
            weight.fill("10")
            submit = app.get_by_role("button", name="Calculate Shipping")
            submit.press("Space")
            expect(app.locator("#hug-result")).to_have_text("12.5")
            app.get_by_role("checkbox", name="International").press("Space")
            submit.press("Space")
            expect(app.locator("#hug-result")).to_have_text("45.0")
            expect(app.locator("body")).not_to_contain_text(BRAND)
            self.assertTrue((self.package / "imported").exists())
            app.close()
        finally:
            self.stop()
        with self.assertRaises(ConnectionRefusedError):
            socket.create_connection((target.hostname, target.port), timeout=2).close()

    def test_browser_launches_and_stops_both_shipping_apps(self):
        python = Path(os.environ.get("HUG_STUDIO_BETA_PYTHON", sys.executable))
        self.assertTrue(python.is_absolute() and python.is_file())
        hug = python.with_name("hug" + SUFFIX)
        with tempfile.TemporaryDirectory(prefix="studio beta ") as scratch:
            root = Path(scratch)
            self.package = root / "parcel"
            self.package.mkdir()
            source = (EXAMPLES / "shipping/file.py").read_bytes()
            module = self.package / "file.py"
            module.write_bytes(source)
            (self.package / "__init__.py").write_text(PROBE, encoding="utf-8")
            with (
                patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"),
                server(
                    root, hug, "design", "--web", "--no-open", NAME, python=python
                ) as url,
                sync_playwright() as playwright,
                getattr(
                    playwright, os.getenv("GUIBUILDER_BROWSER", "chromium")
                ).launch() as browser,
                browser.new_context(service_workers="block") as context,
            ):
                self.listeners = {url.netloc}
                denied = []

                def local(route):
                    address = urlsplit(route.request.url)
                    if address.scheme == "http" and address.netloc in self.listeners:
                        route.continue_()
                    else:
                        denied.append(address.hostname)
                        route.abort()

                context.route("**/*", local)
                self.studio = page = context.new_page()
                page.set_default_timeout(10000)
                page.goto(url.geturl())
                expect(page).to_have_title("hug studio")
                expect(page.locator("header .brand")).to_have_text("hug studio")
                expect(page.locator("header .brand svg")).to_be_visible()
                expect(page.locator("#prop-label")).to_have_value("Weight")
                expect(
                    page.frame_locator("#preview").get_by_role("button")
                ).to_be_disabled()
                self.native_quote()
                self.web_quote()
                self.assertEqual(denied, [])
                self.assertEqual(module.read_bytes(), source)
                self.assertFalse(module.with_suffix(".hug.toml").exists())


if __name__ == "__main__":
    unittest.main()
