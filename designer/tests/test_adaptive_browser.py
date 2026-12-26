"""Adaptive browser starts use the installed static project projection only."""

import json
import os
import sys
import tomllib
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, NAME, Project, server

MARKER = b"""from pathlib import Path
Path(__file__).with_name("imported").touch()
"""
EXPRESS = b'''
def calculate_express(weight: float, international: bool = False):
    """Calculate the cost of express delivery."""
    Path(__file__).with_name("called").touch()
    return weight * 3
'''


class Adaptive(Project):
    @classmethod
    def setUpClass(cls):
        tools = sync_playwright().start()
        cls.addClassCleanup(tools.stop)
        cls.browser = getattr(
            tools, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        super().setUp()
        self.shipping = MARKER + self.original + EXPRESS
        self.source.write_bytes(self.shipping)

    def start(self, name=".", width=1280):
        url = self.enterContext(
            server(
                self.project,
                HUG,
                "design",
                "--web",
                name,
                "--no-open",
                python=sys.executable,
            )
        )
        p = self.enterContext(
            self.browser.new_page(viewport={"width": width, "height": 850})
        )
        p.set_default_timeout(5000)
        errors = []
        self.addCleanup(self.assertEqual, errors, [])
        p.on("pageerror", lambda exc: errors.append(str(exc)))
        self.requests = []

        def observe(request):
            if not request.url.startswith(f"http://{url.netloc}/"):
                errors.append("Non-local request")
            elif request.method == "POST":
                self.requests.append(json.loads(request.post_data))

        p.on("request", observe)
        p.goto(url.geturl())
        self.overview = p.locator("#overview")
        self.cards = self.overview.locator("article")
        self.back = p.get_by_role("button", name="Overview", exact=True)
        self.modal = p.get_by_role("dialog")
        self.page = p
        return p

    def preview(self, index):
        return self.cards.nth(index).frame_locator("iframe")

    def test_project_displays_both_forms_and_saves_only_the_selected_field(self):
        p = self.start()
        expect(self.overview).to_be_visible()
        expect(self.modal).not_to_be_visible()
        for i, title in enumerate(("Calculate Shipping", "Calculate Express")):
            expect(self.cards.nth(i).locator("iframe")).to_have_attribute(
                "sandbox", "allow-same-origin"
            )
            preview = self.preview(i)
            expect(preview.locator("h1")).to_have_text(title)
            expect(preview.locator("form, script, a")).to_have_count(0)
            expect(preview.locator("input[name=weight]")).to_have_attribute("inert", "")
            expect(preview.locator("button:disabled")).to_have_count(1)
        self.assertEqual(
            self.cards.first.bounding_box()["y"], self.cards.last.bounding_box()["y"]
        )
        self.assertEqual(
            {r["op"] for r in self.requests}, {"historyinfo", "project", "open"}
        )
        self.preview(1).get_by_role("button", name="Edit International").click()
        expect(p.locator("#function")).to_have_text("calculate_express")
        label = p.locator("#prop-label")
        expect(label).to_have_value("International")
        expect(label).to_be_focused()
        label.fill("Cross-border delivery")
        self.back.click()
        self.modal.get_by_role("button", name="Keep editing").press("Enter")
        expect(label).to_have_value("Cross-border delivery")
        self.back.press("Enter")
        self.modal.get_by_role("button", name="Review changes").press("Enter")
        expect(self.modal.locator("pre")).to_contain_text(
            "[calculate_express.fields.international]"
        )
        self.assertFalse(self.settings.exists())
        self.modal.get_by_role("button", name="Save changes").click()
        expect(p.locator("#status")).to_have_text("Saved")
        self.back.press("Enter")
        expect(self.cards.last.get_by_role("button", name="Edit form")).to_be_focused()
        expect(self.preview(1).locator(".check")).to_have_text("Cross-border delivery")
        expect(self.preview(0).locator(".check")).to_have_text("International")
        self.assertEqual(
            tomllib.loads(self.settings.read_text()),
            {
                "calculate_express": {
                    "fields": {"international": {"label": "Cross-border delivery"}}
                }
            },
        )
        self.assertEqual(self.source.read_bytes(), self.shipping)
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def test_file_narrow_stack_and_keyboard_selection(self):
        p = self.start("file.py", 320)
        expect(self.overview.locator("iframe")).to_have_count(2)
        second = self.preview(1).get_by_role("button", name="Edit Weight")
        expect(second).to_be_visible()
        top = self.cards.first.bounding_box()
        self.assertGreaterEqual(
            self.cards.last.bounding_box()["y"], top["y"] + top["height"]
        )
        self.assertTrue(
            p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        self.cards.first.get_by_role("button", name="Edit form").press("Enter")
        expect(p.locator("#function")).to_have_text(NAME)
        expect(p.locator('#tree [aria-current="true"]')).to_have_attribute(
            "data-key", "@form"
        )
        self.back.press("Enter")
        second.press("Space")
        expect(p.locator("#function")).to_have_text("calculate_express")
        expect(p.locator("#prop-label")).to_be_focused()
        self.back.press("Enter")
        self.preview(0).get_by_role("button", name="Edit submit button").press("Enter")
        expect(p.locator('#tree [aria-current="true"]')).to_have_attribute(
            "data-key", "@button"
        )
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_named_start_uses_only_the_named_function(self):
        p = self.start("file.py:calculate_express")
        expect(p.locator("#function")).to_have_text("calculate_express")
        expect(self.back).not_to_be_visible()
        expect(self.overview.locator("iframe")).to_have_count(0)
        p.locator("#project").click()
        expect(self.modal.locator(".target")).to_have_count(1)
        expect(self.modal).not_to_contain_text(NAME)

    def test_stale_selection_reopens_without_reusing_its_field(self):
        p = self.start()
        item = self.preview(0).get_by_role("button", name="Edit Weight")
        expect(item).to_be_visible()
        self.source.write_bytes(self.shipping.replace(b"weight", b"mass"))
        item.press("Enter")
        expect(p.locator("#problem")).to_contain_text("form changed")
        expect(p.locator('#tree [aria-current="true"]')).to_have_attribute(
            "data-key", "@form"
        )
        expect(p.locator("#tree")).to_contain_text("Mass")
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_refresh_removes_one_form_and_pending_recovery_precedes_overview(self):
        stage = self.project / (".guibuilder-" + "a" * 32 + ".tmp")
        stage.write_bytes(b"private-marker")
        p = self.start()
        expect(self.modal.locator(".recovery")).to_be_visible()
        expect(self.modal).not_to_contain_text("private-marker")
        expect(self.overview).to_be_hidden()
        stage.unlink()
        refresh = self.modal.get_by_role("button", name="Refresh list")
        refresh.click()
        expect(self.modal.locator(".recovery")).to_be_hidden()
        self.modal.locator(".target").first.press("Enter")
        expect(p.locator("#function")).to_have_text(NAME)
        self.back.press("Enter")
        expect(self.overview.locator("iframe")).to_have_count(2)
        self.source.write_bytes(MARKER + self.original)
        p.locator("#project").press("Enter")
        refresh.press("Enter")
        expect(self.modal.locator(".target")).to_have_count(1)
        self.modal.locator(".target").press("Enter")
        expect(p.locator("#function")).to_have_text(NAME)
        expect(self.overview.locator("iframe")).to_have_count(0)
        expect(self.back).to_be_hidden()
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_large_project_search_paths_keyboard_and_one_preview(self):
        folder = self.project / "dispatch" / "local"
        folder.mkdir(parents=True)
        for module in range(12):
            (folder / f"service_{module:02}.py").write_bytes(
                MARKER
                + "".join(
                    f"def estimate_{i}(value: int): return {module} + value\n"
                    for i in range(10)
                ).encode()
            )
        special = folder / "priority.py"
        special.write_bytes(
            MARKER
            + b'def quote(route_distance: float):\n    """Overnight courier fare."""\n    return route_distance*3\n'
            + b'def _secret(): return "PRIVATE_VALUE"\n'
        )
        p = self.start()
        tree = self.overview.locator(".overview-tree")
        search = self.overview.get_by_role("searchbox")
        expect(self.overview.locator("iframe")).to_have_count(1)
        expect(self.overview.get_by_role("status")).to_have_text("123 functions")
        self.assertEqual([r["op"] for r in self.requests].count("open"), 1)
        for text, count in (
            ("secret", 0),
            ("service_11.py", 10),
            ("estimate_9", 12),
            ("route_distance: float", 1),
            ("COURIER FARE", 1),
        ):
            search.fill(text)
            expect(tree.locator("button")).to_have_count(count)
        self.assertEqual([r["op"] for r in self.requests].count("open"), 1)
        search.press("ArrowDown")
        folder_item = tree.locator("summary", has_text="dispatch")
        expect(folder_item).to_be_focused()
        folder_item.press("ArrowLeft")
        expect(tree.get_by_role("button", name="quote")).not_to_be_visible()
        for _ in range(4):
            p.keyboard.press("ArrowRight")
        expect(tree.get_by_role("button", name="quote")).to_be_focused()
        p.keyboard.press("Enter")
        path = self.overview.get_by_role("navigation", name="Function path")
        expect(path.locator("button")).to_have_text(
            ["dispatch", "local", "priority.py"]
        )
        expect(self.preview(0).locator("h1")).to_have_text("Quote")
        path.get_by_role("button", name="local").press("Enter")
        expect(tree.locator("summary", has_text="local")).to_be_focused()
        search.fill("service_11.py")
        tree.get_by_role("button", name="estimate_9", exact=True).press("Enter")
        expect(self.preview(0).locator("h1")).to_have_text("Estimate 9")
        expect(self.overview.locator("iframe")).to_have_count(1)
        self.preview(0).get_by_role("button", name="Edit Value").click()
        expect(p.locator("#function")).to_have_text("estimate_9")
        expect(p.locator("#file")).to_contain_text("service_11.py")
        self.back.press("Enter")
        expect(search).to_have_value("service_11.py")
        expect(
            tree.get_by_role("button", name="estimate_9", exact=True)
        ).to_be_focused()
        p.set_viewport_size({"width": 320, "height": 620})
        search.fill("priority.py")
        search.press("Enter")
        expect(self.cards.get_by_role("button", name="Edit form quote")).to_be_focused()
        self.assertTrue(
            p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        self.assertFalse(list(self.project.rglob("imported")))
        self.assertFalse(list(self.project.rglob("*.toml")))

    def test_excluded_functions_are_identified_and_never_auto_opened(self):
        self.source.write_bytes(
            self.shipping
            + b'\ndef protected(weight: float, _owner: str="PRIVATE_VALUE"): return weight\n'
        )
        p = self.start()
        excluded = self.cards.filter(has_text="protected")
        expect(excluded.get_by_role("button", name="Open protected")).to_be_visible()
        expect(excluded.locator("iframe")).to_have_count(0)
        expect(p.locator("body")).not_to_contain_text("PRIVATE_VALUE")
        expect(self.overview.locator("iframe")).to_have_count(2)
        self.assertEqual([r["op"] for r in self.requests].count("open"), 2)
        self.assertEqual(list(self.project.iterdir()), [self.source])


if __name__ == "__main__":
    unittest.main()
