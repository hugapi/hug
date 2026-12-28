"""Read a disposable HOPE report offline, including a lost baseline pass."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from hug._browser_fixture import launch_browser

ROOT = Path(__file__).resolve().parents[1]


class Dashboard(unittest.TestCase):
    def test_numbers_gaps_and_regressions(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        data = folder / "tools/hope"
        data.mkdir(parents=True)
        script = data.parent / "hope_status.py"
        shutil.copy(ROOT / "tools/hope_status.py", script)
        proposal = {
            "type": "Informational",
            "status": "Accepted",
            "revision": "a" * 40,
            "sha256": "b" * 64,
            "path": "fixture.md",
            "sections": ["Mapped", "Review next"],
        }
        (data / "inventory.json").write_text(
            json.dumps(
                {
                    "317": dict(proposal, title="Projection"),
                    "328": dict(proposal, title="Libraries"),
                }
            )
        )
        rows = [
            {
                "id": f"{number}-fixture",
                "hope": number,
                "section": "Mapped",
                "description": "Review example 328",
                "gap": "",
                "area": "Tooling",
                "suite": "review",
                "state": "Partial",
                "tests": [],
                "source": [],
            }
            for number in ("317", "328")
        ]
        (data / "requirements.json").write_text(json.dumps(rows))
        before = folder / "baseline.json"
        before.write_text(
            json.dumps({"requirements": [dict(rows[0], state="Verified"), rows[1]]})
        )
        report = folder / "report.html"
        result = subprocess.run(
            [
                sys.executable,
                "-IB",
                str(script),
                "--baseline",
                str(before),
                "--html",
                str(report),
            ],
            capture_output=True,
            check=False,
            text=True,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        with sync_playwright() as playwright, launch_browser(playwright) as browser:
            page = browser.new_page(
                offline=True, viewport={"width": 320, "height": 740}
            )
            page.goto(report.as_uri())
            search = page.get_by_role("searchbox")
            view = page.get_by_role("combobox", name="View", exact=True)
            checks = page.locator(".check:visible")
            search.fill("328")
            expect(checks).to_have_count(1)
            expect(checks).to_contain_text("328-fixture")
            view.select_option(label="Unmapped headings")
            expect(page.locator("header li:visible")).to_have_text("Review next")
            expect(checks).to_have_count(0)
            view.select_option(label="Regressions")
            expect(page.locator("#empty")).to_be_visible()
            search.fill("")
            expect(checks).to_have_count(1)
            expect(checks).to_contain_text("317-fixture")
            checks.locator("summary").press("Enter")
            expect(checks.locator("details")).to_have_attribute("open", "")
            command = checks.get_by_label("Inspection command").input_value()
            self.assertIn("--requirement 317-fixture", command)
            self.assertIn("--baseline", command)
            self.assertNotIn("--verify", command)
            self.assertTrue(
                page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
            page.get_by_role("button", name="Clear").press("Enter")
            expect(search).to_be_focused()
            expect(checks).to_have_count(2)
