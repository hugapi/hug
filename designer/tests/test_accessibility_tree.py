"""Chromium accessibility tree checks in disposable editor sessions."""

import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, Project, server
from test_watch import OBSERVE


class KeyboardTree(Project):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch(args=["--force-renderer-accessibility"])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        super().setUp()
        fixture = (
            self.original
            + b"""
import hug

@hug.page("/shelf/{section}")
def shelf(section: str):
    return hug.heading(section)

@hug.page("/")
def notices():
    return hug.column(hug.heading("Area news"))

open("imported","w").close()
"""
        )
        self.expected = fixture
        self.source.write_bytes(fixture)
        self.addCleanup(
            lambda: self.assertEqual(self.source.read_bytes(), self.expected)
        )
        self.addCleanup(
            lambda: self.assertEqual(list(self.project.iterdir()), [self.source])
        )
        host = self.enterContext(
            server(self.project, HUG, "design", ".", "--no-open", python=sys.executable)
        )
        self.p = page = self.enterContext(self.browser.new_page())
        page.set_default_timeout(5000)
        self.cdp = page.context.new_cdp_session(page)
        self.cdp.send("Accessibility.enable")
        page.goto(host.geturl())
        self.dialog = page.get_by_role("dialog")
        expect(self.dialog.get_by_role("searchbox")).to_be_focused()
        self.preview = page.frame_locator("#preview")

    def tree(self, preview=False):
        # Avoid URLs and editor session data, including in assertion failures.
        params = {}
        if preview:
            frames = self.cdp.send("Page.getFrameTree")["frameTree"]["childFrames"]
            [child] = frames
            params["frameId"] = child["frame"]["id"]
        result = self.cdp.send("Accessibility.getFullAXTree", params)
        for node in result["nodes"]:
            if node["ignored"]:
                continue
            role = node["role"]["value"]
            name = node.get("name", {}).get("value", "")
            properties = {
                p["name"]: p["value"].get("value") for p in node.get("properties", [])
            }
            properties["description"] = node.get("description", {}).get("value", "")
            yield role, name, properties

    def node(self, role, name, *, preview=False):
        matches = [
            state for r, n, state in self.tree(preview) if (r, n) == (role, name)
        ]
        self.assertEqual(len(matches), 1, (role, name))
        return matches[0]

    def focus(self, role, name):
        active = [
            (r, n)
            for r, n, state in self.tree()
            if r != "RootWebArea" and state.get("focused")
        ]
        self.assertEqual(active, [(role, name)])

    def layer(self, key):
        return self.p.locator(f'#tree [data-key="{key}"]')

    def draft(self):
        self.dialog.get_by_role("button", name="New page").press("Enter")
        create = self.dialog.get_by_role("button", name="Create draft")
        expect(create).to_be_enabled()
        self.assertTrue(self.node("dialog", "New page")["modal"])
        self.focus("textbox", "Page heading")
        create.press("Enter")
        expect(self.layer("0.0")).to_have_text("Welcome")
        self.focus("searchbox", "Search components")
        self.p.get_by_role("button", name="Add text", exact=True).press("Enter")
        expect(self.layer("0.1")).to_be_focused()
        self.focus("button", "New text · text")
        self.p.keyboard.press("ArrowUp")
        self.focus("button", "Welcome · heading")
        self.p.keyboard.press("Enter")
        self.focus("textbox", "Heading")
        self.p.keyboard.press("Control+a")
        self.p.keyboard.type("Welcome back")
        expect(self.layer("0.0")).to_have_text("Welcome back")
        expect(self.preview.locator("h1")).to_have_text("Welcome back")
        self.focus("textbox", "Heading")
        self.layer("0.0").press("ArrowDown")
        self.focus("button", "New text · text")

    def test_project_choice_and_renamed_form_field_in_a_narrow_window(self):
        p = self.p
        p.set_viewport_size({"width": 320, "height": 720})
        self.dialog.get_by_role("button", name="calculate_shipping").press("Enter")
        field = self.layer("weight")
        expect(field).to_be_visible()
        self.focus("button", "Weight")
        expect(field).to_be_in_viewport()
        p.keyboard.press("Enter")
        self.focus("textbox", "Label")
        p.keyboard.press("Control+a")
        p.keyboard.type("Parcel weight in kilograms")
        weight = self.preview.get_by_role("textbox", name="Parcel weight in kilograms")
        expect(weight).to_be_visible()
        expect(weight).to_have_attribute("inputmode", "decimal")
        self.node("textbox", "Parcel weight in kilograms", preview=True)
        self.assertTrue(
            self.node("button", "Calculate Shipping", preview=True)["disabled"]
        )
        p.get_by_role("button", name="Preview", exact=True).press("Enter")
        expect(weight).to_be_focused()
        self.assertTrue(
            self.node("textbox", "Parcel weight in kilograms", preview=True)["focused"]
        )
        p.keyboard.press("Escape")
        self.focus("button", "Design")

    def test_read_only_route_has_a_visible_action(self):
        p = self.p
        p.set_viewport_size({"width": 320, "height": 720})
        self.dialog.get_by_role("button", name="shelf").press("Enter")
        view = p.get_by_role("button", name="View Python location")
        expect(view).to_be_visible()
        self.focus("button", "View Python location")
        expect(view).to_be_in_viewport()
        self.assertTrue(self.node("button", "Preview")["disabled"])
        p.keyboard.press("Enter")
        expect(p.get_by_label("Source location")).to_be_visible()
        p.keyboard.press("Escape")
        self.focus("button", "View Python location")

    def test_open_saved_page_and_discard_another_draft(self):
        self.draft()
        self.p.locator("#project").press("Enter")
        self.dialog.get_by_role("button", name="notices").press("Enter")
        self.dialog.get_by_role("button", name="Discard and open").press("Enter")
        expect(self.layer("0.0")).to_have_text("Area news")
        self.focus("button", "Column · column")
        self.p.keyboard.press("ArrowRight")
        self.focus("button", "Area news · heading")

    def test_layer_focus_survives_reload_and_falls_back_when_replaced(self):
        self.dialog.get_by_role("button", name="notices").press("Enter")
        expect(self.layer("0")).to_be_focused()
        self.p.keyboard.press("ArrowRight")
        self.focus("button", "Area news · heading")
        self.expected = b"# separate edit\n" + self.expected
        self.source.write_bytes(self.expected)
        expect(self.p.locator("#status")).to_have_text("Reloaded from disk")
        self.focus("button", "Area news · heading")
        self.expected = self.expected.replace(
            b'heading("Area news")', b'text("Notice")'
        )
        self.source.write_bytes(self.expected)
        expect(self.layer("0.0")).to_have_text("Notice")
        self.focus("button", "Column · column")
        self.p.keyboard.press("ArrowRight")
        self.focus("button", "Notice · text")

    def test_disk_reload_does_not_pull_focus_out_of_search(self):
        self.dialog.get_by_role("button", name="notices").press("Enter")
        expect(self.layer("0")).to_be_focused()
        self.p.evaluate(OBSERVE)
        self.p.evaluate("window.hold = 'open'")
        self.expected = self.expected.replace(b"Area news", b"Summer schedule")
        self.source.write_bytes(self.expected)
        self.p.wait_for_function("() => typeof window.resume === 'function'")
        search = self.p.locator("#filter")
        search.focus()
        self.p.evaluate("window.resume()")
        expect(self.layer("0.0")).to_have_text("Summer schedule")
        expect(search).to_be_focused()

    def test_repair_opens_at_the_first_unresolved_choice(self):
        saved = b'[calculate_shipping.fields.weight]\nlabel = "Parcel mass"\n'
        self.settings.write_bytes(saved)
        self.addCleanup(self.settings.unlink)
        self.p.set_viewport_size({"width": 320, "height": 720})
        self.dialog.get_by_role("button", name="calculate_shipping").press("Enter")
        expect(self.layer("weight")).to_have_text("Parcel mass")
        self.p.locator("#project").press("Enter")
        self.dialog.get_by_role("button", name="notices").press("Enter")
        expect(self.layer("0.0")).to_have_text("Area news")
        self.expected = self.expected.replace(b"weight", b"mass")
        self.source.write_bytes(self.expected)
        self.p.locator("#project").press("Enter")
        self.dialog.get_by_role("button", name="calculate_shipping").press("Enter")
        mapping = self.p.get_by_role("combobox", name="weight · label")
        expect(mapping).to_be_in_viewport()
        self.focus("combobox", "weight · label")
        expect(mapping).to_have_value("")
        self.assertEqual(self.settings.read_bytes(), saved)

    def test_empty_project_offers_usable_actions(self):
        # A new, empty directory has no layer to select.
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        local = self.enterContext(
            server(root, HUG, "design", ".", "--no-open", python=sys.executable)
        )
        self.p.set_viewport_size({"width": 320, "height": 720})
        self.p.goto(local.geturl())
        new = self.p.locator("#empty").get_by_role("button", name="New page")
        expect(new).to_be_visible()
        self.node("heading", "Start with a function or page")
        self.node("button", "New function")
        new.press("Enter")
        expect(self.dialog.get_by_label("Page heading")).to_be_focused()
        self.focus("textbox", "Page heading")
        self.p.keyboard.press("Escape")
        expect(new).to_be_focused()
        expect(new).to_be_in_viewport()
        self.assertEqual(list(root.iterdir()), [])

    def test_dialog_names_layer_description_and_changed_preview(self):
        self.assertTrue(self.node("dialog", "Choose a function or page")["modal"])
        self.focus("searchbox", "Search files and functions")
        self.draft()
        self.node("navigation", "Layers")
        self.assertEqual(self.node("status", "")["live"], "polite")
        self.assertEqual(self.node("button", "Design")["pressed"], "true")
        self.assertEqual(
            self.node("button", "New text · text")["description"],
            "2 of 2 in Column, level 2",
        )
        expect(self.layer("0.1")).to_have_attribute("aria-current", "true")
        self.node("Iframe", "Page layout preview")
        self.assertEqual(self.node("heading", "Welcome back", preview=True)["level"], 1)
        self.p.keyboard.press("Control+s")
        ack = self.dialog.get_by_role("checkbox", name="I reviewed")
        expect(ack).to_be_focused()
        self.assertTrue(self.node("dialog", "Review changes")["modal"])
        self.node("region", "Proposed changes")
        self.focus(
            "checkbox", "I reviewed the imports, access and effects of this new page."
        )
        self.assertTrue(self.node("button", "Save changes")["disabled"])
        self.p.keyboard.press("Space")
        self.assertFalse(self.node("button", "Save changes").get("disabled", False))
        self.p.keyboard.press("Escape")
        expect(self.dialog).to_be_hidden()
        self.focus("button", "New text · text")

    def test_undo_and_redo_keep_keyboard_navigation_in_layers(self):
        self.draft()
        self.p.keyboard.press("Control+z")
        expect(self.layer("0.0")).to_have_text("Welcome")
        self.focus("button", "Welcome · heading")
        expect(self.layer("0.0")).to_have_attribute("aria-current", "true")
        self.p.keyboard.press("ArrowDown")
        self.focus("button", "New text · text")
        self.p.keyboard.press("Control+Shift+z")
        expect(self.layer("0.0")).to_have_text("Welcome back")
        self.focus("button", "New text · text")
        self.p.keyboard.press("ArrowUp")
        self.focus("button", "Welcome back · heading")

    def test_pending_undo_does_not_take_focus_from_search(self):
        self.draft()
        # Delay one real request and move elsewhere before its result arrives.
        self.p.evaluate(OBSERVE)
        self.p.evaluate("window.hold = 'create'")
        self.p.keyboard.press("Control+z")
        self.p.wait_for_function("() => !!window.resume")
        self.p.get_by_label("Search components").focus()
        self.p.evaluate("window.resume()")
        expect(self.layer("0.0")).to_have_text("Welcome")
        self.focus("searchbox", "Search components")


if __name__ == "__main__":
    unittest.main()
