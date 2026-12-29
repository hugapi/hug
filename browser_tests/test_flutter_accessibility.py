"""Run the Flutter web checks against installed Hug and renderer wheels."""

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from hug._browser_fixture import browser_name

# The standalone Flutter checks import one another as sibling scripts.
with patch.object(
    sys, "path", [str(Path(__file__).resolve().parents[1] / "flutter"), *sys.path]
):
    import check_object_workspace_draft
    import test_browser


@unittest.skipUnless(os.name == "posix", "Flutter preview uses select on a pipe")
@unittest.skipUnless(browser_name() == "chromium", "Flutter Chromium checks")
@unittest.skipUnless(importlib.util.find_spec("hug_flutter"), "requires hug[app]")
class FlutterAccessibility(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, HUG_PYTHON=sys.executable))
        self.folder = self.enterContext(tempfile.TemporaryDirectory())
        driver = self.enterContext(sync_playwright())
        self.browser = self.enterContext(driver.chromium.launch())
        self.command = [Path(sys.executable).with_name("hug"), "web", "--flutter"]

    def test_opening_status_until_first_frame(self):
        Path(self.folder, "logbook.py").write_text(
            test_browser.PROJECT, encoding="utf-8"
        )
        test_browser.exercise(self.browser, self.command, self.folder)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires Pillow")
    def test_transferred_draft_descriptions(self):
        with test_browser.session(
            self.browser, self.command, self.folder, "PIL.Image.new", 1280
        ) as (page, _):
            check_object_workspace_draft.exercise(page)
