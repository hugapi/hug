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
from test_actor_runtime import AUTH
from test_library_runtime import build, snapshot
from test_runtime import HUG, Project, api, server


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
        self.session = url
        self.operations = []
        page.on(
            "request",
            lambda r: (
                self.operations.append(r.post_data_json["op"])
                if r.method == "POST" and r.url.endswith("/api")
                else None
            ),
        )
        page.set_default_timeout(5000)
        page.goto(url.geturl())
        self.assertNotIn(url.fragment, page.url)
        return page

    def check_accessibility(self, page):
        self.assertTrue(
            page.evaluate(
                """() => [document.documentElement,...document.querySelectorAll("dialog[open]")].every(e=>e.scrollWidth<=e.clientWidth)"""
            )
        )
        axe = os.environ.get("HUG_AXE_JS")
        if axe:
            if not page.evaluate("typeof window.axe !== 'undefined'"):
                page.evaluate(Path(axe).read_text(encoding="utf-8"))
            self.assertEqual(
                page.evaluate(
                    "async()=> (await axe.run()).violations.map(v=>[v.id,v.nodes.map(n=>n.target)])"
                ),
                [],
            )

    def visible_focus(self, control):
        # Focus alone does not catch a field hidden by a sticky footer or
        # a new review that pushes an already focused button off-screen.
        expect(control).to_be_focused()
        self.assertTrue(
            control.evaluate("""e => {
            const r=e.getBoundingClientRect();
            return e.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
        }""")
        )

    def test_keyboard_skips_sibling_list_and_can_scroll_long_signature(self):
        fields = ", ".join(f"name{i}=False" for i in range(32))
        path = self.project / "scales.py"
        path.write_text(
            f"def scale_00({fields}): pass\n"
            + "".join(f"def scale_{i:02}(x): return x\n" for i in range(1, 64))
        )
        page = self.open_library(self.project, "scales", "--library")
        page.set_viewport_size({"width": 320, "height": 640})
        search = page.get_by_role("searchbox")
        search.fill("scale")
        search.press("Enter")
        expect(page.locator(".brand img")).to_have_js_property("naturalWidth", 512)
        expect(page.locator('link[rel="icon"]')).to_have_attribute("href", "/icon.png")
        details = page.get_by_role("region", name="Function details")
        self.visible_focus(details)
        self.check_accessibility(page)
        page.keyboard.press("Tab")
        add = page.get_by_role("button", name="Add to page", exact=True)
        self.visible_focus(add)
        page.keyboard.press("Tab")
        block = details.locator("pre").first
        self.visible_focus(block)
        self.assertTrue(block.evaluate("e=>e.scrollHeight>e.clientHeight"))
        page.keyboard.press("Escape")
        self.visible_focus(search)
        expect(search).to_have_value("scale")
        search.press("Enter")
        dialog = self.page_draft(page)
        dialog.get_by_role("combobox", name="Destination").select_option("new")
        dialog.get_by_role("button", name="Review page").press("Enter")
        first = dialog.get_by_role("combobox", name="Type for name0", exact=True)
        self.visible_focus(first)
        expect(first).to_have_attribute("aria-invalid", "true")
        expect(first).to_have_accessible_description("Choose a type for name0.")
        self.check_accessibility(page)
        first.select_option("bool")
        expect(first).not_to_have_attribute("aria-invalid", "true")
        expect(dialog.get_by_role("alert")).to_have_count(0)
        page.keyboard.press("Escape")
        self.visible_focus(add)
        self.assertNotIn("libraryform", self.operations)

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

    def compiled(self, target="math.sqrt"):
        spec = find_spec("math")
        if not spec or not (spec.origin or "").endswith(tuple(EXTENSION_SUFFIXES)):
            self.skipTest("Requires a file-backed math extension.")
        if Path(spec.origin).with_name("math.pyi").is_file():
            self.skipTest("This math extension has a signature stub.")
        return self.open_library(self.project, target)

    def inspection_review(self, view, page):
        view.get_by_role("button", name="Inspect signature").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_have_accessible_name("Review signature inspection")
        expect(dialog).to_contain_text("Standard library")
        expect(dialog).to_contain_text("signature code can change files")
        expect(dialog).to_contain_text("does not call the function")
        trust = dialog.get_by_role("checkbox", name="I trust this library")
        inspect = dialog.get_by_role("button", name="Trust and inspect")
        expect(trust).not_to_be_checked()
        expect(inspect).to_be_disabled()
        trust.check()
        return inspect

    def test_inspection_needs_fresh_consent_and_displays_observations_only(self):
        page = self.compiled()
        details = page.get_by_role("region", name="Function details")
        dialog = page.get_by_role("dialog")
        report = details.get_by_role("region", name="Observed signature")
        self.inspection_review(details, page)
        expect(dialog).to_contain_text("math.sqrt")
        dialog.get_by_role("button", name="Cancel").click()
        self.assertNotIn("libraryinspect", self.operations)
        launch = self.inspection_review(details, page)
        # A newer review in the same studio session invalidates the old one.
        catalog = api(self.session, "library")
        api(
            self.session,
            "libraryinspectreview",
            module="math",
            name="sqrt",
            revision=catalog["revision"],
        )
        launch.click()
        expect(dialog.get_by_role("alert")).to_contain_text("Refresh")
        expect(report).to_have_count(0)
        dialog.get_by_role("button", name="Back to library").click()
        self.inspection_review(details, page).click()
        expect(report).to_contain_text("x")
        expect(report).to_contain_text(
            "positional only · Required · No scalar annotation"
        )
        self.assertEqual(self.operations.count("libraryinspect"), 2)
        self.assertNotIn("libraryrun", self.operations)
        self.assertNotIn("libraryform", self.operations)
        page.get_by_role("button", name="Refresh").click()
        expect(details.get_by_role("button", name="Inspect signature")).to_be_enabled()
        expect(report).to_have_count(0)
        self.assertEqual(self.operations.count("libraryinspect"), 2)

    def test_manual_run_can_request_a_signature_without_trusting_run(self):
        page = self.compiled()
        dialog = self.choices(page)
        surface = dialog.get_by_role("combobox", name="Run on")
        surface.select_option("web")
        add = dialog.get_by_role("button", name="Add input")
        add.click()
        manual = dialog.get_by_role("textbox", name="Input name 1")
        manual.fill("manual")
        self.check_accessibility(page)
        self.inspection_review(dialog, page)
        self.check_accessibility(page)
        dialog.get_by_role("button", name="Back to inputs").click()
        expect(manual).to_have_value("manual")
        self.assertNotIn("libraryinspect", self.operations)
        self.inspection_review(dialog, page).click()
        expect(surface).to_have_value("web")
        expect(add).to_have_count(0)
        expect(dialog).to_contain_text("positional only")
        field = dialog.get_by_role("combobox", name="Type for x")
        expect(field).to_have_value("")
        review = dialog.get_by_role("button", name="Review run")
        review.click()
        expect(dialog.get_by_role("alert")).to_contain_text("Choose a type for x")
        field.select_option("float")
        review.click()
        expect(dialog).to_contain_text("float · your choice")
        self.check_accessibility(page)
        self.assertNotIn("libraryrun", self.operations)
        self.approve(dialog)
        app = self.open_form(page, dialog)
        app.locator('[name="x"]').fill("64")
        app.locator("button[type=submit]").click()
        expect(app.locator("#hug-result")).to_have_text("8.0")
        dialog.get_by_role("button", name="Stop app").click()
        expect(page.get_by_role("status")).to_have_text("Stopped")
        self.assertEqual(self.operations.count("libraryinspect"), 1)
        self.assertEqual(self.operations.count("libraryrun"), 1)

    def test_inspected_extension_still_requires_types_and_review_to_save(self):
        page = self.compiled()
        target = self.project / "app.py"
        details = page.get_by_role("region", name="Function details")
        page.set_viewport_size({"width": 320, "height": 640})
        inspected = self.inspection_review(details, page)
        self.check_accessibility(page)
        inspected.press("Enter")
        expect(details.get_by_role("region", name="Observed signature")).to_be_visible()
        self.visible_focus(details)
        self.check_accessibility(page)
        dialog = self.page_draft(page)
        dialog.get_by_role("combobox", name="Destination").select_option("new")
        dialog.get_by_role("textbox", name="Heading").fill("Square root")
        review = dialog.get_by_role("button", name="Review page")
        review.click()
        expect(dialog.get_by_role("alert")).to_contain_text("Choose a type for x")
        self.assertNotIn("libraryform", self.operations)
        self.visible_focus(dialog.get_by_role("combobox", name="Type for x"))
        self.check_accessibility(page)
        dialog.get_by_role("combobox", name="Type for x").select_option("float")
        review.click()
        expect(dialog).to_contain_text("Trusted inspection observed")
        expect(dialog).to_contain_text("from math import sqrt")
        expect(dialog).to_contain_text("hug.library.bind(sqrt, x=float)")
        self.assertFalse(target.exists())
        diff = dialog.get_by_role("region", name="Changes in app.py")
        self.visible_focus(diff)
        self.check_accessibility(page)
        self.save_change(dialog)
        self.assertIn(b"from math import sqrt", target.read_bytes())
        page.get_by_role("button", name="Undo page change").press("Enter")
        self.visible_focus(diff)
        self.check_accessibility(page)
        self.save_change(dialog, "undo")
        self.assertFalse(target.exists())
        self.assertEqual(self.operations.count("libraryinspect"), 1)
        self.assertNotIn("libraryrun", self.operations)
        details.get_by_role("button", name="Use manual inputs").click()
        expect(details.get_by_role("region", name="Observed signature")).to_have_count(
            0
        )
        page.get_by_role("button", name="Add to page", exact=True).click()
        expect(dialog.get_by_role("alert")).to_contain_text("Inspect signature first")

    def test_failed_inspection_does_not_supply_inputs_or_retry(self):
        page = self.compiled("math.no_such_function")
        details = page.get_by_role("region", name="Function details")
        self.inspection_review(details, page).click()
        dialog = page.get_by_role("dialog")
        expect(dialog.get_by_role("alert")).to_contain_text("Could not inspect")
        dialog.get_by_role("button", name="Back to library").click()
        expect(details.get_by_role("region", name="Observed signature")).to_have_count(
            0
        )
        expect(details.get_by_role("button", name="Inspect signature")).to_be_enabled()
        self.assertEqual(self.operations.count("libraryinspect"), 1)
        self.assertNotIn("libraryrun", self.operations)

    def test_compiled_signature_requires_manual_choice(self):
        page = self.compiled()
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

        page.get_by_role("button", name="Add to page", exact=True).click()
        expect(dialog.get_by_role("alert")).to_contain_text("Python source function")
        expect(dialog.get_by_role("checkbox")).to_have_count(0)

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

        dialog.get_by_role("button", name="Back to choices").click()
        dialog.get_by_role("button", name="Cancel").click()
        dialog = self.page_draft(page)
        dialog.get_by_role("combobox", name="Destination").select_option("new")
        dialog.get_by_role("textbox", name="Heading").fill("Estimate")
        field = dialog.get_by_role("combobox", name="Type for weight")
        expect(field).to_have_value("")
        self.assertEqual(
            field.locator("option").evaluate_all(
                "options => options.map(o => o.value)"
            ),
            ["", "float"],
        )
        field.select_option("float")
        dialog.get_by_role("button", name="Review page").click()
        expect(dialog.get_by_role("alert")).to_contain_text("registered application")
        expect(dialog.get_by_role("checkbox")).to_have_count(0)
        self.assertFalse((self.project / "imported").exists())
        self.assertFalse((self.project / "app.py").exists())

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

    def page_draft(self, page, *, drag=False):
        add = page.get_by_role("button", name="Add to page", exact=True)
        if drag:
            page.get_by_role("button", name="calculate_shipping", exact=True).drag_to(
                add
            )
        else:
            expect(add).to_be_enabled()
            add.press("Enter")
        dialog = page.get_by_role("dialog")
        expect(dialog.get_by_role("combobox", name="Destination")).to_have_value("")
        return dialog

    def review_shipping(self, dialog, *, changed=False):
        weight = dialog.get_by_role("combobox", name="Type for weight")
        abroad = dialog.get_by_role("combobox", name="Type for international")
        expect(weight).to_have_value("")
        expect(abroad).to_have_value("")
        weight.select_option("float")
        review = dialog.get_by_role("button", name="Review page")
        review.click()
        expect(dialog.get_by_role("alert")).to_contain_text("international")
        self.visible_focus(abroad)
        abroad.select_option("bool")
        dialog.get_by_role("textbox", name="Action name").fill("quote")
        dialog.get_by_role("textbox", name="Form name").fill("estimate")
        dialog.get_by_role("textbox", name="Button text").fill("Get quote")
        review.click()
        if changed:
            expect(dialog.get_by_role("alert")).to_contain_text(
                "route or access changed"
            )
            expect(dialog.get_by_role("checkbox")).to_have_count(0)
            return
        diff = dialog.get_by_role("region", name="Changes in")
        expect(diff).to_contain_text("from parcel_ledger import calculate_shipping")
        expect(diff).to_contain_text(
            "quote = hug.library.bind(calculate_shipping, weight=float, international=bool)"
        )
        expect(diff).not_to_contain_text("internal_rate")
        expect(dialog).to_contain_text("parcel_ledger.rates.parcel.quote")
        expect(dialog.locator("iframe")).to_have_attribute("sandbox", "")
        expect(dialog.frame_locator("iframe").locator("body")).to_contain_text(
            "Get quote"
        )

    def save_change(self, dialog, change="page", *, stale=False):
        save = dialog.get_by_role("button", name="Save " + change)
        ack = dialog.get_by_role("checkbox", name="I reviewed")
        expect(save).to_be_disabled()
        expect(ack).not_to_be_checked()
        ack.check()
        save.click()
        if stale:
            expect(dialog.get_by_role("alert")).to_contain_text("Check the file")
            expect(save).to_be_disabled()
        else:
            expect(dialog).not_to_be_visible()

    def test_drag_to_new_page_review_undo_redo_and_stale_undo(self):
        f = build(self.project)
        before = snapshot(f.source)
        target = f.source / "app.py"
        page = self.open_library(f.source, "parcel_ledger", "--library")
        dialog = self.page_draft(page, drag=True)
        dialog.get_by_role("combobox", name="Destination").select_option("new")
        dialog.get_by_role("textbox", name="Heading").fill("Parcel desk")
        self.review_shipping(dialog)
        self.assertEqual(f.imports() + f.calls(), [])
        self.assertEqual(snapshot(f.source), before)
        dialog.get_by_role("checkbox").check()
        dialog.get_by_role("button", name="Back to form").click()
        expect(dialog.get_by_role("textbox", name="Heading")).to_have_value(
            "Parcel desk"
        )
        expect(dialog.get_by_role("combobox", name="Type for weight")).to_have_value(
            "float"
        )
        dialog.get_by_role("button", name="Review page").click()
        self.save_change(dialog)
        authored = target.read_bytes()
        for fragment in (
            b"from parcel_ledger import calculate_shipping",
            b"Parcel desk",
            b"estimate = hug.form(quote",
            b"Get quote",
        ):
            self.assertIn(fragment, authored)
        undo = page.get_by_role("button", name="Undo page change")
        undo.click()
        expect(dialog.get_by_role("region", name="Changes in app.py")).to_contain_text(
            "Parcel desk"
        )
        self.assertTrue(target.is_file())
        self.save_change(dialog, "undo")
        self.assertEqual(snapshot(f.source), before)
        page.get_by_role("button", name="Redo page change").click()
        self.save_change(dialog, "redo")
        self.assertEqual(target.read_bytes(), authored)
        undo.click()
        expect(dialog.get_by_role("button", name="Save undo")).to_be_visible()
        external = authored + b"\n# Edited by hand\n"
        target.write_bytes(external)
        self.save_change(dialog, "undo", stale=True)
        self.assertEqual(target.read_bytes(), external)
        self.assertEqual(f.imports() + f.calls(), [])

    def test_keyboard_insert_guarded_preserves_access_and_prior_code(self):
        f = build(self.project)
        source = f.source / "desk.py"
        (f.source / "auth.py").write_bytes(AUTH)
        original = b"""import hug
from auth import identify


@hug.page("/staff", provide={"_actor": identify})
def staff(*, _actor):
    return hug.column(
        hug.heading("Staff"),  # Keep this.
        hug.text("Check the packing list"),
    )
"""
        source.write_bytes(original)
        before = snapshot(f.source)
        page = self.open_library(f.source, "parcel_ledger.calculate_shipping")
        page.set_viewport_size({"width": 360, "height": 660})
        dialog = self.page_draft(page)
        choice = dialog.get_by_role("combobox", name="Destination")
        guarded = choice.locator("option").filter(has_text="desk.py")
        expect(guarded).to_contain_text("Guarded")
        choice.select_option(guarded.get_attribute("value"))
        expect(dialog).to_contain_text("receives no account")
        placement = dialog.get_by_role("combobox", name="Placement")
        expect(placement).to_have_value("")
        dialog.get_by_role("button", name="Review page").click()
        expect(dialog.get_by_role("alert")).to_contain_text("placement")
        placement.select_option(index=1)
        self.assertTrue(dialog.evaluate("d => d.scrollWidth <= d.clientWidth"))
        self.review_shipping(dialog)
        expect(dialog).to_contain_text("/staff")
        self.save_change(dialog)
        saved = source.read_bytes()
        self.assertIn(b'@hug.page("/staff", provide={"_actor": identify})', saved)
        self.assertIn(b"# Keep this.", saved)
        self.assertIn(b"hug.library.bind", saved)
        self.assertFalse((f.source / "imported").exists())
        page.get_by_role("button", name="Undo page change").click()
        self.save_change(dialog, "undo")
        self.assertEqual(snapshot(f.source), before)
        self.assertEqual(f.imports() + f.calls(), [])

    def test_page_review_cannot_replace_changed_destination(self):
        f = build(self.project)
        target = f.source / "app.py"
        page = self.open_library(f.source, "parcel_ledger.calculate_shipping")
        page.set_viewport_size({"width": 320, "height": 640})
        dialog = self.page_draft(page)
        dialog.get_by_role("combobox", name="Destination").select_option("new")
        dialog.get_by_role("textbox", name="Heading").fill("Quotes")
        self.review_shipping(dialog)
        external = b"# A file created after review\n"
        target.write_bytes(external)
        self.save_change(dialog, stale=True)
        self.visible_focus(dialog.get_by_role("alert"))
        self.check_accessibility(page)
        dialog.get_by_role("button", name="Back to form").click()
        expect(dialog.get_by_role("textbox", name="Heading")).to_have_value("Quotes")
        expect(dialog.get_by_role("textbox", name="Action name")).to_have_value("quote")
        self.assertEqual(target.read_bytes(), external)
        self.assertEqual(f.imports() + f.calls(), [])

    def test_changed_page_access_requires_fresh_destination(self):
        f = build(self.project)
        source = f.source / "desk.py"
        (f.source / "auth.py").write_bytes(AUTH)
        guarded = b"""import hug
from auth import identify


@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.heading("Desk")
"""
        source.write_bytes(guarded)
        page = self.open_library(f.source, "parcel_ledger.calculate_shipping")
        dialog = self.page_draft(page)
        destination = dialog.get_by_role("combobox", name="Destination")
        destination.select_option(index=2)
        dialog.get_by_role("combobox", name="Placement").select_option(index=1)
        public = guarded.replace(b', provide={"_actor": identify}', b"").replace(
            b"*, _actor", b""
        )
        source.write_bytes(public)
        self.review_shipping(dialog, changed=True)
        self.assertEqual(source.read_bytes(), public)
        self.assertFalse((f.source / "imported").exists())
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
