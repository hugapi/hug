"""Review interrupted saves with the keyboard and preserve work across a rescan."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_recovery_runtime import PRIVATE, STAGE
from test_runtime import HUG, TRIPWIRE, Project, server

GROUP = ".guibuilder-" + "a" * 32 + ".recovery"


class RecoveryGuide(Project):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def start(self):
        url = self.enterContext(
            server(self.project, HUG, "design", ".", "--no-open", python=sys.executable)
        )
        self.page = p = self.browser.new_page()
        self.addCleanup(p.close)
        p.set_default_timeout(5000)
        self.modal = p.get_by_role("dialog")
        self.steps = self.modal.locator(".recovery summary")
        self.refresh = self.modal.get_by_role("button", name="Refresh list")
        self.search = self.modal.get_by_role("searchbox")
        self.notice = p.locator("#save-recovery")
        p.goto(url.geturl())
        return p

    def test_picker_names_both_kinds_and_updates_without_losing_search(self):
        self.source.write_bytes(TRIPWIRE)
        (self.project / "second.py").write_text("def orders(): return []\n")
        folder = self.project / "Local dispatch" / GROUP
        folder.mkdir(parents=True)
        record = folder / "review.json"
        record.write_bytes(PRIVATE)
        stage = self.project / STAGE
        stage.write_bytes(PRIVATE)
        backup = Path(self.enterContext(tempfile.TemporaryDirectory()))
        p = self.start()
        expect(self.search).to_be_focused()
        expect(self.search).to_have_accessible_description(
            "New saves and runs are blocked. Wait for any active save to finish."
        )
        expect(self.modal).to_contain_text("2 saves need review")
        self.search.fill("orders")
        p.keyboard.press("Tab")
        expect(self.refresh).to_be_focused()
        p.keyboard.press("Tab")
        expect(self.steps).to_be_focused()
        p.keyboard.press("Enter")
        files = self.modal.locator(".recovery pre")
        expect(files).to_have_text([str(folder.relative_to(self.project)), STAGE])
        expect(self.modal).to_contain_text("Never run recovery files")
        expect(self.modal).to_contain_text(".hug.toml")
        expect(self.modal).not_to_contain_text("private-canary")
        axe = os.environ.get("HUG_AXE_JS")
        if axe:
            p.evaluate(Path(axe).read_text(encoding="utf-8"))
        for width in [1280, 600, 320]:
            p.set_viewport_size({"width": width, "height": 650})
            self.assertTrue(self.modal.evaluate("e => e.scrollWidth <= e.clientWidth"))
            self.assertTrue(
                files.evaluate_all(
                    "nodes => nodes.every(e => e.scrollWidth <= e.clientWidth)"
                )
            )
            if axe:
                self.assertEqual(
                    p.evaluate(
                        "async()=> (await axe.run()).violations.map(v=>[v.id,v.nodes.map(n=>n.target)])"
                    ),
                    [],
                )
        stage.rename(backup / STAGE)
        self.refresh.press("Enter")
        expect(files).to_have_text([str(folder.relative_to(self.project))])
        expect(files.first).to_be_visible()
        expect(self.search).to_have_value("orders")
        expect(self.modal).not_to_contain_text("Temporary files")
        folder.rename(backup / GROUP)
        self.refresh.press("Enter")
        expect(self.modal.get_by_role("status")).to_contain_text(
            "No pending saves found"
        )
        expect(self.notice).to_have_count(0)
        expect(self.search).to_have_value("orders")
        expect(self.search).to_be_focused()
        self.assertEqual((backup / STAGE).read_bytes(), PRIVATE)
        self.assertEqual((backup / GROUP / record.name).read_bytes(), PRIVATE)
        self.assertEqual(self.source.read_bytes(), TRIPWIRE)
        self.assertFalse((self.project / "imported").exists())

    def test_failed_save_keeps_draft_through_inspection_and_explicit_retry(self):
        self.source.write_bytes(TRIPWIRE)
        stage = self.project / STAGE
        backup = Path(self.enterContext(tempfile.TemporaryDirectory())) / STAGE
        p = self.start()
        label = p.locator("#prop-label")
        label.fill("Parcel weight")
        p.keyboard.press("Control+s")
        confirm = self.modal.get_by_role("button", name="Save changes")
        expect(confirm).to_be_enabled()
        stage.write_bytes(PRIVATE)
        confirm.press("Enter")
        expect(self.modal.get_by_role("alert")).to_contain_text(
            "Review interrupted saves"
        )
        p.keyboard.press("Escape")
        p.locator("#project").press("Enter")
        self.refresh.press("Enter")
        expect(self.steps).to_be_visible()
        p.keyboard.press("Escape")
        self.notice.get_by_role("button", name="Review recovery steps").press("Enter")
        expect(self.steps).to_be_focused()
        expect(self.modal.locator(".recovery pre")).to_be_visible()
        expect(self.modal).not_to_contain_text("private-canary")
        self.assertFalse(self.settings.exists())
        stage.rename(backup)
        self.refresh.press("Enter")
        expect(self.steps).to_have_count(0)
        p.keyboard.press("Escape")
        expect(label).to_have_value("Parcel weight")
        self.assertFalse(self.settings.exists())
        p.keyboard.press("Control+s")
        expect(self.modal.locator("pre")).to_contain_text("Parcel weight")
        confirm.press("Enter")
        expect(p.locator("#status")).to_have_text("Saved")
        self.assertIn("Parcel weight", self.settings.read_text())
        self.assertEqual(backup.read_bytes(), PRIVATE)
        self.assertEqual(self.source.read_bytes(), TRIPWIRE)

    def test_empty_project_uses_literal_directory_names_and_runs_nothing(self):
        self.source.unlink()
        name = "old workspace" if os.name == "nt" else "old\n\u202e<b>"
        folder = self.project / name / GROUP
        folder.mkdir(parents=True)
        record = folder / "review.json"
        record.write_bytes(PRIVATE)
        self.start()
        self.notice.get_by_role("button", name="Review recovery steps").press("Enter")
        expect(self.modal.locator(".recovery pre")).to_be_visible()
        expect(self.modal.locator(".recovery b")).to_have_count(0)
        if os.name != "nt":
            expect(self.modal.locator(".recovery pre")).to_contain_text(
                r"old\u000a\u202e<b>"
            )
        self.assertEqual(record.read_bytes(), PRIVATE)
        self.assertEqual(list(self.project.iterdir()), [self.project / name])


if __name__ == "__main__":
    unittest.main()
