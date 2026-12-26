"""Change two independent uses in the printed walkthrough, then check the live site."""

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, RUNTIME, SUFFIX, server


class Studio(unittest.TestCase):
    def test_restore_schedule_from_the_palette(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = (
            Path(__file__).resolve().parents[1] / "examples/studio/app.py"
        ).read_bytes()
        line = b'        schedule(title="When the presses are in use"),\n'
        app = root / "app.py"
        before = source.replace(line, b"")
        self.assertNotEqual(before, source)
        app.write_bytes(before)
        pw = self.enterContext(sync_playwright())
        browser = getattr(pw, os.getenv("GUIBUILDER_BROWSER", "chromium")).launch()
        self.addCleanup(browser.close)
        with (
            server(
                root, HUG, "design", "app.py", "--no-open", python=sys.executable
            ) as url,
            browser.new_page() as p,
        ):
            p.set_default_timeout(5000)
            p.goto(url.geturl())
            panel = p.get_by_role("dialog")
            panel.get_by_role("button", name=re.compile(r"^studio\b")).press("Enter")
            p.locator('#tree [data-key="0"]').press("Enter")
            p.get_by_role("button", name="Add section · schedule").press("Enter")
            panel.get_by_label("title · Heading").fill("Press hours")
            panel.get_by_role("button", name="Review insertion").press("Enter")
            expect(panel.locator("pre")).to_contain_text(
                'schedule(title="Press hours")'
            )
            self.assertEqual(app.read_bytes(), before)
            panel.get_by_role("checkbox").check()
            panel.get_by_role("button", name="Save page change").press("Enter")
            expect(panel).to_be_hidden()
            expect(
                p.frame_locator("#preview").get_by_text("Press hours", exact=True)
            ).to_be_visible()
            self.assertEqual(
                app.read_bytes().count(b'schedule(title="Press hours")'), 1
            )
            self.assertIn(b'schedule(title="This week at the press")', app.read_bytes())

    def test_each_page_keeps_its_own_words(self):
        kit = os.getenv("HUG_DESIGNER_WALKTHROUGH")
        if kit:
            python = Path(kit) / ".venv/bin/python"
            hug = python.with_name("hug")
            example = Path(kit) / "studio/app.py"
        else:
            python = sys.executable
            hug = HUG
            example = Path(__file__).resolve().parents[1] / "examples/studio/app.py"
        project = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = project / "app.py"
        expected = example.read_bytes()
        app.write_bytes(expected)
        pw = self.enterContext(sync_playwright())
        browser = getattr(pw, os.environ.get("GUIBUILDER_BROWSER", "chromium")).launch()
        self.addCleanup(browser.close)
        for name, old, new in [
            ("welcome", "This week at the press", "Upcoming classes"),
            (
                "studio",
                "Bring your own paper and check in at the blue door.",
                "Bring a sketchbook.",
            ),
        ]:
            with (
                server(
                    project, hug, "design", "app.py", "--no-open", python=python
                ) as url,
                browser.new_page() as page,
            ):
                page.set_default_timeout(5000)
                page.goto(url.geturl())
                dialog = page.get_by_role("dialog")
                dialog.get_by_role("button", name=re.compile(rf"^{name}\b")).press(
                    "Enter"
                )
                preview = page.frame_locator("#preview")
                expect(
                    preview.get_by_role("navigation").get_by_text(
                        "Workshops", exact=True
                    )
                ).to_be_visible()
                expect(preview.locator("body")).not_to_contain_text("Botanical posters")
                preview.get_by_text(old, exact=True).click()
                page.get_by_role("button", name="Edit this use").press("Enter")
                dialog.get_by_label("Text for this use").fill(new)
                dialog.get_by_role("button", name="Review this use").press("Enter")
                expect(dialog.locator("pre")).to_contain_text(new)
                self.assertEqual(app.read_bytes(), expected)
                dialog.get_by_role("checkbox").check()
                dialog.get_by_role("button", name="Save page change").press("Enter")
                expect(dialog).to_be_hidden()
                expected = expected.replace(old.encode(), new.encode())
                self.assertEqual(app.read_bytes(), expected)
        with (
            server(
                project,
                Path(RUNTIME).with_name("hug" + SUFFIX),
                "dev",
                "app.py",
                python=RUNTIME,
            ) as url,
            browser.new_page(viewport={"width": 320, "height": 800}) as p,
        ):
            p.goto(url.geturl())
            expect(p.get_by_text("Upcoming classes")).to_be_visible()
            expect(
                p.get_by_text("All materials are included.", exact=False)
            ).to_be_visible()
            p.get_by_role("link", name="Open studio").click()
            expect(p.get_by_text("When the presses are in use")).to_be_visible()
            expect(p.get_by_text("Bring a sketchbook.")).to_be_visible()
            p.get_by_label("Process").select_option(label="Screen")
            p.get_by_role("button", name="Apply").press("Enter")
            expect(p.locator("tbody tr")).to_have_count(1)
            expect(p.locator("tbody")).to_contain_text("Botanical posters")
            self.assertTrue(
                p.locator("html").evaluate("e=>e.scrollWidth <= e.clientWidth")
            )
            self.assertEqual(app.read_bytes(), expected)


if __name__ == "__main__":
    unittest.main()
