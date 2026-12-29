"""Run with installed hug[sites,browser] and hug-studio, from outside the source tree."""

import functools
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class Websites(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.browser = self.enterContext(sync_playwright()).chromium.launch()
        self.addCleanup(self.browser.close)

    def launch(self, *args):
        proc = subprocess.Popen(
            ["hug", *args], cwd=self.root, stdout=subprocess.PIPE, text=True
        )
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait, timeout=10)
        self.addCleanup(proc.terminate)
        return next(line.strip() for line in proc.stdout if line.startswith("http://"))

    def test_static(self):
        server = self.enterContext(
            ThreadingHTTPServer(
                ("127.0.0.1", 0),
                functools.partial(SimpleHTTPRequestHandler, directory=self.root),
            )
        )
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        for source, link, heading in (
            ("examples/blog", "About", "About the journal"),
            ("examples/field_notes", "Reading the tide", "Reading the tide"),
            ("website", "Build your first page", "Your first page"),
        ):
            site = self.root / "repo"
            if site.exists():
                shutil.rmtree(site)
            subprocess.run(
                [
                    "hug",
                    "build",
                    ROOT / source,
                    "--static",
                    "--output",
                    site,
                    "--base-url",
                    "https://hug.example/repo/",
                ],
                cwd=self.root,
                check=True,
            )
            for width in (1280, 390):
                page = self.browser.new_page(viewport={"width": width, "height": 900})
                url = f"http://127.0.0.1:{server.server_port}/repo/"
                page.goto(url)
                expect(page.locator("link[rel=canonical]")).to_have_attribute(
                    "href", "https://hug.example/repo/"
                )
                self.assertTrue(
                    page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth && [...document.images].every(i=>i.naturalWidth&&i.hasAttribute('alt'))"
                    )
                )
                page.keyboard.press("Tab")
                self.assertEqual(page.evaluate("document.activeElement.tagName"), "A")
                if out := os.getenv("SITE_PROOF"):
                    page.screenshot(
                        path=Path(out) / f"{Path(source).name}-{width}.png",
                        full_page=True,
                    )
                page.get_by_role("link", name=link).first.focus()
                page.keyboard.press("Enter")
                expect(page.locator("h1")).to_have_text(heading)
                if source == "website":
                    page.goto(url + "es/")
                    expect(page.locator("html")).to_have_attribute("lang", "es")
                    page.goto(url + "manual/")
                    page.get_by_role("searchbox").fill("shipping")
                    expect(page.locator("#hug-matches a").first).to_be_visible()
                    page.locator("#hug-matches a").first.click()
                    self.assertIn("/repo/manual/", page.url)
                    page.goto(url + "search.html")
                    page.context.set_offline(True)
                    page.get_by_role("searchbox").fill("shipping")
                    expect(page.locator("li").first).to_be_visible()
                    page.context.set_offline(False)
                page.close()

    def test_studio(self):
        file = self.root / "app.py"
        source = b"""# A handwritten page\nfrom pathlib import Path\nimport hug\nPath("ran").touch()\n@hug.page("/")\ndef home(): return hug.heading("Coast")  # preserve\n"""
        source = ("# A line separator \u2028 in a comment\n".encode() + source).replace(
            b"\n", b"\r\n"
        )
        file.write_bytes(source)
        page = self.browser.new_page()
        page.goto(self.launch("design", ".", "--site"))
        field = page.get_by_label("heading", exact=True).first
        expect(field).to_have_value("Coast")
        field.fill("Shore")
        expect(page.locator("#preview")).to_contain_text("Shore")
        page.locator("#path").fill("/about")
        page.locator("#heading").fill("About")
        page.locator("#save").click()
        expect(page.locator("output")).to_contain_text("Saved")
        self.assertTrue(
            file.read_bytes().startswith(source.replace(b'"Coast"', b"'Shore'"))
        )
        page.reload()
        expect(page.locator("#preview")).to_contain_text("About")
        self.assertFalse((self.root / "ran").exists())
        expect(page.locator("#build")).to_be_disabled()
        helper = self.root / "helper.py"
        helper.write_text("value = 1")
        page.locator("#trust").check()
        page.locator("#build").click()
        expect(page.locator("output")).to_contain_text("Source changed")
        self.assertFalse((self.root / "ran").exists())
        page.locator("#reopen").click()
        expect(page.locator("output")).to_contain_text("Opened without")
        page.locator("#trust").check()
        page.locator("#build").click()
        expect(page.locator("output")).to_contain_text("2 public pages")
        self.assertTrue((self.root / "ran").exists())
        self.assertIn("Shore", (self.root / "dist/index.html").read_text())
        file.write_bytes(source)
        page.locator("#save").click()
        expect(page.locator("output")).to_contain_text("Source changed")
        self.assertEqual(file.read_bytes(), source)

    def test_template_round_trip(self):
        shutil.copytree(ROOT / "website", self.root, dirs_exist_ok=True)
        source = self.root / "templates/start.html"
        before = source.read_bytes()
        page = self.browser.new_page()
        page.goto(self.launch("design", ".", "--site"))
        field = page.get_by_label("start.html h1")
        field.fill("First & second")
        page.locator("#save").click()
        expect(page.locator("output")).to_contain_text("Saved")
        self.assertEqual(
            source.read_bytes(),
            before.replace(b"Your first page", b"First &amp; second"),
        )
        page.reload()
        expect(page.get_by_label("start.html h1")).to_have_value("First & second")

    def test_hybrid_submission(self):
        shutil.copytree(ROOT / "examples/hybrid", self.root, dirs_exist_ok=True)
        page = self.browser.new_page()
        page.goto(self.launch("serve", ".", "--base-path", "/repo/"))
        page.get_by_label("Message").fill("hello")
        with page.expect_response("**/repo/contact") as response:
            page.get_by_role("button", name="Send").click()
        self.assertEqual(response.value.json(), {"received": 5})

    def test_reload(self):
        (self.root / "site.toml").touch()
        file = self.root / "app.py"
        file.write_text(
            'import hug\n@hug.page("/")\ndef home():return hug.heading("Before")'
        )
        page = self.browser.new_page()
        page.goto(self.launch("dev", "."))
        expect(page.locator("h1")).to_have_text("Before")
        file.write_text(file.read_text().replace("Before", "After"))
        expect(page.locator("h1")).to_have_text("After", timeout=15000)


if __name__ == "__main__":
    unittest.main()
