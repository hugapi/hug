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
            {r["op"] for r in self.requests},
            {"project_tree", "historyinfo", "project", "open"},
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
        expect(p.locator("#project-layout")).to_be_hidden()
        expect(p.locator("#overview-scope")).to_be_hidden()
        expect(p.locator("#scope-origin")).to_be_visible()
        expect(p.locator("#scope-origin")).to_have_text(
            "Grid. These tools have short forms."
        )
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

    def test_layout_explanation_uses_only_saved_projection(self):
        self.source.write_bytes(
            self.shipping.replace(
                b"Calculate the cost of express delivery.", b"Detailed guidance. " * 30
            )
        )
        p = self.start("file.py")
        reason = p.locator("#scope-origin")
        expect(p.locator("#overview-list.stack")).to_be_visible()
        expect(reason).to_have_text(
            "Stack. A longer form or description needs more room."
        )

        def legacy(route):
            if route.request.post_data_json["op"] != "project":
                return route.continue_()
            response = route.fetch()
            payload = response.json()
            payload["adaptive"]["origins"].pop("layout_reason")
            route.fulfill(response=response, json=payload)

        p.route("**/api", legacy)
        p.reload()
        expect(self.cards).to_have_count(2)
        expect(reason).to_be_hidden()
        expect(reason).to_be_empty()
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
        jump = self.overview.get_by_role("button", name="Go to selected form")
        expect(jump).to_have_css("clip-path", "inset(50%)")
        jump.focus()
        expect(jump).to_have_css("clip-path", "none")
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

    def test_layout_order_review_undo_redo_and_reset(self):
        p = self.start()
        settings = self.project / "hug.layout.toml"
        arrange = p.get_by_role("button", name="Project layout")
        arrange.press("Enter")
        self.modal.get_by_label("Layout", exact=True).select_option("stack")
        self.modal.get_by_role("button", name="Move down").press("Enter")
        review = self.modal.get_by_role("button", name="Review layout")
        review.press("Enter")
        changes = self.modal.get_by_role("region", name="Proposed changes")
        expect(changes).to_contain_text("hug.layout.toml")
        expect(self.modal).to_contain_text("Set by hug.layout.toml to stack.")
        expect(p.locator("#scope-origin")).to_contain_text(
            "Grid. These tools have short forms."
        )
        expect(self.modal.locator(".layout-sample li").first).to_contain_text(
            "calculate_express"
        )
        self.assertFalse(settings.exists())
        self.modal.get_by_role("button", name="Back to layout").press("Enter")
        expect(self.modal.get_by_label("Layout", exact=True)).to_have_value("stack")
        review.press("Enter")
        save = self.modal.get_by_role("button", name="Save layout")
        save.press("Enter")
        expect(self.modal).to_be_hidden()
        expect(p.locator("#overview-list.stack")).to_be_visible()
        expect(self.cards.first.locator("h3")).to_contain_text("calculate_express")
        saved = settings.read_bytes()
        self.assertEqual(
            tomllib.loads(saved.decode())["project"],
            {
                "layout": "stack",
                "order": ["file.py:calculate_express", "file.py:calculate_shipping"],
            },
        )
        for label in ("Undo layout", "Redo layout"):
            p.locator("#layout-history").press("Enter")
            expect(changes).to_contain_text("hug.layout.toml")
            self.assertEqual(settings.exists(), label == "Undo layout")
            self.modal.get_by_role("button", name=label, exact=True).press("Enter")
            expect(self.modal).to_be_hidden()
            self.assertEqual(settings.exists(), label == "Redo layout")
        self.assertEqual(settings.read_bytes(), saved)
        p.reload()
        expect(self.cards.first.locator("h3")).to_contain_text("calculate_express")
        arrange.click()
        self.modal.get_by_role("button", name="Reset layout and order").click()
        expect(changes).to_contain_text("auto")
        self.assertEqual(settings.read_bytes(), saved)
        save.click()
        expect(p.locator("#overview-list.grid")).to_be_visible()
        expect(self.cards.first.locator("h3")).to_contain_text(NAME)
        self.assertEqual(self.source.read_bytes(), self.shipping)
        self.assertCountEqual(self.project.iterdir(), [self.source, settings])

    def test_stale_layout_review_refuses_external_changes(self):
        p = self.start()
        settings = self.project / "hug.layout.toml"
        p.locator("#project-layout").click()
        self.modal.get_by_label("Layout", exact=True).select_option("sidebar")
        self.modal.get_by_role("button", name="Review layout").click()
        save = self.modal.get_by_role("button", name="Save layout")
        expect(save).to_be_visible()
        settings.write_bytes(b"# external note\n")
        save.click()
        expect(self.modal.get_by_role("alert")).to_be_visible()
        expect(save).to_be_disabled()
        self.assertEqual(settings.read_bytes(), b"# external note\n")
        self.assertEqual(self.source.read_bytes(), self.shipping)

    def test_invalid_order_warns_without_disclosing_or_rewriting_it(self):
        settings = self.project / "hug.layout.toml"
        original = (
            b'[project]\nlayout="stack"\norder=["unavailable.py:PRIVATE_CANARY"]\n'
        )
        settings.write_bytes(original)
        p = self.start()
        warning = p.locator("#overview-warning")
        expect(warning).to_be_visible()
        expect(warning).to_contain_text("hug.layout.toml")
        expect(warning).not_to_contain_text("PRIVATE_CANARY")
        expect(self.overview.locator("iframe")).to_have_count(2)
        self.assertEqual(self.source.read_bytes(), self.shipping)
        self.assertEqual(settings.read_bytes(), original)
        self.assertCountEqual(self.project.iterdir(), [self.source, settings])

    def test_manual_grid_keeps_far_forms_keyboard_reachable_without_opening_all(self):
        source = MARKER + b"".join(
            f"def estimate_{n:03}(cost: int): return cost * {n}\n".encode()
            for n in range(60)
        )
        self.source.write_bytes(source)
        settings = self.project / "hug.layout.toml"
        original = b'[project]\nlayout = "grid"\n'
        settings.write_bytes(original)
        p = self.start()
        expect(self.cards).to_have_count(60)
        expect(self.preview(0).locator("h1")).to_be_visible()
        self.assertLess([r["op"] for r in self.requests].count("open"), 15)
        self.cards.last.get_by_role("button", name="Edit form estimate_059").focus()
        expect(self.preview(59).locator("h1")).to_be_visible()
        expect(self.cards.first.locator("iframe")).to_have_count(0)
        self.assertLess(self.overview.locator("iframe").count(), 15)
        edit = self.preview(59).get_by_role("button", name="Edit Cost")
        edit.focus()
        p.keyboard.down("Space")
        try:
            # Simulate a distant scroll or adjacent previews changing height
            # between press and release. Keep this control alive and focused.
            p.locator("main").evaluate("main => main.scrollTop = 0")
            expect(self.preview(0).locator("h1")).to_be_visible()
            expect(edit).to_be_focused()
        finally:
            p.keyboard.up("Space")
        expect(p.locator("#function")).to_have_text("estimate_059")
        expect(p.locator("#prop-label")).to_be_focused()
        self.assertEqual(settings.read_bytes(), original)
        self.assertEqual(self.source.read_bytes(), source)
        self.assertCountEqual(self.project.iterdir(), [self.source, settings])

    def scoped_project(self):
        package = self.project / "dispatch"
        package.mkdir()
        rates = package / "rates.py"
        rates.write_bytes(self.shipping)
        single = package / "eta.py"
        single.write_bytes(MARKER + b"def arrival(days: int): return days+2\n")
        return package

    def test_package_module_and_single_function_navigation_by_keyboard(self):
        self.scoped_project()
        p = self.start(width=320)
        picker = p.get_by_role("combobox", name="Show project, package or module")
        expect(picker).to_have_value("project")
        expect(picker.locator("option").first).to_have_text("Whole project (5)")
        reason = p.locator("#scope-origin")
        expect(reason).to_contain_text("Sidebar. Search across 5 tools.")
        expect(self.overview.locator("iframe")).to_have_count(1)
        picker.select_option("dispatch")
        expect(picker).to_have_value("dispatch")
        expect(reason).to_contain_text("Grid. These tools have short forms.")
        expect(self.cards).to_have_count(3)
        expect(p.locator("#project-layout")).to_have_text("Package layout")
        picker.select_option("dispatch/eta.py")
        expect(picker).to_have_value("dispatch/eta.py")
        expect(reason).to_contain_text("One tool opens as a single form.")
        expect(self.cards).to_have_count(1)
        expect(self.preview(0).locator("h1")).to_have_text("Arrival")
        expect(p.locator("#project-layout")).to_be_hidden()
        self.preview(0).get_by_role("button", name="Edit Days").press("Enter")
        expect(p.locator("#function")).to_have_text("arrival")
        self.back.press("Enter")
        expect(picker).to_have_value("dispatch/eta.py")
        expect(p.locator("#project-layout")).to_be_hidden()
        self.assertTrue(
            p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        p.get_by_role("button", name="Back to project").press("Enter")
        expect(picker).to_be_focused()
        expect(picker).to_have_value("project")
        expect(self.overview.get_by_role("status")).to_have_text("5 functions")
        self.assertFalse(list(self.project.rglob("imported")))
        self.assertFalse(list(self.project.rglob("*.toml")))

    def test_layout_inherits_and_resets_only_selected_scope(self):
        folder = self.scoped_project()
        settings = self.project / "hug.layout.toml"
        baseline = b'# Keep this note\n[project]\nlayout = "grid"\norder = ["dispatch/rates.py:calculate_express"]\n'
        settings.write_bytes(baseline)
        p = self.start()
        select = p.locator("#overview-scope")
        source = p.locator("#scope-origin")
        choose = p.locator("#project-layout")
        layout = self.modal.get_by_label("Layout", exact=True)
        review = self.modal.get_by_role("button", name="Review layout")
        save = self.modal.get_by_role("button", name="Save layout")
        changes = self.modal.get_by_role("region", name="Proposed changes")
        select.select_option("dispatch")
        expect(source).to_contain_text("Set by hug.layout.toml to grid.")
        expect(source).to_contain_text("Grid from project")
        expect(source).to_contain_text("Order from project")
        choose.click()
        expect(layout).to_have_value("inherit")
        layout.select_option("stack")
        review.press("Enter")
        expect(changes).to_contain_text('[packages."dispatch"]')
        self.assertEqual(settings.read_bytes(), baseline)
        save.click()
        expect(self.modal).to_be_hidden()
        expect(select).to_have_value("dispatch")
        expect(p.locator("#overview-list.stack")).to_be_visible()
        select.select_option("dispatch/rates.py")
        expect(select).to_have_value("dispatch/rates.py")
        expect(source).to_contain_text("Stack from dispatch")
        expect(self.cards.first.locator("h3")).to_contain_text("calculate_express")
        choose.click()
        expect(self.modal).to_contain_text("dispatch/rates.py")
        expect(layout).to_have_value("inherit")
        layout.select_option("auto")
        self.modal.get_by_role("button", name="Move down").click()
        review.click()
        expect(changes).to_contain_text('[modules."dispatch/rates.py"]')
        expect(self.modal.locator(".layout-sample li").first).to_contain_text(NAME)
        before = settings.read_bytes()
        p.keyboard.press("Escape")
        expect(self.modal).to_be_hidden()
        self.assertEqual(before, settings.read_bytes())
        choose.click()
        layout.select_option("auto")
        self.modal.get_by_role("button", name="Move down").click()
        review.click()
        save.click()
        expect(self.modal).to_be_hidden()
        expect(select).to_have_value("dispatch/rates.py")
        expect(self.cards.first.locator("h3")).to_contain_text(NAME)
        expect(source).to_contain_text("Grid set here")
        local = tomllib.loads(settings.read_text())["modules"]["dispatch/rates.py"]
        self.assertEqual(
            local,
            {
                "layout": "auto",
                "order": [
                    "dispatch/rates.py:calculate_shipping",
                    "dispatch/rates.py:calculate_express",
                ],
            },
        )
        choose.click()
        self.modal.get_by_role("button", name="Reset layout and order").click()
        expect(self.modal).to_contain_text("Stack from dispatch")
        expect(self.modal.locator(".layout-sample li").first).to_contain_text(
            "calculate_express"
        )
        save.click()
        expect(self.modal).to_be_hidden()
        expect(select).to_have_value("dispatch/rates.py")
        expect(source).to_contain_text("Stack from dispatch")
        expect(self.cards.first.locator("h3")).to_contain_text("calculate_express")
        self.assertTrue(settings.read_bytes().startswith(baseline))
        parsed = tomllib.loads(settings.read_text())
        self.assertEqual(parsed["packages"], {"dispatch": {"layout": "stack"}})
        self.assertEqual(parsed["modules"], {"dispatch/rates.py": {"order": []}})
        self.assertEqual((folder / "rates.py").read_bytes(), self.shipping)
        self.assertFalse(list(self.project.rglob("imported")))
        self.assertEqual(list(self.project.rglob("*.toml")), [settings])

    def test_module_groups_visibility_and_review_are_one_transaction(self):
        source = self.shipping + (
            b"\ndef calculate_tax(value: int): return value + 2\n"
            b"def calculate_postage(size: int): return size + 1\n"
        )
        self.source.write_bytes(source)
        settings = self.project / "hug.layout.toml"
        p = self.start(width=360)
        scope = p.locator("#overview-scope")
        arrange = p.locator("#project-layout")
        dialog = self.modal
        form = dialog.get_by_label("Form order")
        group = dialog.get_by_label("Group label")
        shown = dialog.get_by_role("checkbox", name="Show in this module")
        review = dialog.get_by_role("button", name="Review layout")
        save = dialog.get_by_role("button", name="Save layout")
        arrange.press("Enter")
        expect(group).to_have_count(0)
        p.keyboard.press("Escape")
        scope.select_option("file.py")
        expect(arrange).to_have_text("Module layout")
        arrange.press("Enter")
        dialog.get_by_label("Layout", exact=True).select_option("stack")
        group.fill("Delivery & tracking")
        form.press("ArrowDown")
        expect(group).to_have_value("")
        form.press("ArrowDown")
        group.fill("Finance")
        shown.press("Space")
        expect(shown).not_to_be_checked()
        form.press("Alt+ArrowDown")
        expect(group).to_have_value("Finance")
        expect(shown).not_to_be_checked()
        form.press("ArrowUp")
        group.fill("Delivery & tracking")
        review.press("Enter")
        expect(dialog.get_by_role("list", name="Hidden forms")).to_contain_text(
            "calculate_tax"
        )
        expect(dialog.locator(".layout-sample li")).to_have_text(
            [
                f"Delivery & tracking · {NAME} · file.py",
                "Delivery & tracking · calculate_postage · file.py",
                "Other tools · calculate_express · file.py",
            ]
        )
        expect(dialog.get_by_role("region", name="Proposed changes")).to_contain_text(
            "hug.layout.toml"
        )
        self.assertFalse(settings.exists())
        dialog.get_by_role("button", name="Back to layout").press("Enter")
        expect(group).to_have_value("Delivery & tracking")
        expect(form.locator("option").last).to_contain_text("Hidden")
        review.press("Enter")
        save.press("Enter")
        expect(dialog).to_be_hidden()
        expect(scope).to_have_value("file.py")
        expect(p.locator("#overview-list.stack .overview-group")).to_have_text(
            ["Delivery & tracking", "Other tools"]
        )
        expect(self.cards.locator("h3 code")).to_have_text(
            [NAME, "calculate_postage", "calculate_express"]
        )
        expect(self.overview.locator(".overview-hidden")).to_contain_text(
            "1 form hidden"
        )
        saved = settings.read_bytes()
        module = tomllib.loads(saved.decode())["modules"]["file.py"]
        self.assertEqual(module["layout"], "stack")
        self.assertEqual(module["hidden"], ["file.py:calculate_tax"])
        self.assertEqual(module["groups"]["file.py:calculate_tax"], "Finance")
        self.assertEqual(module["order"][-1], "file.py:calculate_tax")
        changes = [r for r in self.requests if r["op"] == "adaptive_layout"]
        self.assertEqual(changes[-1], {**changes[-2], "digest": changes[-1]["digest"]})
        self.assertEqual(
            changes[-1]["organization"],
            {"hidden": module["hidden"], "groups": module["groups"]},
        )
        for action in ("Undo layout", "Redo layout"):
            p.locator("#layout-history").click()
            dialog.get_by_role("button", name=action, exact=True).click()
            expect(dialog).to_be_hidden()
            expect(self.cards).to_have_count(4 if action == "Undo layout" else 3)
        self.assertEqual(settings.read_bytes(), saved)
        arrange.click()
        form.select_option(index=3)
        expect(group).to_have_value("Finance")
        expect(shown).not_to_be_checked()
        dialog.get_by_role("button", name="Show all forms").press("Enter")
        expect(shown).to_be_focused()
        expect(shown).to_be_checked()
        review.press("Enter")
        expect(dialog.locator(".layout-sample")).to_contain_text(
            "Finance · calculate_tax"
        )
        save.press("Enter")
        expect(dialog).to_be_hidden()
        expect(self.cards).to_have_count(4)
        expect(self.overview.locator(".overview-hidden")).to_have_count(0)
        arrange.click()
        dialog.get_by_role("button", name="Reset module").click()
        save.click()
        expect(dialog).to_be_hidden()
        expect(self.overview.locator(".overview-group")).to_have_count(0)
        expect(self.cards.locator("h3 code")).to_have_text(
            [NAME, "calculate_express", "calculate_tax", "calculate_postage"]
        )
        self.assertEqual(self.source.read_bytes(), source)
        self.assertCountEqual(self.project.iterdir(), [settings, self.source])

    def test_hidden_module_tools_are_excluded_from_preview_and_run_review(self):
        settings = self.project / "hug.layout.toml"
        original = (
            b'[modules."file.py"]\nhidden = ["file.py:calculate_express"]\n'
            b'groups = {"file.py:calculate_shipping" = "Delivery"}\n'
        )
        settings.write_bytes(original)
        for path in ("file.py", "."):
            p = self.start(path)
            expect(p.locator("#overview-list.single")).to_be_visible()
            expect(self.cards.locator("h3 code")).to_have_text([NAME])
            expect(self.preview(0).locator("h1")).to_be_visible()
            self.assertEqual(
                [r["target"] for r in self.requests if r["op"] == "open"], [0]
            )
            if path == "file.py":
                expect(p.locator("#project-layout")).to_be_hidden()
            p.get_by_role("button", name="Run browser").click()
            expect(self.modal.get_by_role("listitem")).to_have_text([NAME])
            p.keyboard.press("Escape")
            expect(self.modal).to_be_hidden()
            self.assertEqual(settings.read_bytes(), original)
        p.locator("#overview-scope").select_option("file.py")
        p.get_by_role("button", name="Module layout").press("Enter")
        shown = self.modal.get_by_role("checkbox", name="Show in this module")
        expect(shown).to_be_checked()
        expect(shown).to_be_disabled()
        self.modal.get_by_label("Form order").press("ArrowDown")
        expect(shown).not_to_be_checked()
        expect(shown).to_be_enabled()
        shown.press("Space")
        p.keyboard.press("Escape")
        self.assertEqual(settings.read_bytes(), original)
        self.assertCountEqual(self.project.iterdir(), [settings, self.source])

    def test_module_sidebar_group_search_and_escaped_repeated_labels(self):
        settings = self.project / "hug.layout.toml"
        self.source.write_bytes(
            self.shipping + b"\ndef maximum(cap: int): return cap\n"
        )
        original = (
            b'[modules."file.py"]\nlayout="sidebar"\n'
            b'groups={"file.py:calculate_shipping"="Other tools",'
            b'"file.py:maximum"="<small>Caps</small>"}\n'
        )
        settings.write_bytes(original)
        p = self.start()
        tree = p.locator(".overview-tree")
        expect(tree.locator("summary")).to_have_text(
            ["file.py", "Other tools", "Other tools +", "<small>Caps</small>"]
        )
        expect(tree.locator("small")).to_have_count(0)
        search = self.overview.get_by_role("searchbox")
        search.fill("caps")
        expect(tree.locator("button")).to_have_text(["maximum"])
        search.press("Enter")
        expect(self.preview(0).locator("h1")).to_have_text("Maximum")
        p.locator("#overview-scope").select_option("file.py")
        p.get_by_role("button", name="Module layout").click()
        self.modal.get_by_label("Layout", exact=True).select_option("grid")
        self.modal.get_by_role("button", name="Review layout").click()
        expect(self.modal.get_by_role("button", name="Save layout")).to_be_visible()
        request = [r for r in self.requests if r["op"] == "adaptive_layout"][-1]
        self.assertNotIn("organization", request)
        p.keyboard.press("Escape")
        self.assertEqual(settings.read_bytes(), original)
        self.assertCountEqual(self.project.iterdir(), [settings, self.source])

    def test_all_hidden_file_can_be_restored_without_opening_a_handler(self):
        settings = self.project / "hug.layout.toml"
        settings.write_bytes(
            b'[modules."file.py"]\nlayout="sidebar"\n'
            b'hidden=["file.py:calculate_shipping","file.py:calculate_express"]\n'
        )
        p = self.start()
        expect(self.overview.locator(".overview-hidden")).to_contain_text(
            "2 forms hidden"
        )
        expect(self.cards).to_have_count(0)
        expect(p.locator("#module-web")).to_be_hidden()
        self.assertNotIn("open", [r["op"] for r in self.requests])
        p.locator("#overview-scope").select_option("file.py")
        p.get_by_role("button", name="Module layout").press("Enter")
        self.modal.get_by_role("checkbox", name="Show in this module").press("Space")
        self.modal.get_by_role("button", name="Review layout").press("Enter")
        self.modal.get_by_role("button", name="Save layout").press("Enter")
        expect(self.modal).to_be_hidden()
        expect(self.preview(0).locator("h1")).to_have_text("Calculate Shipping")
        expect(p.locator("#module-web")).to_be_visible()
        self.assertCountEqual(self.project.iterdir(), [settings, self.source])

    def test_module_reset_after_rename_clears_stale_order_groups_and_visibility(self):
        module = "dispatch/rates.py"
        source = self.scoped_project() / "rates.py"
        settings = self.project / "hug.layout.toml"
        original = (
            b"[modules.'dispatch/rates.py']\n"
            b"order = ['dispatch/rates.py:calculate_express'] # first\n"
            b"hidden = ['dispatch/rates.py:calculate_express'] # hidden\n"
            b"groups = {'dispatch/rates.py:calculate_express' = 'Old'} # group\n"
        )
        settings.write_bytes(original)
        p = self.start()
        scope = p.locator("#overview-scope")
        scope.select_option(module)
        expect(self.overview.locator(".overview-hidden")).to_contain_text(
            "1 form hidden"
        )
        renamed = self.shipping.replace(b"calculate_express", b"calculate_priority")
        source.write_bytes(renamed)
        p.locator("#project").press("Enter")
        self.modal.get_by_role("button", name="Refresh list").press("Enter")
        expect(self.modal).to_contain_text("calculate_priority")
        p.keyboard.press("Escape")
        scope.select_option(module)
        warning = p.locator("#overview-warning")
        expect(warning).to_contain_text("hug.layout.toml")
        expect(warning).not_to_contain_text("calculate_express")
        expect(p.locator("#module-web")).to_be_hidden()
        p.get_by_role("button", name="Module layout").press("Enter")
        self.modal.get_by_role("button", name="Reset module").press("Enter")
        diff = self.modal.get_by_role("region", name="Proposed changes")
        for line in ("order = []", "hidden = []", "groups = {}"):
            expect(diff).to_contain_text(line)
        self.assertEqual(settings.read_bytes(), original)
        self.modal.get_by_role("button", name="Save layout").press("Enter")
        expect(self.modal).to_be_hidden()
        expect(scope).to_have_value(module)
        expect(warning).to_be_hidden()
        expect(self.cards.locator("h3 code")).to_have_text([NAME, "calculate_priority"])
        expect(p.locator("#module-web")).to_be_visible()
        self.assertEqual(
            settings.read_bytes(),
            b"[modules.'dispatch/rates.py']\norder = [] # first\nhidden = [] # hidden\ngroups = {} # group\n",
        )
        self.assertEqual(source.read_bytes(), renamed)
        self.assertFalse(list(self.project.rglob("imported")))

    def large_folder(self):
        package = self.project / "dispatch"
        package.mkdir()
        (package / "__init__.py").write_bytes(
            MARKER
            + b"from .rates import calculate_shipping as quote\n"
            + b"def dispatch_fee(size: int): return size\n"
        )
        rates = package / "rates.py"
        rates.write_bytes(
            MARKER
            + b'''
def calculate_shipping(distance: int, label: str = "PRIVATE_VALUE"):
    """Courier tariff by distance."""
    Path(__file__).with_name("called").touch()
    return distance * 2

def protected(distance: int, _owner: str = "PRIVATE_VALUE"): return distance
'''
        )
        services = self.project / "services"
        services.mkdir()
        for n in range(255):
            (services / f"item{n:03}.py").write_bytes(
                f"def estimate_{n:03}(amount: int): return amount\n".encode()
            )
        self.addCleanup(self.assert_inert_folder)
        return rates

    def assert_inert_folder(self):
        for name in ("called", "imported", "*.toml"):
            self.assertFalse(list(self.project.rglob(name)))

    def test_deferred_registration_filter_and_return_to_selected_definition(self):
        self.large_folder()
        (self.project / "routes.py").write_bytes(
            MARKER
            + b"""
import hug
@hug.get("/never-shown")
def price_new(item: str): return item

@hug.post("/also-private")
def price_update(item: str): return item

def price_local(item: str): return item
other_price = price_new
"""
        )
        p = self.start(width=360)
        browser = p.locator("#project-browser")
        rows = browser.locator(".browser-results")
        search = browser.get_by_role("searchbox")
        combo = browser.get_by_role("combobox", name="Registration")
        expect(combo).to_be_hidden()
        rows.get_by_role("button", name="routes").press("Enter")
        combo.select_option(label="Direct registrations")
        expect(rows.locator("button")).to_have_count(2)
        expect(rows).not_to_contain_text("other_price")
        combo.select_option(label="GET")
        expect(rows.locator("button")).to_have_count(1)
        expect(rows).to_contain_text("price_new")
        combo.select_option(label="Direct registrations")
        search.fill("price")
        selected = rows.get_by_role("button", name="price_update")
        selected.press("Enter")
        info = browser.get_by_role("region", name="Definition details")
        expect(info).to_be_focused()
        expect(info).to_contain_text("Direct registrations · POST")
        expect(info.get_by_role("button", name="Edit function")).to_have_count(0)
        expect(browser).not_to_contain_text("/also-private")
        expect(browser).not_to_contain_text("/never-shown")
        search.press("Enter")
        back = browser.get_by_role("button", name="Back to module")
        expect(back).to_be_visible()
        expect(combo).to_be_hidden()
        expect(rows).to_contain_text("price_local")
        back.press("Enter")
        expect(search).to_have_value("price")
        expect(combo).to_have_value("*")
        expect(selected).to_be_focused()
        expect(rows.locator("button")).to_have_count(2)
        self.assertTrue(
            p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        self.assertEqual(
            [r["op"] for r in self.requests],
            ["project_tree", "project_tree", "project_search"],
        )

    def test_deferred_breadcrumb_refinds_child_after_directory_change(self):
        self.large_folder()
        p = self.start()
        browser = p.locator("#project-browser")
        rows = browser.locator(".browser-results")
        rows.get_by_role("button", name="services").press("Enter")
        browser.get_by_role("button", name="Next", exact=True).press("Enter")
        child = rows.get_by_role("button", name="item145")
        child.press("Enter")
        expect(rows).to_contain_text("estimate_145")
        (self.project / "services" / "aaa.py").write_bytes(MARKER)
        browser.get_by_role("navigation").get_by_role("button", name="services").press(
            "Enter"
        )
        expect(child).to_be_focused()
        expect(browser.get_by_role("status")).to_contain_text("101–200 of 256")

    def test_deferred_browse_filter_alias_and_edit_exact_function(self):
        self.large_folder()
        p = self.start(width=360)
        browser = p.locator("#project-browser")
        search = browser.get_by_role("searchbox")
        rows = browser.locator(".browser-results")
        info = browser.get_by_role("region", name="Definition details")
        expect(search).to_be_focused()
        expect(p.locator("#project")).to_be_hidden()
        search.fill("dispatch")
        expect(rows.locator("button")).to_have_count(1)
        self.assertEqual(self.requests, [{"op": "project_tree", "module": ""}])
        search.press("ArrowDown")
        p.keyboard.press("Enter")
        expect(rows).to_contain_text("quote")
        rows.get_by_role("button", name="quote").press("Enter")
        expect(info).to_contain_text("dispatch.rates.calculate_shipping")
        expect(info).to_contain_text("re-exported")
        expect(info.get_by_role("button", name="Edit function")).to_have_count(0)
        p.keyboard.press("Escape")
        expect(rows.get_by_role("button", name="quote")).to_be_focused()
        rows.get_by_role("button", name="rates").press("Enter")
        rows.get_by_role("button", name=NAME).press("Enter")
        expect(info).to_contain_text("Courier tariff")
        expect(info).to_contain_text("distance")
        expect(browser).not_to_contain_text("PRIVATE_VALUE")
        expect(info.get_by_role("button", name="Edit function")).to_be_focused()
        self.assertTrue(
            p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        self.assertEqual(
            [r["module"] for r in self.requests], ["", "dispatch", "dispatch.rates"]
        )
        p.keyboard.press("Enter")
        expect(browser).to_have_count(0)
        expect(p.locator("#function")).to_have_text(NAME)
        expect(p.locator("#file")).to_contain_text("rates.py")
        expect(p.locator("#tree")).to_contain_text("Distance")
        self.assertEqual(
            [r["op"] for r in self.requests[3:6]], ["historyinfo", "project", "open"]
        )

    def test_deferred_search_opens_local_alias_as_read_only(self):
        self.large_folder()
        module = self.project / "tariffs.py"
        module.write_bytes(MARKER + b"def price(n: int): return n\nquote = price\n")
        p = self.start()
        browser = p.locator("#project-browser")
        search = browser.get_by_role("searchbox")
        search.fill("tariffs.quote")
        search.press("Enter")
        result = browser.locator(".browser-results button")
        expect(result).to_have_count(1)
        expect(result).to_contain_text("quote")
        result.press("Enter")
        detail = browser.get_by_role("region", name="Definition details")
        expect(detail).to_be_focused()
        expect(detail).to_contain_text("tariffs.quote")
        expect(detail).to_contain_text("Defined by tariffs.price")
        expect(detail).to_contain_text("read-only alias")
        expect(browser.get_by_role("alert")).to_be_hidden()
        expect(detail.get_by_role("button", name="Edit function")).to_have_count(0)
        self.assertEqual(
            [r["op"] for r in self.requests],
            ["project_tree", "project_search", "project_tree"],
        )

    def test_deferred_project_search_is_explicit_and_retries_a_full_scan(self):
        self.large_folder()
        broken = self.project / "services/item254.py"
        broken.write_bytes(b"def broken(\n")
        p = self.start()
        browser = p.locator("#project-browser")
        rows = browser.locator(".browser-results")
        search = browser.get_by_role("searchbox")
        status = browser.get_by_role("status")
        rows.get_by_role("button", name="services").click()
        expect(status).to_contain_text("1–100 of 255")
        browser.get_by_role("button", name="Next").press("Enter")
        expect(status).to_contain_text("101–200 of 255")
        expect(rows.locator("button").first).to_be_focused()
        search.fill("item254")
        rows.get_by_role("button", name="item254").click()
        expect(browser.get_by_role("alert")).to_be_visible()
        expect(rows.locator("button")).to_have_count(0)
        search.fill("estimate")
        self.assertEqual({r["op"] for r in self.requests}, {"project_tree"})
        browser.get_by_role("button", name="Search project").click()
        expect(status).to_contain_text("Narrow")
        expect(rows.locator("button")).to_have_count(100)
        search.fill("Courier tariff")
        search.press("Enter")
        expect(status).to_contain_text("Skipped 1")
        expect(rows.locator("button")).to_have_count(1)
        expect(rows.locator("button")).to_be_focused()
        p.keyboard.press("Enter")
        choose = browser.get_by_role("button", name="Edit function")
        expect(choose).to_be_focused()
        expect(browser).to_contain_text("dispatch.rates.calculate_shipping")
        self.assertEqual(
            [r["query"] for r in self.requests if r["op"] == "project_search"],
            ["estimate", "Courier tariff"],
        )
        choose.click()
        expect(browser.get_by_role("alert")).to_contain_text("syntax")
        expect(choose).to_be_visible()
        broken.write_bytes(b"def repaired(n: int): return n\n")
        choose.click()
        expect(p.locator("#file")).to_contain_text("rates.py")
        expect(p.locator("#tree")).to_contain_text("Distance")

    def test_deferred_changed_search_hit_or_ineligible_target_never_opens_a_sibling(
        self,
    ):
        rates = self.large_folder()
        p = self.start()
        browser = p.locator("#project-browser")
        search = browser.get_by_role("searchbox")
        rows = browser.locator(".browser-results")
        search.fill("Courier tariff")
        search.press("Enter")
        expect(rows.locator("button")).to_have_count(1)
        rates.write_bytes(rates.read_bytes().replace(b"calculate_shipping", b"renamed"))
        rows.locator("button").press("Enter")
        expect(browser.get_by_role("alert")).to_contain_text("changed")
        expect(browser.get_by_role("button", name="Edit function")).to_have_count(0)
        rows.get_by_role("button", name="protected").click()
        browser.get_by_role("button", name="Edit function").click()
        expect(self.modal).to_contain_text("no eligible")
        self.assertNotIn("open", [r["op"] for r in self.requests])

    def test_deferred_package_initializer_or_new_recovery_during_browsing(self):
        self.large_folder()
        p = self.start()
        browser = p.locator("#project-browser")
        rows = browser.locator(".browser-results")
        rows.get_by_role("button", name="dispatch").click()
        rows.get_by_role("button", name="dispatch_fee").click()
        browser.get_by_role("button", name="Edit function").click()
        expect(p.locator("#function")).to_have_text("dispatch_fee")
        expect(p.locator("#file")).to_contain_text("__init__.py")
        p = self.start()
        browser = p.locator("#project-browser")
        rows = browser.locator(".browser-results")
        rows.get_by_role("button", name="file").click()
        rows.get_by_role("button", name=NAME).click()
        (self.project / (".guibuilder-" + "a" * 32 + ".tmp")).write_bytes(b"PRIVATE")
        browser.get_by_role("button", name="Edit function").click()
        expect(self.modal.locator(".recovery")).to_be_visible()
        expect(self.modal).not_to_contain_text("PRIVATE")
        self.assertNotIn("open", [r["op"] for r in self.requests])
        p = self.start()
        expect(p.locator("#project-browser")).to_have_count(0)
        expect(self.modal.locator(".recovery")).to_be_visible()
        self.assertNotIn("open", [r["op"] for r in self.requests])

    def test_deferred_non_browsable_project_can_always_enter_full_editor(self):
        self.large_folder()
        p = self.start()
        browser = p.locator("#project-browser")
        expect(browser).to_be_visible()

        def unavailable(route):
            if route.request.post_data_json["op"] == "project_tree":
                route.fulfill(status=409, json={"error": "Cannot list this folder."})
            else:
                route.continue_()

        p.route("**/api", unavailable)
        p.reload()
        expect(browser.get_by_role("alert")).to_contain_text("Cannot list")
        self.assertNotIn("project", [r["op"] for r in self.requests])
        browser.get_by_role("button", name="Edit project").press("Enter")
        expect(self.overview).to_be_visible()
        expect(self.overview.locator("iframe")).to_have_count(1)
        expect(browser).to_have_count(0)

    def test_module_run_reviews_both_surfaces_and_refuses_changed_package(self):
        folder = self.scoped_project()
        p = self.start(width=360)
        scope = p.locator("#overview-scope")
        expect(scope).to_have_value("project")
        expect(p.locator("#module-native")).to_be_hidden()
        expect(p.locator("#module-web")).to_be_hidden()
        scope.select_option("dispatch/rates.py")
        expect(scope).to_have_value("dispatch/rates.py")
        trust = self.modal.get_by_role("checkbox")
        start = self.modal.get_by_role("button", name="Trust and run")
        for surface, title in (("desktop", "Desktop"), ("browser", "Browser")):
            p.get_by_role("button", name=f"Run {surface}", exact=True).press("Enter")
            expect(self.modal).to_contain_text(title)
            expect(self.modal).to_contain_text("dispatch/rates.py")
            expect(self.modal).to_contain_text("dispatch.rates")
            expect(self.modal.get_by_role("listitem")).to_have_text(
                [NAME, "calculate_express"]
            )
            expect(self.modal).to_contain_text("package initializers")
            expect(self.modal).to_contain_text("permissions")
            expect(self.modal).to_contain_text("cannot predict")
            expect(self.modal.get_by_role("button", name="Cancel")).to_be_focused()
            expect(trust).not_to_be_checked()
            expect(start).to_be_disabled()
            trust.press("Space")
            expect(start).to_be_enabled()
            self.assertFalse(list(self.project.rglob("imported")))
            if surface == "desktop":
                p.keyboard.press("Escape")
                expect(self.modal).to_be_hidden()
                self.assertNotIn("adaptive_run", [r["op"] for r in self.requests])
        (folder / "__init__.py").write_bytes(MARKER)
        start.press("Enter")
        expect(self.modal.get_by_role("alert")).to_be_visible()
        expect(start).to_be_disabled()
        self.assertFalse(list(self.project.rglob("imported")))
        runs = [r for r in self.requests if r["op"].startswith("adaptive_run")]
        self.assertEqual(
            [r["op"] for r in runs],
            ["adaptive_run_review", "adaptive_run_review", "adaptive_run"],
        )
        self.assertEqual([r["surface"] for r in runs[:2]], ["native", "web"])
        self.assertTrue(all(r["scope"] == "dispatch/rates.py" for r in runs))
        self.assertEqual(set(runs[-1]), {"op", "scope", "approval", "trust"})
        self.assertTrue(runs[-1]["trust"])

    def test_module_review_rejects_a_different_module_or_function_list(self):
        p = self.start("file.py")
        reviews = iter(
            [
                {"name": "other.file"},
                {"functions": [NAME, "unexpected"]},
                {"functions": [NAME, NAME]},
            ]
        )

        def mismatch(route):
            if route.request.post_data_json["op"] == "adaptive_run_review":
                route.fulfill(
                    json={
                        "kind": "web",
                        "file": "file.py",
                        "name": "file",
                        "functions": [NAME, "calculate_express"],
                        "approval": "unused",
                        **next(reviews),
                    }
                )
            else:
                route.continue_()

        p.route("**/api", mismatch)
        for _ in range(3):
            p.get_by_role("button", name="Run browser").click()
            expect(self.modal.get_by_role("alert")).to_contain_text(
                "could not be verified"
            )
            expect(self.modal.get_by_role("checkbox")).to_have_count(0)
            expect(
                self.modal.get_by_role("button", name="Trust and run")
            ).to_have_count(0)
            self.modal.get_by_role("button", name="Cancel").press("Enter")
        self.assertNotIn("adaptive_run", [r["op"] for r in self.requests])
        self.assertFalse((self.project / "imported").exists())

    def test_trusted_module_browser_uses_all_reviewed_tools_and_stops(self):
        p = self.start("file.py")
        p.get_by_role("button", name="Run browser").click()
        dialog = self.modal
        expect(dialog.get_by_role("listitem")).to_have_text([NAME, "calculate_express"])
        self.assertFalse((self.project / "imported").exists())
        dialog.get_by_role("checkbox").check()
        dialog.get_by_role("button", name="Trust and run").click()
        link = dialog.get_by_role("link", name="Open running app")
        expect(link).to_be_visible(timeout=12000)
        self.assertTrue(link.get_attribute("href").startswith("http://127.0.0.1:"))
        self.assertTrue((self.project / "imported").exists())
        self.assertFalse((self.project / "called").exists())
        with p.context.expect_page() as opened:
            link.click()
        app = opened.value
        app.set_default_timeout(5000)
        try:
            forms = app.locator("form")
            expect(forms).to_have_count(2)
            expect(app.locator("body")).not_to_contain_text("hug studio")
            second = app.get_by_role("form", name="Calculate Express")
            second.locator("input[name=weight]").fill("12")
            second.get_by_role("button", name="Calculate Express").click()
            expect(second.locator("[data-success]")).to_contain_text("36")
            self.assertTrue((self.project / "called").exists())
        finally:
            app.close()
        dialog.get_by_role("button", name="Back to design").click()
        expect(p.locator("#module-native")).to_be_hidden()
        expect(p.locator("#module-web")).to_be_hidden()
        p.get_by_role("button", name="Running · Stop").press("Enter")
        dialog.get_by_role("button", name="Stop app").press("Enter")
        expect(dialog).to_be_hidden()
        expect(p.locator("#module-web")).to_be_visible()
        self.assertEqual([r["op"] for r in self.requests].count("adaptive_run"), 1)
        self.assertEqual([r["op"] for r in self.requests].count("stop"), 1)
        self.assertEqual(self.source.read_bytes(), self.shipping)


if __name__ == "__main__":
    unittest.main()
