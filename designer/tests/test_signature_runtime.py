"""Author a function through the installed editor in an empty, disposable folder."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, server
from test_stub_runtime import SOURCE


class Signature(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = getattr(
            cls.playwright, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Start here "))
        )
        self.path = self.root / "actions.py"
        url = self.enterContext(
            server(self.root, HUG, "design", "--no-open", python=sys.executable)
        )
        self.page = p = self.browser.new_page(viewport={"width": 1440, "height": 940})
        self.addCleanup(p.close)
        p.set_default_timeout(5000)
        errors = []
        self.addCleanup(self.assertEqual, errors, [])
        p.on("pageerror", lambda err: errors.append(str(err)))
        p.on(
            "request",
            lambda req: (
                errors.append("Unexpected request")
                if not req.url.startswith(f"http://{url.netloc}/")
                else None
            ),
        )
        p.goto(url.geturl())
        p.locator("#empty").get_by_role("button", name="New function").press("Enter")
        expect(p.get_by_role("dialog", name="New function")).to_be_visible()
        self.source = p.locator(".signature-preview pre")
        self.proposed = p.frame_locator('iframe[title="Proposed function preview"]')
        self.review = p.get_by_role("button", name="Review function")
        self.save = p.get_by_role("button", name="Save function")
        self.ack = p.locator(".ack input")
        expect(self.source).to_have_text(SOURCE)

    def test_keyboard_types_order_and_validation(self):
        p = self.page
        expect(p.get_by_label("Python file")).to_be_focused()
        p.get_by_label("Function name").fill("_private")
        expect(p.locator(".signature-preview .warning")).to_be_visible()
        expect(self.review).to_be_disabled()
        expect(self.source).to_be_hidden()
        p.get_by_label("Function name").fill("order_supplies")
        p.get_by_label("Return type").select_option("")
        p.get_by_role("button", name="Add input").press("Enter")
        last = p.get_by_role("group", name="Input 3")
        expect(last.get_by_label("Input name")).to_be_focused()
        last.get_by_label("Input name").fill("items")
        mode = last.get_by_role("combobox", name="Default", exact=True)
        mode.select_option("value")
        expect(self.source).to_contain_text('items: str = ""')
        last.get_by_label("Python type").select_option("int")
        last.get_by_role("textbox", name="Default value").fill("9007199254740993")
        expect(self.source).to_contain_text("items: int = 9007199254740993")
        last.get_by_label("Python type").select_option("list[str]")
        expect(mode).to_have_value("required")
        expect(mode.locator('[value="value"]')).to_have_js_property("disabled", True)
        expect(mode.locator('[value="none"]')).to_have_js_property("disabled", True)
        last.get_by_label("Allow None").check()
        mode.select_option("none")
        last.get_by_role("button", name="Move up").press("Enter")
        second = p.get_by_role("group", name="Input 2")
        expect(second.get_by_label("Input name")).to_be_focused()
        expect(self.source).to_contain_text(
            "items: list[str] | None = None, international: bool = False, ):"
        )
        expect(self.proposed.locator("h1")).to_have_text("Order Supplies")
        second.get_by_role("button", name="Move down").click()
        last.get_by_role("button", name="Remove").press("Enter")
        expect(second.get_by_label("Input name")).to_be_focused()
        expect(self.source).not_to_contain_text("items")
        self.review.click()
        p.get_by_role("button", name="Back to inputs").click()
        expect(p.get_by_label("Function name")).to_have_value("order_supplies")
        expect(p.get_by_label("Return type")).to_have_value("")
        p.keyboard.press("Escape")
        expect(p.get_by_role("dialog")).to_be_hidden()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_text_choice_validation_and_saved_menu(self):
        p = self.page
        p.get_by_role("button", name="Add input").click()
        group = p.get_by_role("group", name="Input 3")
        group.get_by_label("Input name").fill("delivery")
        lines = group.get_by_role("textbox", name="Choices")
        warning = p.locator(".signature-preview .warning")
        for invalid in ("regular\nregular", "regular\n\nexpress"):
            lines.fill(invalid)
            expect(warning).to_contain_text("distinct nonempty")
            expect(self.review).to_be_disabled()
        lines.fill("regular\nexpress\n")
        expect(self.source).to_contain_text('delivery: Literal["regular", "express"]')
        for kind in ("list[str]", "float", "int", "bool"):
            group.get_by_label("Python type").select_option(kind)
            expect(lines).to_be_hidden()
            expect(self.source).to_contain_text("delivery: " + kind + ",")
            expect(self.source).not_to_contain_text("Literal")
        group.get_by_label("Python type").select_option("str")
        expect(lines).to_have_value("regular\nexpress\n")
        group.get_by_role("combobox", name="Default", exact=True).select_option("value")
        expect(warning).to_contain_text("default")
        menu = group.get_by_role("combobox", name="Default value")
        menu.select_option("express")
        expect(self.source).to_contain_text(
            'delivery: Literal["regular", "express"] = "express"'
        )
        lines.fill("regular\nlocal")
        expect(warning).to_contain_text("default")
        expect(self.review).to_be_disabled()
        menu.select_option("local")
        expect(self.source).to_contain_text(
            'delivery: Literal["regular", "local"] = "local"'
        )
        # Static examples deliberately use synthetic values. Verify the actual
        # default in the reviewed source and persisted module.
        options = 'select[name="delivery"] option'
        expect(self.proposed.locator(options)).to_have_text(["regular", "local"])
        self.review.click()
        self.ack.check()
        self.save.click()
        expect(p.get_by_role("dialog")).to_be_hidden()
        expected = "from typing import Literal\n\n\n" + SOURCE.replace(
            ") -> float:",
            '    delivery: Literal["regular", "local"] = "local",\n) -> float:',
        )
        self.assertEqual(self.path.read_bytes(), expected.encode())
        expect(p.frame_locator("#preview").locator(options)).to_have_text(
            ["regular", "local"]
        )

    def test_concurrent_module_creation_denies_save(self):
        self.review.click()
        expect(
            self.page.get_by_role("dialog", name="Review new function")
        ).to_be_visible()
        expect(self.save).to_be_disabled()
        expect(self.ack).to_be_focused()
        self.assertEqual(list(self.root.iterdir()), [])
        marker = b'from pathlib import Path\nPath("imported").touch()\n'
        self.path.write_bytes(marker)
        self.ack.check()
        self.save.click()
        expect(self.page.locator("#body [role=alert]")).to_contain_text(
            "Check the file"
        )
        expect(self.save).to_be_disabled()
        self.assertEqual(self.path.read_bytes(), marker)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def save_shipping(self):
        p = self.page
        self.review.click()
        expect(p.locator("#body pre")).to_contain_text("raise NotImplementedError")
        self.assertEqual(list(self.root.iterdir()), [])
        self.ack.check()
        self.save.click()
        expect(p.get_by_role("dialog")).to_be_hidden()
        self.assertEqual(self.path.read_bytes(), SOURCE.encode())

    def implement_shipping(self):
        p = self.page
        implementation = SOURCE.replace(
            ") -> float:", "    express: bool = False,\n) -> float:"
        ).replace(
            "raise NotImplementedError",
            "return weight * (4.5 if international else 1.25) + (8 if express else 0)",
        )
        self.path.write_bytes(implementation.encode())
        expect(p.locator("#status")).to_have_text("Reloaded from disk", timeout=10000)
        return implementation

    def test_new_page_uses_implemented_inputs_after_reload(self):
        p = self.page
        self.save_shipping()
        implementation = self.implement_shipping()
        # Go directly from the reloaded form to the draft, without Refresh list.
        p.locator("#new").click()
        p.get_by_role("button", name="Create draft").click()
        p.get_by_role(
            "button", name="Add form · calculate_shipping in actions.py"
        ).click()
        props = p.locator("#properties")
        expect(
            props.get_by_text("weight, international, express", exact=True)
        ).to_be_visible()
        clear = props.get_by_role("group", name="Clear on success")
        clear.get_by_role("checkbox", name="express").check()
        props.get_by_label("Focus on success").select_option("express")
        p.locator("#review").click()
        diff = p.locator("#body pre")
        expect(diff).to_contain_text('clear_on_success=["express"]')
        expect(diff).to_contain_text('focus_on_success="express"')
        self.assertFalse((self.root / "app.py").exists())
        self.assertEqual(self.path.read_bytes(), implementation.encode())

    def test_redo_standalone_restores_implementation_handoff(self):
        p = self.page
        self.save_shipping()
        dialog = p.get_by_role("dialog")
        for action in ("Undo function creation", "Redo function creation"):
            p.locator("#reverse").click()
            self.ack.check()
            dialog.get_by_role("button", name=action).press("Enter")
            expect(dialog).to_be_hidden()
        self.assertEqual(self.path.read_bytes(), SOURCE.encode())
        expect(p.locator("#problem")).to_contain_text("placeholder on line 6")
        source = p.get_by_role("button", name="View source details")
        expect(source).to_be_focused()
        source.press("Enter")
        expect(p.get_by_label("Source location")).to_have_value("actions.py:6")

    def test_author_implement_reload_and_run(self):
        p = self.page
        expect(self.proposed.get_by_role("textbox", name="Weight")).to_be_visible()
        expect(self.proposed.get_by_role("checkbox")).to_be_visible()
        expect(self.proposed.locator("form,script")).to_have_count(0)
        self.save_shipping()
        p.get_by_role("button", name="View source details").click()
        expect(p.get_by_label("Source location")).to_have_value("actions.py:6")
        p.keyboard.press("Escape")

        # Only run the known implementation in this private, newly-created project.
        implementation = self.implement_shipping()
        expect(
            p.frame_locator("#preview").get_by_role("checkbox", name="Express")
        ).to_be_visible()
        p.locator("#run").click()
        p.get_by_role("button", name="Trust and run").click()
        with p.context.expect_page() as opened:
            p.get_by_role("link", name="Open running app").click()
        app = opened.value
        app.set_default_timeout(5000)
        app.get_by_role("textbox", name="Weight").fill("10")
        app.get_by_role("checkbox", name="Express").check()
        app.get_by_role("button", name="Calculate Shipping").click()
        expect(app.locator("#hug-result")).to_have_text("20.5")
        app.close()
        p.get_by_role("button", name="Stop app").click()
        expect(p.locator("#status")).to_have_text("Stopped")
        self.assertEqual(self.path.read_bytes(), implementation.encode())

    def test_create_function_and_page_together_then_implement(self):
        p = self.page
        dialog = p.get_by_role("dialog")
        control = p.get_by_label("Create a page for this function")
        expect(control).not_to_be_checked()
        control.press("Space")
        p.get_by_label("Page heading").fill("Shipping estimate")
        proposed = p.frame_locator('iframe[title="Proposed page preview"]')
        expect(proposed.locator("h1")).to_have_text("Shipping estimate")
        expect(proposed.locator("form, [href], script")).to_have_count(0)
        self.review.press("Enter")
        titles = dialog.locator(".proposed-file h3")
        expect(titles).to_have_text(["actions.py", "app.py"])
        expect(dialog.locator(".proposed-file pre").last).to_contain_text(
            "from actions import calculate_shipping"
        )
        expect(dialog.locator(".review-block")).to_contain_text("NotImplementedError")
        dialog.get_by_role("button", name="Back to inputs").click()
        expect(p.get_by_label("Page heading")).to_have_value("Shipping estimate")
        expect(control).to_be_checked()
        self.review.click()
        self.assertEqual(list(self.root.iterdir()), [])
        expect(self.save).to_be_disabled()
        self.ack.check()
        self.save.click()
        expect(p.locator("#function")).to_have_text("home")
        app = self.root / "app.py"
        self.assertEqual(self.path.read_text(), SOURCE)
        entry = app.read_bytes()
        self.assertIn(b"Shipping estimate", entry)
        expect(p.frame_locator("#preview").locator("h1")).to_have_text(
            "Shipping estimate"
        )
        p.locator("#reverse").click()
        expect(titles).to_have_text(["app.py", "actions.py"])
        expect(dialog.locator("iframe")).to_have_count(0)
        self.ack.check()
        dialog.get_by_role("button", name="Undo function creation").press("Enter")
        expect(p.locator("#empty")).to_contain_text("two new modules")
        self.assertEqual(list(self.root.iterdir()), [])
        p.locator("#reverse").click()
        expect(titles).to_have_text(["actions.py", "app.py"])
        self.ack.check()
        dialog.get_by_role("button", name="Redo function creation").click()
        p.get_by_role("button", name="Go to function").click()
        expect(p.get_by_label("Source location")).to_have_value("actions.py:6")
        p.keyboard.press("Escape")
        code = SOURCE.replace(
            "raise NotImplementedError",
            "return weight * (4.5 if international else 1.25)",
        )
        self.path.write_bytes(code.encode())
        expect(p.locator("#status")).to_have_text("Reloaded from disk", timeout=10000)
        p.locator("#reverse").click()
        expect(dialog.get_by_role("alert")).to_be_visible()
        expect(dialog.locator(".ack")).to_have_count(0)
        self.assertEqual(app.read_bytes(), entry)
        self.assertEqual(self.path.read_text(), code)

    def test_paired_creation_refuses_a_concurrent_page(self):
        p = self.page
        p.get_by_label("Create a page for this function").check()
        p.get_by_label("Page file").fill("actions.py")
        expect(p.locator(".signature-preview .warning")).to_be_visible()
        expect(self.review).to_be_disabled()
        p.get_by_label("Page file").fill("public.py")
        self.review.click()
        expect(p.locator(".proposed-file h3")).to_have_text(["actions.py", "public.py"])
        page = self.root / "public.py"
        page.write_bytes(b"# from another editor\n")
        self.ack.check()
        self.save.click()
        expect(p.locator("#body [role=alert]")).to_contain_text("Check the file")
        self.assertFalse(self.path.exists())
        self.assertEqual(page.read_bytes(), b"# from another editor\n")

    def test_responsive_dialog_and_accessibility(self):
        p = self.page
        axe = os.environ.get("HUG_AXE_JS")
        if axe:
            p.evaluate(Path(axe).read_text(encoding="utf-8"))
        for width in (1440, 850, 600, 375, 320):
            p.set_viewport_size({"width": width, "height": 800})
            self.assertTrue(
                p.locator("#modal").evaluate(
                    "node => node.scrollWidth <= node.clientWidth"
                )
            )
            if axe and width in (1440, 320):
                self.assertEqual(
                    p.evaluate(
                        "async()=> (await axe.run()).violations.map(v=>[v.id,v.nodes.map(n=>n.target)])"
                    ),
                    [],
                )
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
