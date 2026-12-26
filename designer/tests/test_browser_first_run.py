"""Enter an empty browser project, save a typed form and page, and reopen."""

import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, server


class FirstRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.project = Path(self.enterContext(tempfile.TemporaryDirectory()))

    @contextmanager
    def launch(self):
        with (
            server(
                self.project, HUG, "design", "--web", "--no-open", python=sys.executable
            ) as url,
            self.browser.new_page(viewport={"width": 1024, "height": 768}) as page,
        ):
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "request",
                lambda r: (
                    errors.append("Unexpected network request")
                    if not r.url.startswith(f"http://{url.netloc}/")
                    else None
                ),
            )
            page.goto(url.geturl())
            yield page
            self.assertEqual(errors, [])

    def test_project_registration_filter_tracks_refresh_without_imports(self):
        file = self.project / "tools.py"
        module = """from pathlib import Path
Path(__file__).with_name("imported").touch()
import hug

@hug.page("/")
def home(): return hug.heading("Welcome")

def get_receipt(number: int): return number
"""
        file.write_text(
            module
            + """
@hug.get("/receipts")
def list_receipts(): return []
""",
            encoding="utf-8",
        )
        with self.launch() as p:
            p.set_viewport_size({"width": 360, "height": 620})
            dialog = p.get_by_role("dialog")
            combo = dialog.get_by_role("combobox", name="Registration")
            rows = dialog.locator(".project-results")
            combo.select_option(label="GET")
            expect(rows.locator("button")).to_have_count(1)
            expect(rows).to_contain_text("list_receipts")
            expect(rows).not_to_contain_text("get_receipt")
            refresh = dialog.get_by_role("button", name="Refresh list")
            file.write_text(
                module
                + """
@hug.get("/stock")
def list_stock(): return []
""",
                encoding="utf-8",
            )
            refresh.press("Enter")
            expect(rows).to_contain_text("list_stock")
            expect(combo).to_have_value("get")
            file.write_text(module, encoding="utf-8")
            refresh.press("Enter")
            expect(combo).to_have_value("")
            expect(rows).to_contain_text("get_receipt")
            expect(rows).not_to_contain_text("list_stock")
            combo.select_option(label="Direct registrations")
            expect(rows.locator("button")).to_have_count(1)
            expect(rows).to_contain_text("home")
            self.assertTrue(dialog.evaluate("el => el.scrollWidth <= el.clientWidth"))
        self.assertEqual(list(self.project.iterdir()), [file])

    def test_blank_project_offers_both_paths_without_a_tab_tour(self):
        with self.launch() as p:
            intro = p.locator("#empty")
            create = intro.get_by_role("button", name="New function")
            expect(create).to_be_focused()
            expect(intro).to_contain_text("add its page")
            page = p.get_by_role("button", name="New page", exact=True)
            expect(page).to_have_count(1)
            for width, height in ((1024, 768), (320, 568)):
                p.set_viewport_size({"width": width, "height": height})
                expect(create).to_be_in_viewport(ratio=1)
                expect(page).to_be_in_viewport(ratio=1)
                p.keyboard.press("Enter")
                pair = p.get_by_label("Create a page for this function")
                expect(pair).not_to_be_checked()
                # A full-width input wrapped the visible checkbox onto a row
                # of its own, far away from the text it controls.
                self.assertLess(pair.bounding_box()["width"], 30)
                p.keyboard.press("Escape")
                expect(create).to_be_focused()
            page.press("Enter")
            expect(p.get_by_label("Page heading")).to_be_focused()
            p.keyboard.press("Escape")
            expect(page).to_be_focused()
        self.assertEqual(list(self.project.iterdir()), [])

    def test_immediate_reopen_keeps_the_new_signature_check_alive(self):
        with self.launch() as p:
            start = p.locator("#empty").get_by_role("button", name="New function")
            # Deliver both actions in one browser task so the queued close
            # event for the first dialog reaches the second editor.
            start.evaluate(
                """button => {
                    button.click();
                    document.getElementById("close").click();
                    button.click();
                }"""
            )
            dialog = p.get_by_role("dialog", name="New function")
            expect(dialog.get_by_role("button", name="Review function")).to_be_enabled()
            expect(dialog.locator(".signature-preview pre")).to_contain_text(
                "def calculate_shipping"
            )
        self.assertEqual(list(self.project.iterdir()), [])

    def test_typed_pair_survives_a_fresh_browser_and_editor(self):
        with self.launch() as p:
            p.locator("#empty").get_by_role("button", name="New function").press(
                "Enter"
            )
            dialog = p.get_by_role("dialog")
            dialog.get_by_label("Function name").fill("estimate_parcel")
            first = dialog.get_by_role("group", name="Input 1")
            first.get_by_label("Input name").fill("parcel_count")
            first.get_by_label("Python type").select_option("int")
            dialog.get_by_label("Create a page for this function").press("Space")
            dialog.get_by_label("Page heading").fill("Parcel quote")
            proposed = p.frame_locator('iframe[title="Proposed page preview"]')
            expect(proposed.locator("h1")).to_have_text("Parcel quote")
            expect(proposed.locator("body")).to_contain_text("Parcel Count")
            dialog.get_by_role("button", name="Review function and page").press("Enter")
            expect(dialog.locator(".proposed-file h3")).to_have_text(
                ["actions.py", "app.py"]
            )
            expect(dialog.locator(".proposed-file pre").first).to_contain_text(
                "parcel_count: int,"
            )
            expect(dialog.locator(".ack input")).to_be_focused()
            save = dialog.get_by_role("button", name="Save function and page")
            expect(save).to_be_disabled()
            self.assertEqual(list(self.project.iterdir()), [])
            p.keyboard.press("Space")
            save.press("Enter")
            expect(p.locator("#function")).to_have_text("home")
            expect(p.locator("#problem")).to_contain_text("placeholder")
            expect(p.locator("#run")).to_be_enabled()
            expect(p.locator("#new")).to_be_visible()
            saved = {f.name: f.read_bytes() for f in self.project.iterdir()}
            self.assertEqual(set(saved), {"actions.py", "app.py"})
            self.assertIn(b"raise NotImplementedError", saved["actions.py"])
            self.assertIn(b"from actions import estimate_parcel", saved["app.py"])
        with self.launch() as p:
            choose = p.get_by_role("dialog", name="Choose a function or page")
            expect(choose.get_by_role("searchbox")).to_be_focused()
            choose.get_by_role("button", name="home").press("Enter")
            preview = p.frame_locator("#preview")
            expect(preview.locator("h1")).to_have_text("Parcel quote")
            expect(preview.locator("body")).to_contain_text("Parcel Count")
            p.locator("#run").press("Enter")
            review = p.get_by_role("dialog", name="Run trusted Python?")
            expect(review).to_contain_text("actions.py")
            expect(review).to_contain_text("raise NotImplementedError")
            review.get_by_role("button", name="Cancel").click()
            p.locator("#project").press("Enter")
            choose.get_by_role("button", name="estimate_parcel").press("Enter")
            expect(p.locator("#prop-label")).to_have_value("Parcel Count")
            expect(preview.get_by_role("button")).to_be_disabled()
        self.assertEqual(
            {f.name: f.read_bytes() for f in self.project.iterdir()}, saved
        )


if __name__ == "__main__":
    unittest.main()
