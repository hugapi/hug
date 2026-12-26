"""Browse libraries statically, then review and run explicitly."""

import os
import sys
import unittest
from importlib.machinery import EXTENSION_SUFFIXES
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_library_runtime import build, snapshot
from test_runtime import HUG, Project, server


class BrowserLibrary(Project):
    @classmethod
    def setUpClass(cls):
        tools = sync_playwright().start()
        cls.addClassCleanup(tools.stop)
        cls.browser = getattr(
            tools, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def open_library(self, root, target, *flags):
        url = self.enterContext(
            server(
                root,
                HUG,
                "design",
                "--web",
                "--no-open",
                *flags,
                target,
                python=sys.executable,
            )
        )
        page = self.browser.new_page()
        self.addCleanup(page.close)
        errors = []
        self.addCleanup(self.assertEqual, errors, [])
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda r: (
                None
                if r.url.startswith(f"http://{url.netloc}/")
                else errors.append("external request")
            ),
        )
        page.set_default_timeout(5000)
        page.goto(url.geturl())
        self.assertNotIn(url.fragment, page.url)
        return page

    def test_nested_search(self):
        f = build(self.project)
        before = snapshot(f.source)
        page = self.open_library(f.source, "parcel_ledger.calculate_shipping")
        details = page.get_by_role("region", name="Function details")
        expect(details).to_contain_text("parcel_ledger.rates.parcel.quote")
        expect(details).to_contain_text("float")
        search = page.get_by_role("searchbox")
        for term, next_module in [
            ("rates", "rates"),
            ("letters", "letters"),
            ("sheets", None),
        ]:
            search.fill(term)
            search.press("Enter")
            if next_module:
                expect(page.locator("#trail strong")).to_have_text(next_module)
        expect(details).to_contain_text("parcel_ledger.rates.letters.quote")
        page.get_by_role("button", name="rates", exact=True).click()
        expect(page.locator("#trail strong")).to_have_text("rates")
        self.assertEqual(f.imports() + f.calls(), [])
        self.assertEqual(snapshot(f.source), before)

    def choices(self, page):
        page.get_by_role("button", name="Run locally").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_have_accessible_name("Run a library function")
        return dialog

    def approve(self, dialog):
        trust = dialog.get_by_role("checkbox", name="I trust this library")
        start = dialog.get_by_role("button", name="Trust and run")
        expect(trust).not_to_be_checked()
        expect(start).to_be_disabled()
        trust.check()
        start.click()

    def open_form(self, page, dialog):
        link = dialog.get_by_role("link", name="Open running app")
        expect(link).to_have_attribute("rel", "noopener noreferrer")
        self.assertEqual(len(page.context.pages), 1)
        with page.context.expect_page() as opened:
            link.click()
        app = opened.value
        self.addCleanup(app.close)
        app.set_default_timeout(5000)
        return app

    def test_reviewed_alias_and_separate_submission(self):
        f = build(self.project)
        before = snapshot(f.source)
        page = self.open_library(f.source, "parcel_ledger.calculate_shipping")
        page.set_viewport_size({"width": 360, "height": 620})
        dialog = self.choices(page)
        surface = dialog.get_by_role("combobox", name="Run on")
        weight = dialog.get_by_role("combobox", name="Type for weight")
        review = dialog.get_by_role("button", name="Review run")
        expect(surface).to_have_value("")
        expect(weight).to_have_value("")
        expect(dialog).to_contain_text("bool · from default · False")
        review.click()
        expect(dialog.get_by_role("alert")).to_contain_text("weight")
        weight.select_option("float")
        review.click()
        expect(dialog.get_by_role("alert")).to_contain_text("Web or Desktop")
        surface.select_option("native")
        review.click()
        expect(dialog).to_contain_text("Desktop")
        dialog.get_by_role("checkbox").check()
        dialog.get_by_role("button", name="Back to choices").click()
        expect(weight).to_have_value("float")
        expect(surface).to_have_value("native")
        surface.select_option("web")
        review.click()
        for detail in (
            "parcel_ledger.calculate_shipping",
            "parcel_ledger.rates.parcel.quote",
            "Project",
            "Web",
            "float · your choice",
            "bool · from default · False",
            "Submitting calls the selected function",
        ):
            expect(dialog).to_contain_text(detail)
        self.assertTrue(dialog.evaluate("d => d.scrollWidth <= d.clientWidth"))
        expect(dialog.get_by_role("link")).to_have_count(0)
        self.assertEqual(f.imports() + f.calls(), [])
        self.approve(dialog)
        app = self.open_form(page, dialog)
        app.locator('[name="weight"]').fill("10")
        app.locator('[name="international"]').check()
        self.assertEqual(
            f.imports(),
            ["parcel_ledger", "parcel_ledger.rates", "parcel_ledger.rates.parcel"],
        )
        self.assertEqual(f.calls(), [])
        app.locator("button[type=submit]").click()
        expect(app.locator("#hug-result")).to_have_text("45.0")
        self.assertEqual(f.calls(), ["parcel_ledger.rates.parcel.quote"])
        dialog.get_by_role("button", name="Back to library").click()
        page.reload()
        page.get_by_role("button", name="Running · Stop").click()
        expect(dialog).to_contain_text("parcel_ledger.rates.parcel.quote")
        dialog.get_by_role("button", name="Stop app").click()
        expect(page.get_by_role("status")).to_have_text("Stopped")
        self.assertEqual(snapshot(f.source), before)

    def test_cancel_and_changed_origin_require_new_review(self):
        f = build(self.project)
        page = self.open_library(f.source, "parcel_ledger.calculate_shipping")
        for cancel in (True, False):
            dialog = self.choices(page)
            weight = dialog.get_by_role("combobox", name="Type for weight")
            expect(weight).to_have_value("")
            weight.select_option("float")
            dialog.get_by_role("combobox", name="Run on").select_option("web")
            dialog.get_by_role("button", name="Review run").click()
            expect(dialog.get_by_role("checkbox")).to_be_visible()
            if cancel:
                dialog.get_by_role("checkbox").check()
                page.keyboard.press("Escape")
                expect(dialog).not_to_be_visible()
        definition = f.package / "rates/parcel.py"
        definition.write_bytes(definition.read_bytes() + b"\n# external change\n")
        before = snapshot(f.source)
        self.approve(dialog)
        expect(dialog.get_by_role("alert")).to_contain_text("Refresh")
        expect(dialog.get_by_role("checkbox")).to_have_count(0)
        expect(dialog.get_by_role("link")).to_have_count(0)
        self.assertEqual(f.imports() + f.calls(), [])
        self.assertEqual(snapshot(f.source), before)

    def test_compiled_signature_requires_manual_choice(self):
        spec = find_spec("math")
        if not spec or not (spec.origin or "").endswith(tuple(EXTENSION_SUFFIXES)):
            self.skipTest("Requires a file-backed math extension.")
        if Path(spec.origin).with_name("math.pyi").is_file():
            self.skipTest("This math extension has a signature stub.")
        page = self.open_library(self.project, "math.sqrt")
        dialog = self.choices(page)
        expect(dialog).to_contain_text("compiled signature is unknown")
        dialog.get_by_role("combobox", name="Run on").select_option("web")
        add = dialog.get_by_role("button", name="Add input")
        review = dialog.get_by_role("button", name="Review run")
        review.click()
        expect(dialog.get_by_role("alert")).to_contain_text("Add the function inputs")
        add.click()
        dialog.get_by_role("textbox", name="Input name 1").fill("x")
        choice = dialog.get_by_role("combobox", name="Type for input 1")
        expect(choice).to_have_value("")
        choice.select_option("float")
        add.click()
        dialog.get_by_role("textbox", name="Input name 2").fill("x")
        review.click()
        expect(dialog.get_by_role("alert")).to_contain_text("distinct")
        dialog.get_by_role("button", name="Remove input 2").click()
        review.click()
        expect(dialog).to_contain_text("Standard library")
        expect(dialog).to_contain_text("float · your choice")
        self.approve(dialog)
        app = self.open_form(page, dialog)
        app.locator('[name="x"]').fill("81")
        app.locator("button[type=submit]").click()
        expect(app.locator("#hug-result")).to_have_text("9.0")
        dialog.get_by_role("button", name="Stop app").click()
        expect(page.get_by_role("status")).to_have_text("Stopped")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux display preflight")
    def test_desktop_unavailable_without_import(self):
        f = build(self.project)
        with patch.dict(
            os.environ,
            DISPLAY="",
            WAYLAND_DISPLAY="",
            XDG_RUNTIME_DIR="",
            QT_QPA_PLATFORM="",
        ):
            page = self.open_library(f.source, "parcel_ledger.calculate_shipping")
        dialog = self.choices(page)
        dialog.get_by_role("combobox", name="Run on").select_option("native")
        dialog.get_by_role("combobox", name="Type for weight").select_option("float")
        dialog.get_by_role("button", name="Review run").click()
        self.approve(dialog)
        expect(dialog.get_by_role("alert")).to_contain_text("display")
        expect(dialog.get_by_role("link")).to_have_count(0)
        self.assertEqual(f.imports() + f.calls(), [])

    def test_desktop_process_has_no_web_address(self):
        f = build(self.project)
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            page = self.open_library(f.source, "parcel_ledger.calculate_shipping")
        dialog = self.choices(page)
        dialog.get_by_role("combobox", name="Run on").select_option("native")
        dialog.get_by_role("combobox", name="Type for weight").select_option("float")
        dialog.get_by_role("button", name="Review run").click()
        self.approve(dialog)
        expect(dialog).to_contain_text("Desktop process started")
        expect(dialog.get_by_role("link")).to_have_count(0)
        if find_spec("PySide6"):
            # Native Run reports process creation, so wait for the worker to
            # import the selected module and survive a studio status check.
            for _ in range(5):
                with page.expect_response(
                    lambda r: (
                        r.request.method == "POST"
                        and r.request.post_data_json.get("op") == "runstatus"
                    )
                ) as event:
                    pass
                self.assertTrue(event.value.json().get("running"))
                if "parcel_ledger.rates.parcel" in f.imports():
                    break
            self.assertIn("parcel_ledger.rates.parcel", f.imports())
            dialog.get_by_role("button", name="Stop app").click()
            expect(page.get_by_role("status")).to_have_text("Stopped")
        else:
            expect(dialog.get_by_role("alert")).to_contain_text("hug[native]")
        self.assertEqual(f.calls(), [])

    def test_registered_application_cannot_run_as_a_library(self):
        source = self.project / "weights.py"
        source.write_bytes(b"""from pathlib import Path
Path(__file__).with_name("imported").touch()
import hug

@hug.ui("/weights")
def estimate(weight: float = 2.5): pass
""")
        page = self.open_library(self.project, "weights.estimate", "--library")
        dialog = self.choices(page)
        expect(dialog).to_contain_text("float · declared · 2.5")
        expect(dialog.get_by_role("combobox")).to_have_count(1)
        dialog.get_by_role("combobox", name="Run on").select_option("web")
        dialog.get_by_role("button", name="Review run").click()
        expect(dialog.get_by_role("alert")).to_contain_text("registered application")
        expect(dialog.get_by_role("checkbox")).to_have_count(0)
        self.assertFalse((self.project / "imported").exists())

    def test_stub_suggestions_leave_scalar_choice_blank(self):
        f = build(self.project)
        page = self.open_library(f.source, "parcel_ledger.labels.label", "--library")
        expect(page.locator("#content")).to_contain_text("Stub type · str")
        dialog = self.choices(page)
        field = dialog.get_by_role("combobox", name="Type for destination")
        expect(field).to_have_value("")
        self.assertEqual(
            field.locator("option").evaluate_all(
                "options => options.map(o => o.value)"
            ),
            ["", "str", "int", "float", "bool"],
        )
        field.select_option("str")
        dialog.get_by_role("combobox", name="Run on").select_option("web")
        dialog.get_by_role("button", name="Review run").click()
        expect(dialog).to_contain_text("str · your choice")
        expect(dialog).to_contain_text("int · from default · 1")
        dialog.get_by_role("button", name="Cancel").click()
        self.assertEqual(f.imports() + f.calls(), [])

    def test_untrusted_docstring_and_stale_module(self):
        path = self.project / "legacy_tools.py"
        path.write_text(
            'def total(items):\n    """<img src="unexpected.png">"""\n    return sum(items)\n'
        )
        page = self.open_library(self.project, "legacy_tools")
        page.get_by_role("button", name="total", exact=True).click()
        expect(page.locator("#content")).to_contain_text("<img")
        self.assertFalse(page.locator("img").count())
        page.set_viewport_size({"width": 360, "height": 620})
        self.assertTrue(
            page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        )
        path.unlink()
        page.get_by_role("button", name="Refresh").click()
        expect(page.locator("#content")).to_contain_text("Refresh to inspect")
        page.get_by_role("searchbox").fill("total")
        expect(page.locator("#results button")).to_have_count(0)


if __name__ == "__main__":
    unittest.main()
