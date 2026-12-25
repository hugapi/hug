"""Read only the installed manual over loopback, from an unrelated project."""

import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tests"), *sys.path]):
    from test_runtime import request, server_process


class Manual(unittest.TestCase):
    def setUp(self):
        root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug manual "))
        )
        self.project = root / "project"
        self.project.mkdir()
        # Project documentation cannot build, and importing Python would write
        # a marker. Neither should affect the installed manual on any request.
        (self.project / "pyproject.toml").write_text("[broken", encoding="utf-8")
        (self.project / "app.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\n', encoding="utf-8"
        )
        (self.project / "README.md").write_text("# LocalCanary", encoding="utf-8")
        (self.project / "docs").mkdir()
        (self.project / "docs/local.md").write_text("# LocalCanary", encoding="utf-8")
        binary = shutil.which("hug")
        self.assertIsNotNone(binary, "Install the wheel and activate its environment")
        output, errors = root / "url", root / "errors"
        process = self.enterContext(
            server_process(
                [binary, "docs", "--manual", "--no-open"],
                cwd=self.project,
                output=output,
                errors=errors,
                env=dict(os.environ, HUG_PYTHON=str(root / "no-python")),
            )
        )
        deadline = time.monotonic() + 15
        while process.poll() is None and time.monotonic() < deadline:
            self.url = output.read_text().strip()
            if re.fullmatch(r"http://127\.0\.0\.1:\d+/", self.url):
                return
            time.sleep(0.05)
        self.fail(errors.read_text())

    def tearDown(self):
        self.assertEqual(
            {p.name for p in self.project.iterdir()},
            {"app.py", "README.md", "pyproject.toml", "docs"},
        )

    def test_only_the_manual_is_served_to_the_expected_origin(self):
        address = urlsplit(self.url).netloc
        self.assertEqual(request(address, {"weight": "10"})[0], 405)
        for headers in (
            {"Host": "untrusted.invalid"},
            {"Origin": "https://untrusted.invalid"},
            {"Origin": "null"},
        ):
            with self.subTest(headers=headers):
                self.assertEqual(request(address, **headers)[0], 403)
        for path in (
            "/app.py",
            "/README.md",
            "/pyproject.toml",
            "/reference/app/",
            "/docs/local/",
        ):
            with self.subTest(path=path):
                self.assertEqual(request(address, path=path)[0], 404)
        for path in ("/", "/_hug/index.js"):
            status, cookie, body = request(address, path=path, Origin=self.url[:-1])
            self.assertEqual(status, 200)
            self.assertIsNone(cookie)
            self.assertNotIn("LocalCanary", body)
            self.assertNotIn("hug-stale", body)

    def test_search_and_board_without_external_network(self):
        with sync_playwright() as playwright, launch_browser(playwright) as browser:
            for scripts in (True, False):
                with self.subTest(scripts=scripts):
                    page = browser.new_page(
                        java_script_enabled=scripts,
                        viewport={"width": 320, "height": 700},
                    )
                    page.set_default_timeout(5000)
                    try:
                        self.read_board(page, scripts)
                    finally:
                        page.close()

    def read_board(self, page, scripts):
        errors = []
        page.on("requestfailed", lambda r: errors.append(r.url))
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route(
            "**/*",
            lambda r: (
                r.continue_() if r.request.url.startswith(self.url) else r.abort()
            ),
        )
        page.goto(self.url)
        query = page.get_by_role("searchbox", name="Search docs")
        if scripts:
            query.fill("calculate_shipping")
            expect(page.locator("#hug-matches a").first).to_contain_text(
                "examples.shipping.file"
            )
            query.press("Enter")
            page.wait_for_url("**/shipping/file/calculate_shipping/index.html")
            expect(page.get_by_role("main")).to_contain_text("international")
            page.locator("summary").press("Enter")
        else:
            expect(query).to_be_hidden()
        page.get_by_role("navigation").get_by_role(
            "link", name="Message board", exact=True
        ).press("Enter")
        expect(
            page.get_by_role("heading", name="Change a working board")
        ).to_be_visible()
        expect(page.get_by_role("main")).to_contain_text("def create_post")
        self.assertEqual(errors, [])
