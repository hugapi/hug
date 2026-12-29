"""Exercise the installed optional editor. All Python projects are disposable."""

import os
import sys
import tomllib
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_layout_runtime import BOARD, expected_board
from test_repair_runtime import RENAMED, SAVED
from test_runtime import (
    BOUNDED_SOURCE,
    EXAMPLES,
    HUG,
    NAME,
    RUNTIME,
    TRIPWIRE,
    Project,
    server,
)


class Editor(Project):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = getattr(
            cls.playwright, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)
        expect.set_options(timeout=5000)

    def start(self, name=NAME):
        self.url = self.enterContext(
            server(
                self.project, HUG, "design", name, "--no-open", python=sys.executable
            )
        )
        self.page = self.tab()
        self.preview = self.page.frame_locator("#preview")
        if name == NAME:
            expect(self.page.locator("#prop-label")).to_have_value("Weight")

    def tab(self):
        page = self.browser.new_page(viewport={"width": 1440, "height": 940})
        self.addCleanup(page.close)
        page.set_default_timeout(5000)
        errors = []
        self.addCleanup(self.assertEqual, errors, [])
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on(
            "request",
            lambda req: (
                errors.append("Unexpected network request")
                if not req.url.startswith(f"http://{self.url.netloc}/")
                else None
            ),
        )
        page.goto(self.url.geturl())
        self.assertNotIn(self.url.fragment, page.url)
        return page

    def review(self):
        self.page.keyboard.press("Control+s")
        expect(self.page.get_by_role("dialog")).to_be_visible()
        expect(self.page.locator("#body pre")).to_be_visible()

    def save(self):
        self.page.get_by_role("button", name="Save changes").click()
        expect(self.page.get_by_role("dialog")).not_to_be_visible()
        expect(self.page.locator("#status")).to_have_text("Saved")

    def test_bounded_controls(self):
        self.source.write_bytes(BOUNDED_SOURCE)
        self.start("home")
        for name, mode in (
            ("weight", "decimal"),
            ("note", ""),
            ("copies", "numeric"),
            ("title", ""),
        ):
            field = self.preview.locator(f'input[name="{name}"]')
            expect(field).to_have_attribute("type", "text")
            expect(field).to_have_js_property("inputMode", mode)
            expect(field).to_have_attribute("tabindex", "-1")
        self.assertEqual(list(self.project.iterdir()), [self.source])
        self.assertEqual(self.source.read_bytes(), BOUNDED_SOURCE)

    def test_studio_artwork(self):
        for name in ("icon.png", "logo.png"):
            (self.project / name).write_bytes(b"untrusted project artwork")
        self.start()
        page = self.page
        expect(page.locator(".brand")).to_have_text("hug studio")
        expect(page.locator(".brand img")).to_have_js_property("naturalWidth", 512)
        expect(page.locator('link[rel="icon"]')).to_have_attribute("href", "/icon.png")
        for name in ("icon.png", "logo.png"):
            response = page.request.get(f"http://{self.url.netloc}/{name}")
            self.assertEqual(response.headers["content-type"], "image/png")
            self.assertEqual(
                response.body(),
                (EXAMPLES.parent / "designer" / "hug_studio" / name).read_bytes(),
            )
        expect(self.preview.locator('link[rel="icon"], .brand')).to_have_count(0)

    def test_boolean_samples_do_not_preselect_required_live_choices(self):
        from test_runtime import CHOICE_SOURCE

        self.source.write_bytes(CHOICE_SOURCE)
        self.start("home")
        for name in ("agree", "other", "flag"):
            choice = self.preview.locator(f'select[name="{name}"]')
            expect(choice).to_have_value("false")
            expect(choice.locator("option:checked")).to_have_text(
                "false" if name == "flag" else "No"
            )
        expect(self.preview.locator("body")).not_to_contain_text("PRIVATE_SENTINEL")
        self.assertCountEqual(self.project.iterdir(), [self.source])
        with (
            server(
                self.project,
                HUG,
                "web",
                "--html",
                "home",
                "--no-open",
                python=sys.executable,
            ) as url,
            self.browser.new_page() as live,
        ):
            live.goto(url.geturl())
            for name in ("agree", "other"):
                expect(live.locator(f'select[name="{name}"]')).to_have_value("")
            expect(live.locator('select[name="flag"]')).to_have_value("false")
            expect(live.locator("body")).not_to_contain_text("PRIVATE_SENTINEL")
            self.assertTrue((self.project / "imported").exists())
            self.assertFalse((self.project / "called").exists())

    def test_nested_address_is_one_leaf_in_toml_and_live_form(self):
        source = b"""from dataclasses import dataclass
from pathlib import Path

Path("imported").touch()

@dataclass
class Address:
    city: str
    zip_code: str

@dataclass
class Parcel:
    weight: int
    address: Address

def quote(parcel: Parcel, insured: bool=False):
    return f"{parcel.address.city} {parcel.address.zip_code} {parcel.weight}"
"""
        self.source.write_bytes(source)
        self.start("quote")
        p = self.page
        key = "parcel.address.city"
        field = self.preview.locator(f'[data-key="{key}"]')
        field.click()
        expect(p.locator("#properties")).to_contain_text(key)
        p.locator("#prop-label").fill("Destination")
        expect(field.locator("label")).to_contain_text("Destination")
        self.review()
        expect(p.locator("#body pre")).to_contain_text(
            '[quote.fields."parcel.address.city"]'
        )
        self.save()
        self.assertEqual(
            tomllib.loads(self.settings.read_text()),
            {"quote": {"fields": {key: {"label": "Destination"}}}},
        )
        self.assertEqual(self.source.read_bytes(), source)
        p.reload()
        expect(field.locator("label")).to_contain_text("Destination")

        city = p.locator(f'#tree [data-key="{key}"]')
        weight, postal = "parcel.weight", "parcel.address.zip_code"
        controls = self.preview.locator(".preview-fields [name]")
        for direction, expected in [
            ("Down", [weight, postal, key, "insured"]),
            ("Down", ["insured", weight, postal, key]),
            ("Up", ["insured", weight, key, postal]),
            ("Up", ["insured", key, postal, weight]),
        ]:
            city.press(f"Alt+Arrow{direction}")
            expect(city).to_be_focused()
            for i, name in enumerate(expected):
                expect(controls.nth(i)).to_have_attribute("name", name)
        self.review()
        self.save()
        self.assertEqual(
            tomllib.loads(self.settings.read_text())["quote"]["order"], expected
        )
        self.assertFalse((self.project / "imported").exists())
        p.locator("#run").click()
        p.get_by_role("button", name="Trust and run").click()
        with p.context.expect_page() as opened:
            p.get_by_role("link", name="Open running app").click()
        app = opened.value
        app.set_default_timeout(5000)
        app.get_by_label("Destination").fill("Reno")
        app.locator('[name="parcel.address.zip_code"]').fill("89501")
        app.locator('[name="parcel.weight"]').fill("4")
        app.get_by_role("button").click()
        expect(app.locator("#hug-result")).to_contain_text("Reno 89501 4")
        app.close()
        p.get_by_role("button", name="Stop app").click()
        expect(p.locator("#status")).to_have_text("Stopped")

    def test_required_weight_is_invalid_only_after_a_real_rejection(self):
        self.start()
        with (
            server(
                self.project,
                HUG,
                "web",
                "--html",
                NAME,
                "--no-open",
                python=sys.executable,
            ) as url,
            self.browser.new_page(java_script_enabled=False) as app,
        ):
            app.goto(url.geturl())
            submit = app.get_by_role("button", name="Calculate Shipping")
            for surface in (self.preview, app):
                weight = surface.get_by_role("textbox", name="Weight")
                expect(weight).to_have_attribute("inputmode", "decimal")
                expect(weight).to_have_attribute("aria-required", "true")
                expect(
                    surface.locator("[required], :invalid, [aria-invalid=true]")
                ).to_have_count(0)
                expect(surface.get_by_role("checkbox")).not_to_have_attribute(
                    "aria-required", "true"
                )
            expect(self.preview.locator("form")).to_have_count(0)
            submit.click()
            weight = app.get_by_role("textbox", name="Weight")
            expect(weight).to_have_attribute("aria-invalid", "true")
            expect(weight).to_have_attribute("aria-required", "true")
            for draft in ("1,25", "1k2"):
                weight.clear()
                weight.press_sequentially(draft)
                expect(weight).to_have_value(draft)
                submit.click()
                expect(weight).to_have_value(draft)
                expect(weight).to_have_attribute("aria-invalid", "true")
            weight.fill("10")
            submit.click()
            expect(app.locator("#hug-result")).to_have_text("12.5")
            expect(app.locator("[aria-invalid=true], :invalid")).to_have_count(0)
            expect(self.preview.locator("[aria-invalid=true], :invalid")).to_have_count(
                0
            )

    def test_custom_form_identity_guidance_and_live_result(self):
        self.start()
        p, frame = self.page, self.preview
        p.locator('#tree [data-key="@form"]').click()
        p.get_by_label("Form title", exact=True).fill("Parcel studio")
        expect(frame.locator("h1")).to_have_text("Parcel studio")
        expect(p.locator('#tree [data-key="@form"]')).to_have_text("Parcel studio")
        expect(p.locator('#tree [data-key="@button"]')).to_have_text(
            "Calculate Shipping"
        )
        p.locator('#tree [data-key="@result"]').click()
        p.locator("#prop-result_label").fill("Estimated postage")
        p.locator("#prop-result_hint").fill("Rates are in USD. <b>Tax excluded.</b>")
        expect(frame.locator(".result h2")).to_have_text("Estimated postage")
        expect(frame.locator(".result b")).to_have_count(0)
        self.review()
        self.save()
        expected = {
            "title": "Parcel studio",
            "result_label": "Estimated postage",
            "result_hint": "Rates are in USD. <b>Tax excluded.</b>",
        }
        self.assertEqual(tomllib.loads(self.settings.read_text())[NAME], expected)
        p.reload()
        expect(frame.locator(".result h2")).to_have_text("Estimated postage")
        with (
            server(
                self.project,
                HUG,
                "web",
                "--html",
                NAME,
                "--no-open",
                python=sys.executable,
            ) as url,
            self.browser.new_page(java_script_enabled=False) as app,
        ):
            app.goto(url.geturl())
            expect(app).to_have_title("Parcel studio")
            expect(app.locator("h1")).to_have_text("Parcel studio")
            expect(app.locator("nav,body > header,.result")).to_have_count(0)
            app.locator('input[name="weight"]').fill("10")
            app.get_by_role("button", name="Calculate Shipping").click()
            expect(app.locator("#hug-result")).to_have_text("12.5")
            expect(app.locator(".result h2")).to_have_text("Estimated postage")
            expect(app.locator(".result")).to_contain_text(expected["result_hint"])
            expect(app.locator(".result b")).to_have_count(0)
        p.locator('#tree [data-key="@result"]').click()
        p.locator("#reset").click()
        expect(frame.locator(".result h2")).to_have_text("Result")
        p.locator('#tree [data-key="@form"]').click()
        p.locator('[data-prop="title"]').click()
        expect(frame.locator("h1")).to_have_text("Calculate Shipping")
        self.review()
        self.save()
        self.assertEqual(tomllib.loads(self.settings.read_text()), {})
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_spreadsheet_rows_and_result_wrapping_round_trip(self):
        original = (EXAMPLES / "csv_tool/file.py").read_bytes()
        self.source.write_bytes(original + b"\nraise RuntimeError('never import')\n")
        settings = (
            b"# spreadsheet\n[convert_csv.fields.text]\nhint = 'Paste rows' # keep\n"
        )
        self.settings.write_bytes(settings)
        self.start("convert_csv")
        p, frame = self.page, self.preview
        p.locator('#tree [data-key="text"]').click()
        expect(frame.locator('select[name="target"]')).to_have_value("tab")
        rows = p.get_by_role("combobox", name="Visible rows")
        expect(rows).to_have_value("")
        rows.select_option("8")
        area = frame.locator('textarea[name="text"]')
        expect(area).to_have_attribute("rows", "8")
        p.keyboard.press("Control+z")
        expect(frame.locator('input[name="text"]')).to_have_count(1)
        p.keyboard.press("Control+Shift+z")
        expect(area).to_have_attribute("rows", "8")
        p.locator('#tree [data-key="source"]').click()
        expect(rows).to_have_count(0)
        p.locator('#tree [data-key="@result"]').click()
        lines = p.get_by_role("combobox", name="Line wrapping")
        lines.select_option("false")
        result = frame.locator("#hug-result")
        expect(result).to_have_attribute("tabindex", "0")
        expect(result).to_have_css("white-space", "pre")
        p.locator("#sample").fill("001\tNorth\n002\tSouth")
        expect(result).to_have_text("001\tNorth\n002\tSouth", use_inner_text=True)
        self.review()
        diff = p.locator("#body pre")
        expect(diff).to_contain_text("wrap_result = false")
        expect(diff).to_contain_text("rows = 8")
        expect(diff).not_to_contain_text("South")
        self.assertEqual(self.settings.read_bytes(), settings)
        self.save()
        saved = self.settings.read_text()
        self.assertIn("hint = 'Paste rows' # keep", saved)
        self.assertIn("# spreadsheet", saved)
        self.assertNotIn("North", saved)
        data = tomllib.loads(saved)["convert_csv"]
        self.assertIs(data["wrap_result"], False)
        self.assertEqual(data["fields"]["text"]["rows"], 8)
        p.reload()
        expect(area).to_have_attribute("rows", "8")
        p.locator('#tree [data-key="@result"]').click()
        expect(lines).to_have_value("false")
        expect(p.locator("#sample")).to_have_value("")
        p.locator("#reset").click()
        expect(result).not_to_have_attribute("tabindex", "0")
        p.locator('#tree [data-key="text"]').click()
        p.locator('[data-prop="rows"]').click()
        expect(rows).to_have_value("")
        expect(p.locator("#prop-hint")).to_have_value("Paste rows")
        self.review()
        self.save()
        self.assertEqual(
            tomllib.loads(self.settings.read_text()), tomllib.loads(settings.decode())
        )
        self.assertEqual(
            self.source.read_bytes(),
            original + b"\nraise RuntimeError('never import')\n",
        )

    def test_remove_incompatible_height_alone_after_type_change(self):
        original = b"def quote(item: str, other: int): pass\n"
        self.source.write_bytes(original)
        settings = b"[quote]\nwrap_result=false\norder=['other','item']\n[quote.fields.item]\nlabel='Details'\nrows=8\n"
        self.settings.write_bytes(settings)
        self.start("quote")
        p = self.page
        expect(self.preview.locator("textarea")).to_have_attribute("rows", "8")
        changed = original.replace(b"item: str", b"item: int")
        self.source.write_bytes(changed)
        choice = p.get_by_role("combobox", name="item · rows")
        expect(choice).to_have_value("")
        choice.select_option(label="Remove incompatible row count")
        p.get_by_role("combobox", name="Saved order").select_option("remap")
        self.review()
        expect(p.locator("#body pre")).to_contain_text("-rows=8")
        expect(self.preview.locator("textarea")).to_have_count(0)
        self.assertEqual(self.settings.read_bytes(), settings)
        self.save()
        self.assertEqual(self.settings.read_bytes(), settings.replace(b"rows=8\n", b""))
        self.assertEqual(self.source.read_bytes(), changed)

    def test_canvas_reveals_distant_layer_without_stealing_focus(self):
        fields = ", ".join(f"parcel_{i}: str" for i in range(80))
        self.source.write_text(f"def parcels({fields}): pass\n")
        self.start("parcels")
        p = self.page
        for key in ("parcel_79", "parcel_0"):
            self.preview.locator(f'[data-key="{key}"]').click()
            row = p.locator(f'#tree [data-key="{key}"]')
            expect(row).to_have_attribute("aria-current", "true")
            expect(row).to_be_in_viewport(ratio=0.98)
            expect(row).not_to_be_focused()
        expect(p.locator("#undo")).to_be_disabled()
        self.assertFalse(self.settings.exists())

    def test_layers_parent_child_and_filtered_keyboard_navigation(self):
        source = BOARD.replace(
            b"        composer,",
            b'        hug.row(hug.column(composer), hug.text("Share")),',
        )
        p = self.open_board(source)
        root = p.locator('#tree [data-key="0"]')
        root.focus()
        for key, address in (
            ("ArrowRight", "0.0"),
            ("ArrowDown", "0.1"),
            ("ArrowRight", "0.1.0"),
            ("ArrowRight", "0.1.0.0"),
            ("ArrowLeft", "0.1.0"),
            ("ArrowLeft", "0.1"),
            ("End", "0.2"),
            ("Home", "0"),
        ):
            p.keyboard.press(key)
            row = p.locator(f'#tree [data-key="{address}"]')
            expect(row).to_be_focused()
            expect(row).to_have_attribute("aria-current", "true")
            expect(self.preview.locator("[data-selected]")).to_have_attribute(
                "data-key", address
            )
        p.locator("#filter").fill("create_post")
        expect(p.locator("#tree button")).to_have_count(1)
        p.locator("#tree button").press("ArrowLeft")
        expect(p.locator('#tree [data-key="0.1.0"]')).to_be_focused()
        expect(p.locator("#filter")).to_have_value("")
        expect(p.locator("#undo")).to_be_disabled()
        self.assertEqual(self.source.read_bytes(), source)

    def test_large_form_retains_layer_nodes_for_edits_and_history(self):
        fields = ", ".join(f"parcel_{i}: str" for i in range(1000))
        source = f"def parcels({fields}): pass\n".encode()
        self.source.write_bytes(source)
        self.start("parcels")
        p = self.page
        rows = p.locator("#tree button")
        expect(rows).to_have_count(1003)
        last = p.locator('#tree [data-key="parcel_999"]')
        last.click()
        p.evaluate(
            "window.beforeEdit = Array.from(document.querySelectorAll('#tree button'))"
        )
        label = p.locator("#prop-label")
        original = label.input_value()
        label.fill("Last parcel")
        expect(last).to_have_text("Last parcel")
        p.keyboard.press("Control+z")
        expect(last).to_have_text(original)
        p.keyboard.press("Control+Shift+z")
        expect(last).to_have_text("Last parcel")
        self.assertTrue(
            p.evaluate(
                "() => { const now = document.querySelectorAll('#tree button'); return beforeEdit.every((node,i)=>node === now[i]); }"
            )
        )
        p.locator("#filter").fill("last parcel")
        expect(rows).to_have_count(1)
        last.press("Enter")
        expect(rows).to_have_count(1003)
        expect(p.locator("#tree [aria-current=true]")).to_have_text("Last parcel")
        last.press("Alt+ArrowUp")
        expect(rows.nth(1000)).to_have_text("Last parcel")
        p.keyboard.press("Control+z")
        expect(rows.nth(1001)).to_have_text("Last parcel")
        self.assertEqual(self.source.read_bytes(), source)
        self.assertFalse(self.settings.exists())

    def test_local_guide_preserves_draft_and_focus(self):
        self.start()
        p = self.page
        p.locator("#prop-label").fill("Package mass")
        axe = os.environ.get("HUG_AXE_JS")
        if axe:
            p.evaluate(Path(axe).read_text(encoding="utf-8"))
        for width in (1440, 320):
            p.set_viewport_size({"width": width, "height": 720})
            guide = p.locator("#guide")
            guide.focus()
            p.keyboard.press("Enter")
            dialog = p.get_by_role("dialog", name="Using hug studio")
            expect(dialog).to_be_visible()
            dialog.locator("summary").first.focus()
            p.keyboard.press("Space")
            expect(
                dialog.get_by_text("Review changes shows", exact=False)
            ).to_be_visible()
            self.assertTrue(dialog.evaluate("d=>d.scrollWidth<=d.clientWidth"))
            if axe:
                self.assertEqual(
                    p.evaluate("async()=> (await axe.run()).violations.map(v=>v.id)"),
                    [],
                )
            p.keyboard.press("Escape")
            expect(guide).to_be_focused()
            expect(p.locator("#prop-label")).to_have_value("Package mass")
        self.assertFalse(list(self.project.glob("*.hug.toml")))

    def test_keyboard_review_and_restore(self):
        self.start()
        p = self.page
        # Begin with the skip link and reach the label using only the keyboard.
        p.keyboard.press("Tab")
        expect(p.locator(".skip")).to_be_focused()
        p.keyboard.press("Enter")
        p.keyboard.press("Tab")
        label = p.locator("#prop-label")
        expect(label).to_be_focused()
        p.keyboard.press("End")
        p.keyboard.type(" (kg)")
        p.keyboard.press("Control+z")
        expect(label).to_have_value("Weight")
        p.keyboard.press("Control+Shift+z")
        expect(label).to_have_value("Weight (kg)")
        p.keyboard.press("Tab")
        expect(p.locator("#prop-hint")).to_be_focused()
        p.keyboard.type("With packaging")
        p.keyboard.press("Tab")
        p.keyboard.press("Enter")
        current = p.locator("#tree [aria-current=true]")
        expect(current).to_have_text("Weight (kg)")
        expect(current).to_be_focused()
        p.keyboard.press("Alt+ArrowUp")
        p.keyboard.press("Control+z")
        p.keyboard.press("ArrowDown")
        p.keyboard.press("Enter")
        # All fields still exist and the active selection moved to submit.
        expect(p.locator("#prop-button")).to_be_visible()
        expect(p.locator("#prop-button")).to_be_focused()
        p.keyboard.press("Control+a")
        p.keyboard.type("Get quote")
        self.review()
        self.assertFalse(self.settings.exists())
        expect(p.locator("#body pre")).to_contain_text('button = "Get quote"')
        p.keyboard.press("Tab")
        p.keyboard.press("Enter")
        expect(p.locator("#status")).to_have_text("Saved")
        values = tomllib.loads(self.settings.read_text())[NAME]
        self.assertEqual(values["order"], ["international", "weight"])
        self.assertEqual(values["fields"]["weight"]["hint"], "With packaging")
        self.assertEqual(self.source.read_bytes(), self.original)
        p.reload()
        expect(p.locator("#prop-label")).to_have_value("Weight (kg)")
        p.locator('[data-key="@form"]').click()
        p.locator("#reset").click()
        self.review()
        self.save()
        self.assertEqual(tomllib.loads(self.settings.read_text()), {})
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_canvas_drag_and_synthetic_examples_stay_local(self):
        self.source.write_bytes(TRIPWIRE)
        self.start()
        p, frame = self.page, self.preview
        frame.locator('[data-key="international"]').click()
        expect(p.locator("#properties")).to_contain_text("Checkbox")
        frame.locator('[data-key="@button"]').click(force=True)
        expect(p.locator("#prop-button")).to_be_visible()
        p.locator('[data-key="weight"]').drag_to(
            p.locator('[data-key="international"]')
        )
        expect(frame.locator(".preview-fields > div").first).to_have_attribute(
            "data-key", "international"
        )
        p.locator("#try").click()
        box = frame.get_by_role("textbox")
        box.fill("7.25")
        box.press("Enter")
        frame.get_by_role("checkbox").check()
        frame.get_by_role("checkbox").press("Escape")
        expect(p.locator("#design")).to_be_focused()
        p.locator('[data-key="@result"]').click()
        p.locator("#sample").fill("<b>example only</b>")
        expect(frame.locator("#hug-result")).to_have_text("<b>example only</b>")
        p.locator('[data-key="weight"]').click()
        p.locator("#prop-label").fill("<img src=/leak>")
        expect(frame.locator(".preview-fields")).to_contain_text("<img src=/leak>")
        expect(box).to_have_value("7.25")
        expect(frame.get_by_role("checkbox")).to_be_checked()
        self.review()
        expect(p.locator("#body pre")).not_to_contain_text("example only")
        self.save()
        self.assertNotIn("7.25", self.settings.read_text())
        self.assertEqual(self.source.read_bytes(), TRIPWIRE)
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def new_function_dialog(self):
        p = self.page
        p.locator("#project").press("Enter")
        p.get_by_role("button", name="New function").press("Enter")
        dialog = p.get_by_role("dialog", name="New function", exact=True)
        expect(dialog.get_by_label("Python file")).to_be_focused()
        expect(dialog.get_by_role("button", name="Review function")).to_be_enabled()
        return dialog

    def load_shipping_example(self, label):
        p = self.page
        p.locator("#try").click()
        picker = p.get_by_role("combobox", name="Source example")
        picker.select_option(label=label)
        p.get_by_role("button", name="Load example").press("Enter")
        expect(self.preview.locator("[data-expectation]")).to_contain_text(label)
        return picker.input_value()

    def test_draft_example_is_explicit_and_never_supplies_defaults(self):
        from test_examples_runtime import SHIPPING
        from test_stub_runtime import SIGNATURE, SOURCE

        self.source.write_bytes(SHIPPING)
        self.start()
        p = self.page
        requests = []
        p.on(
            "request",
            lambda r: (
                requests.append(r.post_data_json) if r.url.endswith("/api") else None
            ),
        )
        dialog = self.new_function_dialog()
        use = dialog.get_by_role("button", name="Use loaded example")
        expect(use).to_have_count(0)
        p.keyboard.press("Escape")
        entry = self.load_shipping_example("International")
        self.new_function_dialog()
        frame = p.frame_locator('iframe[title="Proposed function preview"]')
        expected = frame.locator("[data-expectation]")
        source = dialog.locator(".signature-preview pre")
        expect(source).to_have_text(SOURCE)
        expect(use).to_be_enabled()
        expect(dialog.locator("iframe")).to_have_attribute("sandbox", "")
        self.assertNotIn("stubexample", [r["op"] for r in requests])
        use.press("Enter")
        clear = dialog.get_by_role("button", name="Clear draft example")
        expect(clear).to_be_focused()
        expect(expected).to_contain_text(
            "Original example · Expected return · International"
        )
        expect(expected.locator("pre")).to_have_text("45")
        expect(frame.locator('[name="weight"]')).to_have_value("10")
        expect(frame.locator('[name="international"]')).to_be_checked()
        expect(frame.locator("form, script, [href]")).to_have_count(0)
        expect(frame.get_by_role("button")).to_be_disabled()
        expect(source).to_have_text(SOURCE)
        loaded = next(r for r in requests if r["op"] == "examplepreview")
        self.assertEqual(loaded["id"], entry)
        self.assertEqual(
            [r for r in requests if r["op"] == "stubexample"],
            [{**loaded, "op": "stubexample", "signature": SIGNATURE}],
        )
        clear.press("Space")
        expect(use).to_be_focused()
        expect(frame.locator("#hug-result")).to_be_visible()
        use.press("Enter")
        expect(expected).to_be_visible()
        dialog.get_by_role("button", name="Review function").press("Enter")
        diff = p.locator("#body pre")
        expect(diff).to_contain_text("international: bool = False")
        expect(diff).not_to_contain_text("weight: float =")
        expect(diff).not_to_contain_text("International")
        p.get_by_role("button", name="Back to inputs").press("Enter")
        expect(source).to_have_text(SOURCE)
        expect(frame.locator("#hug-result")).to_be_visible()
        expect(expected).to_have_count(0)
        use.press("Enter")
        expect(expected).to_be_visible()
        p.keyboard.press("Escape")
        expect(p.locator(".function-example[srcdoc]")).to_have_count(0)
        expect(self.preview.locator("[data-expectation] pre")).to_have_text("45")
        for request in requests:
            if request["op"] == "stub":
                self.assertIn(request["mode"], ("preview", "review"))
                self.assertEqual(request["signature"], SIGNATURE)
            self.assertNotIn(request["op"], ("exampletest", "run", "save"))
        self.assertEqual(
            {f: f.read_bytes() for f in self.project.iterdir()}, {self.source: SHIPPING}
        )

    def test_draft_example_omissions_pairing_incompatible_and_stale(self):
        from test_examples_runtime import SHIPPING

        self.source.write_bytes(SHIPPING)
        self.start()
        p = self.page
        self.load_shipping_example("Negative weight")
        dialog = self.new_function_dialog()
        frame = p.frame_locator('iframe[title="Proposed function preview"]')
        use = dialog.get_by_role("button", name="Use loaded example")
        use.press("Enter")
        expected = frame.locator("[data-expectation]")
        expect(expected).to_contain_text("Original example · Expected exception")
        expect(expected).to_contain_text("Omitted inputs · international")
        expect(expected.locator("pre")).to_have_text("ValueError")
        pair = dialog.get_by_label("Create a page for this function")
        pair.check()
        expect(
            dialog.get_by_role("button", name="Review function and page")
        ).to_be_enabled()
        expect(use).to_have_count(0)
        expect(dialog.get_by_role("button", name="Clear draft example")).to_have_count(
            0
        )
        pair.uncheck()
        expect(use).to_be_enabled()
        expect(frame.locator("#hug-result")).to_be_visible()
        name = dialog.get_by_role("group", name="Input 1").get_by_label("Input name")
        name.fill("mass")
        use.click()
        warning = dialog.locator(".signature-preview .warning")
        expect(warning).to_contain_text("does not fit")
        expect(expected).to_have_count(0)
        expect(dialog.get_by_role("button", name="Review function")).to_be_enabled()
        name.fill("weight")
        expect(use).to_be_enabled()
        self.source.write_bytes(SHIPPING + b"\n")
        use.press("Enter")
        expect(warning).to_be_visible()
        expect(expected).to_have_count(0)
        expect(dialog.locator(".signature-preview pre")).to_contain_text(
            "weight: float,"
        )
        self.assertEqual(
            {f: f.read_bytes() for f in self.project.iterdir()},
            {self.source: SHIPPING + b"\n"},
        )

    def test_draft_example_keeps_markup_literal_and_omitted_choices_blank(self):
        source = b"""import hug
from pathlib import Path
Path("imported").touch()
@hug.example(weight='<img src="sample">').named("Markup").returns("</pre><img src=sample>")
def calculate_shipping(weight: str):
    Path("called").touch()
"""
        self.source.write_bytes(source)
        self.start()
        self.load_shipping_example("Markup")
        dialog = self.new_function_dialog()
        dialog.get_by_role("group", name="Input 1").get_by_label(
            "Python type"
        ).select_option("str")
        dialog.get_by_label("Return type").select_option("str")
        choice = dialog.get_by_role("group", name="Input 2")
        choice.get_by_label("Input name").fill("delivery")
        choice.get_by_label("Python type").select_option("str")
        choice.get_by_role("textbox", name="Choices").fill("regular\nexpress")
        choice.get_by_role("combobox", name="Default value").select_option("express")
        dialog.get_by_role("button", name="Use loaded example").press("Enter")
        frame = self.page.frame_locator('iframe[title="Proposed function preview"]')
        expected = frame.locator("[data-expectation]")
        expect(expected).to_contain_text("Omitted inputs · delivery")
        expect(expected.locator("pre")).to_have_text('"</pre><img src=sample>"')
        expect(frame.locator('[name="weight"]')).to_have_value('<img src="sample">')
        expect(frame.locator('[name="delivery"]')).to_have_value("")
        expect(frame.locator("img, form, script, [href]")).to_have_count(0)
        expect(dialog.locator(".signature-preview pre")).to_contain_text('= "express"')
        self.assertEqual(
            {f: f.read_bytes() for f in self.project.iterdir()}, {self.source: source}
        )

    def test_draft_example_discards_late_replies_after_edits_and_dismissal(self):
        from test_examples_runtime import SHIPPING

        self.source.write_bytes(SHIPPING)
        self.start()
        p = self.page
        self.load_shipping_example("International")
        dialog = self.new_function_dialog()
        pending = []

        def hold(route):
            if route.request.post_data_json["op"] == "stubexample":
                pending.append(route)
            else:
                route.continue_()

        p.route("**/api", hold)
        for edit in (True, False):
            with p.expect_request(
                lambda r: (
                    r.url.endswith("/api") and r.post_data_json["op"] == "stubexample"
                )
            ):
                dialog.get_by_role("button", name="Use loaded example").press("Enter")
            if edit:
                dialog.get_by_label("Function name").fill("estimate")
            else:
                p.keyboard.press("Escape")
                self.new_function_dialog()
            held = pending.pop()
            with p.expect_response(
                lambda r, route=held: r.request == route.request
            ) as response:
                held.continue_()
            response.value.finished()
            frame = p.frame_locator('iframe[title="Proposed function preview"]')
            expect(frame.locator("h1")).to_have_text(
                "Estimate" if edit else "Calculate Shipping"
            )
            expect(frame.locator("#hug-result")).to_be_visible()
            expect(
                dialog.get_by_role("button", name="Use loaded example")
            ).to_be_enabled()
        self.assertEqual(
            {f: f.read_bytes() for f in self.project.iterdir()}, {self.source: SHIPPING}
        )

    def test_named_examples_are_inert_and_replace_only_confirmed_inputs(self):
        import json

        from test_examples_runtime import SHIPPING, ZERO

        self.source.write_bytes(SHIPPING)
        companion = self.source.with_suffix(".calculate_shipping.examples.json")
        companion.write_text(json.dumps({"version": 1, "cases": [ZERO]}))
        original = {path: path.read_bytes() for path in self.project.iterdir()}
        self.start()
        p, frame = self.page, self.preview
        p.locator("#prop-label").fill("Parcel weight")
        weight = frame.get_by_role("textbox", name="Parcel weight")
        expect(weight).to_be_visible()
        requests = []
        p.on(
            "request",
            lambda req: (
                requests.append(req.post_data_json)
                if req.url.endswith("/api")
                else None
            ),
        )
        p.locator("#try").click()
        picker = p.get_by_role("combobox", name="Source example")
        load = p.get_by_role("button", name="Load example")
        expected = frame.locator("[data-expectation]")
        international = frame.get_by_role("checkbox", name="International")
        expect(picker.locator("option")).to_have_count(5)
        picker.select_option(label="Negative weight")
        expect(p.locator("#properties")).to_contain_text("decorator · line")
        expect(expected).to_have_count(0)
        weight.fill("7,5")
        load.press("Enter")
        expect(p.get_by_role("button", name="Keep inputs")).to_be_focused()
        p.keyboard.press("Escape")
        expect(weight).to_have_value("7,5")
        expect(load).to_be_enabled()
        self.assertNotIn("examplepreview", [r["op"] for r in requests])
        picker.select_option(label="International")
        load.click()
        p.get_by_role("button", name="Replace inputs").click()
        expect(expected).to_contain_text("Expected return · International")
        expect(expected.locator("pre")).to_have_text("45")
        expect(load).to_be_enabled()
        expect(weight).to_have_value("10")
        expect(international).to_be_checked()
        expect(frame.locator("#hug-result")).to_be_hidden()
        state = p.get_by_role("combobox", name="Preview state")
        state.select_option("busy")
        expect(frame.locator("[data-example]")).to_contain_text(
            "Temporarily unavailable"
        )
        expect(expected).to_have_count(0)
        state.select_option("")
        expect(expected.locator("pre")).to_have_text("45")
        picker.select_option(label="Empty parcel")
        expect(expected).to_have_count(0)
        expect(p.locator("#properties")).to_contain_text("companion")
        load.click()
        expect(expected.locator("pre")).to_have_text("0")
        expect(weight).to_have_value("0")
        expect(international).not_to_be_checked()
        expect(expected).not_to_contain_text("Omitted")
        picker.select_option(label="Negative weight")
        load.click()
        expect(weight).to_have_value("-1")
        expect(expected).to_contain_text("Expected exception")
        expect(expected.locator("pre")).to_have_text("ValueError")
        expect(expected).to_contain_text("Omitted inputs · international")
        picker.select_option(label="Try a small parcel")
        load.click()
        expect(weight).to_have_value("2")
        expect(expected).to_contain_text("No expectation supplied")
        picker.select_option(index=3)
        expect(p.locator("#properties")).to_contain_text("doctest · line")
        load.click()
        expect(expected.locator("pre")).to_have_text("12.5")
        weight.fill("22")
        weight.press("Enter")
        expect(expected).to_have_count(0)
        expect(frame.locator("form, script, [href]")).to_have_count(0)
        p.locator("#design").click()
        expect(p.locator("#prop-label")).to_have_value("Parcel weight")
        self.review()
        expect(p.locator("#body pre")).not_to_contain_text("12.5")
        expect(p.locator("#body pre")).to_contain_text("Parcel weight")
        for req in requests:
            self.assertNotIn(req["op"], ("runreview", "run", "save"))
            if req["op"] == "examplepreview":
                self.assertEqual(set(req), {"op", "target", "revision", "id"})
        self.assertEqual(original, {p: p.read_bytes() for p in self.project.iterdir()})

    def test_source_examples_preserve_scalar_distinctions_and_plain_text(self):
        source = b"""import hug
from pathlib import Path
Path("imported").touch()

@hug.example(note="<img src=sample>", accepted=False, count=None).named("Markup").returns("<b>literal</b>")
@hug.example(note="", accepted=True, count=0).named("Blank").returns(False)
@hug.example(note="A", accepted=False).named("Missing").returns(None)
@hug.example(note="B", accepted=True).named("Empty result").returns("")
def annotate(note: str, accepted: bool, count: int | None = None):
    Path("called").touch()
"""
        self.source.write_bytes(source)
        self.start("annotate")
        p, frame = self.page, self.preview
        p.locator("#try").click()
        picker = p.get_by_role("combobox", name="Source example")
        expect(picker.locator("option")).to_have_count(4)
        expected = frame.locator("[data-expectation]")
        note = frame.locator('[name="note"]')
        accepted = frame.locator('[name="accepted"]')
        count = frame.locator('[name="count"]')
        null = frame.locator('[name="_hug_null.count"]')
        load = p.get_by_role("button", name="Load example")
        load.press("Enter")
        expect(expected.locator("pre")).to_have_text('"<b>literal</b>"')
        expect(load).to_be_focused()
        expect(note).to_have_value("<img src=sample>")
        expect(accepted).to_have_value("false")
        expect(null).to_be_checked()
        expect(count).to_have_value("")
        expect(frame.locator("img, script, [data-expectation] b")).to_have_count(0)
        picker.select_option(label="Blank")
        load.click()
        expect(expected.locator("pre")).to_have_text("false")
        expect(note).to_have_value("")
        expect(accepted).to_have_value("true")
        expect(count).to_have_value("0")
        expect(null).not_to_be_checked()
        picker.select_option(label="Missing")
        load.click()
        expect(expected.locator("pre")).to_have_text("null")
        expect(expected).to_contain_text("Omitted inputs · count")
        expect(null).not_to_be_checked()
        expect(count).to_have_value("")
        picker.select_option(label="Empty result")
        load.click()
        expect(expected.locator("pre")).to_have_text('""')
        p.get_by_role("button", name="Clear example").click()
        expect(note).to_have_value("Example")
        expect(frame.locator("#hug-result")).to_be_visible()
        expect(expected).to_have_count(0)
        self.assertEqual(self.source.read_bytes(), source)
        self.source.write_bytes(
            source.replace(
                b"def annotate(",
                b'@hug.example(secret="REJECTED-CANARY").named("Rejected")\ndef annotate(',
            )
        )
        expect(p.locator("#properties")).to_contain_text("Unavailable examples")
        expect(p.locator("body")).not_to_contain_text("REJECTED-CANARY")
        expect(picker).to_have_count(0)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_example_reply_cannot_overwrite_newer_edits_or_selection(self):
        from test_examples_runtime import SHIPPING

        self.source.write_bytes(SHIPPING)
        self.start()
        p = self.page
        pending = []

        def hold(route):
            if route.request.post_data_json["op"] == "examplepreview":
                pending.append(route)
            else:
                route.continue_()

        p.route("**/api", hold)
        p.locator("#try").click()
        picker = p.get_by_role("combobox", name="Source example")
        weight = self.preview.locator('[name="weight"]')
        for switch in (True, False):
            with p.expect_request(
                lambda r: (
                    r.url.endswith("/api")
                    and r.post_data_json["op"] == "examplepreview"
                )
            ):
                p.get_by_role("button", name="Load example").click()
            if switch:
                picker.select_option(label="Negative weight")
            else:
                weight.fill("8.25")
            request = pending.pop()
            with p.expect_response(
                lambda response, held=request: response.request == held.request
            ) as reply:
                request.continue_()
            reply.value.finished()
            if not switch:
                expect(p.locator("#properties")).to_contain_text("preview changed")
                expect(weight).to_have_value("8.25")
            expect(self.preview.locator("[data-expectation]")).to_have_count(0)
        p.unroute("**/api", hold)
        retry = p.get_by_role("button", name="Load example")
        expect(retry).to_be_enabled()
        retry.click()
        p.get_by_role("button", name="Replace inputs").click()
        expect(weight).to_have_value("-1")
        expect(self.preview.locator("[data-expectation]")).to_contain_text("ValueError")
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_companion_change_alone_reloads_or_conflicts_with_design_draft(self):
        import json

        from test_examples_runtime import SHIPPING, ZERO

        self.source.write_bytes(SHIPPING)
        companion = self.source.with_suffix(".calculate_shipping.examples.json")
        self.start()
        p = self.page
        p.locator("#try").click()
        picker = p.get_by_role("combobox", name="Source example")
        expect(picker.locator("option")).to_have_count(4)
        weight = self.preview.locator('[name="weight"]')
        weight.fill("6.25")
        companion.write_text(json.dumps({"version": 1, "cases": [ZERO]}))
        expect(picker.locator("option")).to_have_count(5)
        expect(weight).to_have_value("6.25")
        expect(weight).to_be_focused()
        picker.select_option(label="Empty parcel")
        p.get_by_role("button", name="Load example").click()
        p.get_by_role("button", name="Replace inputs").click()
        expect(weight).to_have_value("0")
        companion.write_text(json.dumps({"version": 1, "cases": []}))
        expect(picker.locator("option")).to_have_count(4)
        expect(weight).to_have_value("10")
        expect(self.preview.locator("[data-expectation]")).to_have_count(0)
        p.locator("#design").click()
        p.locator("#prop-label").fill("Unsaved weight")
        expect(self.preview.get_by_label("Unsaved weight")).to_be_visible()
        companion.write_text(json.dumps({"version": 1, "cases": [ZERO]}))
        expect(p.locator("#compare")).to_be_visible()
        expect(p.locator("#prop-label")).to_have_value("Unsaved weight")
        self.assertFalse(self.settings.exists())
        self.assertEqual(self.source.read_bytes(), SHIPPING)
        self.assertCountEqual(self.project.iterdir(), [self.source, companion])

    def approve_example(self, action="Save example"):
        dialog = self.page.get_by_role("dialog")
        diff = dialog.get_by_role("region", name="Proposed changes")
        expect(diff).to_contain_text(".examples.json")
        commit = dialog.get_by_role("button", name=action, exact=True)
        expect(commit).to_be_disabled()
        dialog.get_by_role("checkbox", name="I checked the change").check()
        commit.click()
        expect(dialog).to_be_hidden()

    def test_repair_example_moves_a_saved_input_only_after_review(self):
        import json

        from test_examples_runtime import ZERO

        path = self.source.with_suffix(".calculate_shipping.examples.json")
        stale = ZERO | {"inputs": {"mass": 0, "international": False}}
        original = json.dumps({"version": 1, "cases": [stale]})
        path.write_text(original)
        self.start()
        page = self.page
        page.locator("#try").click()
        panel = page.locator("#properties")
        dialog = page.get_by_role("dialog")
        expect(panel.get_by_role("button", name="Load example")).to_have_count(0)
        panel.get_by_role("button", name="Repair example inputs").click()
        choose = dialog.get_by_label("Move mass to")
        expect(choose).to_have_value("")
        review = dialog.get_by_role("button", name="Review example")
        review.click()
        expect(dialog.get_by_role("alert")).to_contain_text("required field")
        choose.select_option("weight")
        review.click()
        diff = dialog.get_by_role("region", name="Proposed changes")
        expect(diff).to_contain_text('"mass": 0')
        expect(diff).to_contain_text('"weight": 0')
        self.assertEqual(path.read_text(), original)
        self.approve_example()
        self.assertEqual(json.loads(path.read_text())["cases"], [ZERO])
        panel.get_by_role("button", name="Undo example change").click()
        self.approve_example("Undo example change")
        self.assertEqual(path.read_text(), original)
        panel.get_by_role("button", name="Redo example change").click()
        self.approve_example("Redo example change")
        self.assertEqual(json.loads(path.read_text())["cases"], [ZERO])
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_capture_distinguishes_empty_choice_from_literal_caption(self):
        self.source.write_text(
            "from typing import Literal\n"
            'def home(status: Literal["", "(empty text)", "paid"]):\n'
            "    return status\n",
            encoding="utf-8",
        )
        self.start("home")
        self.page.locator("#try").click()
        preview = self.preview.locator('select[name="status"]')
        preview.select_option(value="(empty text)")
        self.page.get_by_role("button", name="New example").click()
        dialog = self.page.get_by_role("dialog")
        dialog.get_by_role("button", name="Use preview inputs").click()
        choices = dialog.locator("select").filter(has_text="paid")
        expect(choices.locator("option")).to_have_text(
            ["Choose a value", '""', '"(empty text)"', '"paid"']
        )
        expect(choices).to_have_value("1")
        dialog.get_by_role("button", name="Cancel").click()
        preview.select_option(index=1)
        self.page.get_by_role("button", name="New example").click()
        dialog.get_by_role("button", name="Use preview inputs").click()
        expect(choices).to_have_value("0")

    def test_review_capture_edit_delete_and_reverse_companion_example(self):
        import json

        from test_examples_runtime import SHIPPING, ZERO

        self.source.write_bytes(SHIPPING)
        companion = self.source.with_suffix(".calculate_shipping.examples.json")
        self.start()
        p = self.page
        p.locator("#prop-label").fill("Unsaved parcel weight")
        weight = self.preview.get_by_role("textbox", name="Unsaved parcel weight")
        expect(weight).to_be_visible()
        p.locator("#try").click()
        weight.fill("0")
        actions = p.locator("#properties")
        dialog = p.get_by_role("dialog")
        edit = actions.get_by_role("button", name="Edit example")
        remove = actions.get_by_role("button", name="Delete example")
        expect(edit).to_have_count(0)
        expect(remove).to_have_count(0)
        actions.get_by_role("button", name="New example").press("Enter")
        case_id = dialog.get_by_label("Example ID")
        name = dialog.get_by_label("Example name")
        expect(case_id).to_be_focused()
        p.set_viewport_size({"width": 320, "height": 740})
        self.assertTrue(dialog.evaluate("node=>node.scrollWidth<=node.clientWidth"))
        case_id.fill("zero")
        name.fill("Empty parcel")
        dialog.get_by_role("button", name="Use preview inputs").click()
        expect(dialog.get_by_label("weight · float")).to_have_value("0")
        expect(dialog.get_by_label("international input")).to_have_value("value")
        outcome = dialog.get_by_label("Expected outcome")
        expect(outcome).to_have_value("")
        review = dialog.get_by_role("button", name="Review example")
        review.click()
        expect(dialog.get_by_role("alert")).to_contain_text("expected outcome")
        outcome.select_option("number")
        result = dialog.get_by_role("textbox", name="Expected value")
        result.fill("0")
        with p.expect_response(
            lambda r: (
                r.url.endswith("/api")
                and r.request.post_data_json["op"] == "examplechange"
            )
        ) as response:
            review.click()
        diff = dialog.get_by_role("region", name="Proposed changes")
        expect(diff).to_contain_text(companion.name)
        self.assertEqual(diff.inner_text(), response.value.json()["diff"].rstrip("\n"))
        self.assertTrue(dialog.evaluate("node=>node.scrollWidth<=node.clientWidth"))
        p.set_viewport_size({"width": 1440, "height": 940})
        expect(diff).to_contain_text('"international": false')
        self.assertFalse(companion.exists())
        dialog.get_by_role("button", name="Back to inputs").click()
        expect(result).to_have_value("0")
        expect(name).to_have_value("Empty parcel")
        review.click()
        self.approve_example()
        first = companion.read_bytes()
        self.assertEqual(json.loads(first), {"version": 1, "cases": [ZERO]})
        expect(weight).to_have_value("0")
        edit.click()
        expect(case_id).not_to_be_editable()
        expect(case_id).to_have_value("zero")
        expect(result).to_have_value("0")
        name.fill("Zero weight")
        review.click()
        expect(diff).to_contain_text("Zero weight")
        self.assertEqual(companion.read_bytes(), first)
        self.approve_example()
        second = companion.read_bytes()
        self.assertEqual(json.loads(second)["cases"], [ZERO | {"name": "Zero weight"}])
        remove.click()
        expect(dialog).to_contain_text("removes the companion file")
        self.assertEqual(companion.read_bytes(), second)
        self.approve_example("Delete example")
        self.assertFalse(companion.exists())
        for action, expected in (("Undo", second), ("Redo", None)):
            label = action + " example change"
            actions.get_by_role("button", name=label).click()
            expect(diff).to_contain_text("Zero weight")
            self.approve_example(label)
            self.assertEqual(
                companion.read_bytes() if companion.exists() else None, expected
            )
        p.locator("#design").click()
        expect(p.locator("#prop-label")).to_have_value("Unsaved parcel weight")
        expect(p.locator("#undo")).to_be_enabled()
        p.locator("#undo").click()
        expect(p.locator("#prop-label")).to_have_value("Weight")
        self.assertEqual(self.source.read_bytes(), SHIPPING)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_companion_authors_scalar_values_without_guessing_defaults(self):
        import json

        source = b"""from pathlib import Path
from typing import Literal
Path("imported").touch()

def pair(note: str, active: bool, urgent: bool | None, count: int | None = None, label: Literal["true", "false"] = "true"):
    Path("called").touch()
"""
        self.source.write_bytes(source)
        companion = self.source.with_suffix(".pair.examples.json")
        self.start("pair")
        p = self.page
        p.locator("#try").click()
        p.get_by_role("button", name="New example").click()
        dialog = p.get_by_role("dialog")
        dialog.get_by_label("Example ID").fill("empty")
        dialog.get_by_label("active · bool").select_option(label="false")
        expect(dialog.get_by_label("urgent input")).to_have_value("value")
        dialog.get_by_label("urgent input").select_option("null")
        expect(dialog.get_by_label("count input")).to_have_value("omit")
        dialog.get_by_label("count input").select_option("null")
        outcome = dialog.get_by_label("Expected outcome")
        outcome.select_option("text")
        review = dialog.get_by_role("button", name="Review example")
        review.click()
        self.approve_example()
        case = json.loads(companion.read_text())["cases"][0]
        self.assertEqual(
            case["inputs"], {"note": "", "active": False, "urgent": None, "count": None}
        )
        self.assertEqual(case["expectation"], {"kind": "returns", "value": ""})
        edit = p.get_by_role("button", name="Edit example")
        edit.click()
        expect(dialog.get_by_label("count input")).to_have_value("null")
        expect(dialog.get_by_label("label input")).to_have_value("omit")
        dialog.get_by_label("count input").select_option("value")
        dialog.get_by_label("count · int").fill("0")
        dialog.get_by_label("label input").select_option("value")
        dialog.get_by_label("label · Literal").select_option(label='"false"')
        for kind, expected in (
            ("boolean", {"kind": "returns", "value": False}),
            ("null", {"kind": "returns", "value": None}),
            ("raises", {"kind": "raises", "value": "ValueError"}),
            ("input", {"kind": "input"}),
        ):
            outcome.select_option(kind)
            if kind == "boolean":
                dialog.get_by_role("combobox", name="Expected value").select_option(
                    label="false"
                )
            elif kind == "raises":
                dialog.get_by_label("Exception type").fill("ValueError")
            review.click()
            self.approve_example()
            case = json.loads(companion.read_text())["cases"][0]
            self.assertEqual(case["expectation"], expected)
            self.assertEqual(
                case["inputs"],
                {
                    "note": "",
                    "active": False,
                    "urgent": None,
                    "count": 0,
                    "label": "false",
                },
            )
            if kind != "input":
                edit.click()
        self.assertEqual(self.source.read_bytes(), source)
        self.assertCountEqual(self.project.iterdir(), [self.source, companion])

    def test_companion_review_rejects_unsafe_numbers_duplicates_and_stale_save(self):
        import json

        from test_examples_runtime import SHIPPING, ZERO

        self.source.write_bytes(SHIPPING)
        companion = self.source.with_suffix(".calculate_shipping.examples.json")
        self.start()
        p = self.page
        p.locator("#try").click()
        p.get_by_role("button", name="New example").click()
        dialog = p.get_by_role("dialog")
        dialog.get_by_label("Example ID").fill("zero")
        dialog.get_by_label("Expected outcome").select_option("input")
        field = dialog.get_by_label("weight · float")
        review = dialog.get_by_role("button", name="Review example")
        alert = dialog.get_by_role("alert")
        for value in ("", "1,25", "1e999", "1e-999", "9007199254740993"):
            field.fill(value)
            review.click()
            expect(alert).to_contain_text("finite number")
            expect(field).to_have_value(value)
        field.fill("10")
        review.click()
        expect(alert).to_contain_text("distinct")
        expect(field).to_have_value("10")
        field.fill("0")
        review.click()
        expect(dialog.get_by_role("region", name="Proposed changes")).to_be_visible()
        self.assertFalse(companion.exists())
        companion.write_text(json.dumps({"version": 1, "cases": [ZERO]}))
        previous = companion.read_bytes()
        dialog.get_by_role("checkbox").check()
        dialog.get_by_role("button", name="Save example").click()
        expect(alert).to_contain_text("changed")
        self.assertEqual(companion.read_bytes(), previous)
        dialog.get_by_role("button", name="Back to inputs").click()
        expect(field).to_have_value("0")
        p.keyboard.press("Escape")
        self.assertEqual(self.source.read_bytes(), SHIPPING)
        self.assertCountEqual(self.project.iterdir(), [self.source, companion])

    def test_trusted_example_checks_one_saved_case_once_and_forgets_the_verdict(self):
        import json

        from test_examples_runtime import SHIPPING

        source = SHIPPING.replace(
            b'Path("called").touch()',
            b'print("WORKER-CANARY")\n    with Path("called").open("a") as log: print(weight, international, file=log)',
        )
        self.source.write_bytes(source)
        self.start()
        p = self.page
        p.locator("#try").click()
        picker = p.get_by_role("combobox", name="Source example")
        test = p.get_by_role("button", name="Test example")
        dialog = p.get_by_role("dialog")
        confirm = dialog.get_by_role("button", name="Trust and test")
        consent = dialog.get_by_role("checkbox", name="I trust this Python project")
        picker.select_option(label="Try a small parcel")
        expect(test).to_be_hidden()
        picker.select_option(label="International")
        trial = self.preview.locator('[name="weight"]')
        trial.fill("9,99")
        called = self.project / "called"
        starts = []
        p.on(
            "request",
            lambda req: (
                starts.append(set(req.post_data_json))
                if req.url.endswith("/api") and req.post_data_json.get("trust")
                else None
            ),
        )

        def check_review():
            with p.expect_response(
                lambda r: (
                    r.url.endswith("/api")
                    and r.request.post_data_json["op"] == "exampletest"
                )
            ) as response:
                test.press("Enter")
            report = response.value.json()
            expect(dialog).to_contain_text(report["review"])
            expect(dialog).to_contain_text("file.py")
            expect(dialog).to_contain_text(NAME)
            expect(dialog).to_contain_text("International")
            expect(dialog).to_contain_text("Expected return")
            expect(dialog).to_contain_text("45")
            self.assertEqual(
                json.loads(dialog.locator("pre").inner_text()),
                {"weight": 10, "international": True},
            )
            expect(dialog).not_to_contain_text("9,99")
            expect(dialog.get_by_role("button", name="Cancel")).to_be_focused()
            expect(confirm).to_be_disabled()
            expect(consent).not_to_be_checked()

        check_review()
        p.keyboard.press("Escape")
        expect(p.locator("#body")).to_be_empty()
        self.assertEqual(list(self.project.iterdir()), [self.source])
        check_review()
        consent.check()
        confirm.press("Enter")
        expect(dialog.get_by_role("status")).to_have_text("Example passed.")
        expect(dialog).not_to_contain_text("WORKER-CANARY")
        expect(confirm).to_have_count(0)
        self.assertEqual(len(called.read_text().splitlines()), 1)
        self.assertTrue(called.read_text().strip().endswith("True"))
        dialog.get_by_role("button", name="Back to preview").click()
        expect(p.locator("#body")).to_be_empty()
        expect(trial).to_have_value("9,99")
        expect(p.locator("body")).not_to_contain_text("Example passed.")

        check_review()
        consent.check()
        changed = source.replace(b"4.50", b"4.75") + b"# new price\n"
        self.source.write_bytes(changed)
        confirm.click()
        expect(dialog.get_by_role("alert")).to_be_visible()
        expect(confirm).to_have_count(0)
        self.assertEqual(len(called.read_text().splitlines()), 1)
        p.keyboard.press("Escape")
        expect(p.locator("#status")).to_have_text("Reloaded from disk")

        check_review()
        consent.check()
        confirm.click()
        expect(dialog.get_by_role("status")).to_contain_text("Example failed.")
        expect(dialog).not_to_contain_text("47.5")
        expect(dialog).not_to_contain_text("WORKER-CANARY")
        self.assertEqual(len(called.read_text().splitlines()), 2)
        p.keyboard.press("Escape")
        picker.select_option(label="Negative weight")
        test.click()
        expect(dialog).to_contain_text("Expected exception")
        expect(dialog).to_contain_text("ValueError")
        consent.check()
        confirm.click()
        expect(dialog.get_by_role("status")).to_have_text("Example passed.")
        expect(dialog).not_to_contain_text("Weight cannot be negative")
        self.assertEqual(len(called.read_text().splitlines()), 3)
        self.assertEqual(
            starts, [{"op", "target", "revision", "id", "approval", "trust"}] * 4
        )
        self.assertEqual(self.source.read_bytes(), changed)
        self.assertFalse(self.settings.exists())

    def test_observed_example_result_requires_opt_in_for_one_test_only(self):
        import re

        source = b"""import hug
from pathlib import Path

@hug.example(weight=1).named("Fee").returns(45)
@hug.example(weight=2).named("Refusal").raises(ValueError)
@hug.example(weight=3).named("Other text").returns("expected")
@hug.example(weight=4).named("Literal text").returns("<b>literal</b>")
@hug.example(weight=5).named("Large integer").returns(0)
def calculate_shipping(weight: int):
    with Path("called").open("a") as log:
        print(weight, file=log)
    if weight == 2:
        raise ValueError("PRIVATE-MESSAGE")
    return {1: 47.5, 3: "PRIVATE-TEXT", 4: "<b>literal</b>", 5: 9007199254740993}[weight]
"""
        self.source.write_bytes(source)
        self.start()
        p = self.page
        p.locator("#try").click()
        picker = p.get_by_role("combobox", name="Source example")
        trial = self.preview.locator('[name="weight"]')
        trial.fill("17")
        test = p.get_by_role("button", name="Test example")
        dialog = p.get_by_role("dialog")
        disclose = dialog.get_by_role("checkbox", name="Show the observed result")
        trust = dialog.get_by_role("checkbox", name="I trust this Python project")
        run = dialog.get_by_role("button", name="Trust and test")
        called = self.project / "called"
        picker.select_option(label="Fee")
        test.press("Enter")
        expect(disclose).not_to_be_checked()
        expect(disclose).to_have_accessible_description(
            re.compile("private data.*matches the saved return.*built-in exception")
        )
        disclose.press("Space")
        expect(run).to_be_disabled()
        p.keyboard.press("Escape")
        expect(p.locator("#body")).to_be_empty()
        self.assertFalse(called.exists())

        def value(label):
            return dialog.locator(".row").filter(has_text=label).locator("code")

        for name, expected, actual, result in (
            ("Fee", "45", "Observed return", "47.5"),
            ("Refusal", "ValueError", "Observed exception", "ValueError"),
            ("Other text", '"expected"', "Observed result", "Withheld"),
            ("Literal text", '"<b>literal</b>"', "Observed return", '"<b>literal</b>"'),
            ("Large integer", "0", "Observed return", "Withheld"),
        ):
            with self.subTest(name=name):
                picker.select_option(label=name)
                test.press("Enter")
                expect(disclose).not_to_be_checked()
                expect(trust).not_to_be_checked()
                disclose.press("Space")
                trust.press("Space")
                with p.expect_request(
                    lambda r: r.url.endswith("/api") and r.post_data_json.get("trust")
                ) as sent:
                    run.press("Enter")
                self.assertIs(sent.value.post_data_json.get("show_result"), True)
                label = "Expected exception" if name == "Refusal" else "Expected return"
                expect(value(label)).to_have_text(expected)
                expect(value(actual)).to_have_text(result)
                expect(dialog.locator("b")).to_have_count(0)
                expect(dialog).not_to_contain_text("PRIVATE-")
                expect(dialog).not_to_contain_text("9007199254740992")
                if name == "Fee":
                    expect(dialog.get_by_role("status")).to_contain_text(
                        "Example failed."
                    )
                    dialog.get_by_role("button", name="Back to preview").press("Enter")
                else:
                    p.keyboard.press("Escape")
                expect(p.locator("#body")).to_be_empty()
                expect(p.locator("body")).not_to_contain_text("47.5")
                expect(trial).to_have_value("17")
        self.assertEqual(called.read_text().splitlines(), ["1", "2", "3", "4", "5"])
        self.assertCountEqual(self.project.iterdir(), [self.source, called])
        self.assertEqual(self.source.read_bytes(), source)

    def test_unsolicited_example_result_cannot_appear_in_the_dialog(self):
        from test_examples_runtime import SHIPPING

        self.source.write_bytes(SHIPPING)
        self.start()
        p = self.page
        p.locator("#try").click()
        p.get_by_role("combobox", name="Source example").select_option(
            label="International"
        )

        def unsolicited(route):
            data = route.request.post_data_json
            if data["op"] == "exampletest" and data.get("trust"):
                route.fulfill(
                    json={
                        "passed": False,
                        "observed": {"kind": "returns", "value": 321.25},
                    }
                )
            else:
                route.continue_()

        p.route("**/api", unsolicited)
        p.get_by_role("button", name="Test example").click()
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("checkbox", name="I trust this Python project").check()
        dialog.get_by_role("button", name="Trust and test").click()
        expect(dialog.get_by_role("status")).to_contain_text("Example failed.")
        expect(dialog).not_to_contain_text("321.25")
        expect(dialog).not_to_contain_text("Observed")
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def interface_fixture(self):
        log = self.project / "activity"
        source = (EXAMPLES / "quotes/file.py").read_text(encoding="utf-8")
        self.source.write_text(
            source.replace("quote_shipping", "calculate_shipping")
            .replace(
                "import hug",
                f"import hug\nfrom pathlib import Path\nlog = Path({str(log)!r})\n"
                'with log.open("a") as stream:\n    print("import", file=stream)',
            )
            .replace(
                "    if weight < 0:",
                '    with log.open("a") as stream:\n'
                '        print("call", file=stream)\n    if weight < 0:',
            ),
            encoding="utf-8",
        )
        fixture = self.source.with_suffix(".calculate_shipping.hug.json")
        fixture.write_bytes(
            (EXAMPLES / "quotes/file.quote_shipping.hug.json").read_bytes()
        )
        return fixture, log

    def test_interface_check_reviews_one_adapter_and_forgets_consent(self):
        fixture, log = self.interface_fixture()
        saved = self.source.read_bytes(), fixture.read_bytes()
        self.start()
        p = self.page
        requests = []

        def track(request):
            if request.url.endswith("/api"):
                data = request.post_data_json
                if data.get("op") == "interfacetest":
                    requests.append(data)

        p.on("request", track)
        p.reload()
        check = p.get_by_role("button", name="Check interfaces")
        expect(check).to_be_enabled()
        p.locator("#prop-label").fill("Mass")
        expect(check).to_be_disabled()
        p.locator("#undo").click()
        expect(check).to_be_enabled()
        self.assertEqual(requests, [])
        p.set_viewport_size({"width": 320, "height": 680})
        check.press("Enter")
        dialog = p.get_by_role("dialog")
        case = dialog.get_by_role("combobox", name="Case")
        adapter = dialog.get_by_role("combobox", name="Adapter")
        consent = dialog.get_by_role("checkbox")
        run = dialog.get_by_role("button", name="Trust and test")
        expect(case).to_be_focused()
        expect(case).to_have_value("")
        expect(adapter).to_be_disabled()
        expect(consent).to_be_disabled()
        expect(run).to_be_disabled()
        expect(dialog).to_contain_text(fixture.name)
        expect(dialog).to_contain_text("External effects are unknown")
        expect(dialog).not_to_contain_text("heavy")
        self.assertEqual(len(requests), 1)
        self.assertEqual(set(requests[0]), {"op", "target", "revision"})
        case.select_option("1")
        adapter.select_option("python")
        consent.press("Space")
        expect(run).to_be_enabled()
        adapter.select_option("cli")
        expect(consent).not_to_be_checked()
        expect(run).to_be_disabled()
        consent.check()
        case.select_option("4")
        expect(adapter).to_have_value("")
        expect(adapter.locator("option")).to_have_text(["Choose an adapter", "HTTP"])
        expect(consent).not_to_be_checked()
        expect(run).to_be_disabled()
        self.assertTrue(dialog.evaluate("d=>d.scrollWidth<=d.clientWidth"))
        self.assertLessEqual(p.evaluate("document.body.scrollWidth"), 320)
        if axe := os.environ.get("HUG_AXE_JS"):
            p.evaluate(Path(axe).read_text(encoding="utf-8"))
            self.assertEqual(
                p.evaluate("async()=> (await axe.run()).violations.map(v=>v.id)"), []
            )
        p.keyboard.press("Escape")
        expect(check).to_be_focused()
        self.assertEqual(len(requests), 1)
        self.assertFalse(log.exists())

        check.press("Enter")
        expect(case).to_be_focused()
        expect(case).to_have_value("")
        expect(consent).not_to_be_checked()
        case.select_option("2")
        case.press("Tab")
        expect(adapter).to_be_focused()
        adapter.select_option("http")
        adapter.press("Tab")
        expect(consent).to_be_focused()
        p.keyboard.press("Space")
        self.assertEqual(requests, [requests[0]] * 2)
        self.assertFalse(log.exists())
        run.press("Enter")
        expect(dialog.get_by_role("status")).to_have_text("Case 2 · HTTP passed.")
        expect(run).to_have_count(0)
        self.assertEqual(log.read_text().splitlines(), ["import", "call"])
        self.assertEqual(len(requests), 3)
        self.assertTrue(requests[2]["approval"])
        self.assertEqual(
            requests[2],
            {
                **requests[0],
                "approval": requests[2]["approval"],
                "case": 2,
                "adapter": "http",
                "trust": True,
            },
        )
        dialog.get_by_role("button", name="Back to editor").press("Enter")
        expect(p.locator("#body")).to_be_empty()
        self.assertEqual((self.source.read_bytes(), fixture.read_bytes()), saved)

    def test_interface_check_rejects_stale_fixture_and_redacts_failed_result(self):
        fixture, log = self.interface_fixture()
        self.source.write_bytes(self.source.read_bytes().replace(b"4.50", b"4.75"))
        self.start()
        p = self.page
        check = p.get_by_role("button", name="Check interfaces")
        dialog = p.get_by_role("dialog")
        run = dialog.get_by_role("button", name="Trust and test")
        for stale in (True, False):
            check.click()
            dialog.get_by_role("combobox", name="Case").select_option("2")
            dialog.get_by_role("combobox", name="Adapter").select_option("python")
            dialog.get_by_role("checkbox").check()
            if stale:
                fixture.write_bytes(fixture.read_bytes() + b"\n")
            run.click()
            if stale:
                expect(dialog.get_by_role("alert")).to_be_visible()
                self.assertFalse(log.exists())
            else:
                expect(dialog.get_by_role("status")).to_have_text(
                    "Case 2 · Python failed."
                )
                expect(dialog).not_to_contain_text("47.5")
                expect(dialog).not_to_contain_text("45")
                self.assertEqual(log.read_text().splitlines(), ["import", "call"])
            expect(run).to_have_count(0)
            expect(dialog.get_by_role("checkbox")).to_have_count(0)
            dialog.get_by_role("button", name="Back to editor").click()
            expect(p.locator("#body")).to_be_empty()

    def test_interface_check_ignores_a_cancelled_plan_and_lists_optional_adapters(self):
        fixture, log = self.interface_fixture()
        fixture.write_bytes(
            b'{"version":1,"docs":"Private documentation","cases":[{'
            b'"browser":{"weight":"10"},"native":{"weight":"10"},"expect":12.5}]}'
        )
        self.start()
        p = self.page
        held = []

        def hold_first(route):
            if not held and route.request.post_data_json["op"] == "interfacetest":
                held.append(route)
            else:
                route.continue_()

        p.route("**/api", hold_first)
        check = p.get_by_role("button", name="Check interfaces")
        with p.expect_request(
            lambda r: (
                r.url.endswith("/api") and r.post_data_json["op"] == "interfacetest"
            )
        ):
            check.click()
        p.keyboard.press("Escape")
        p.locator("#guide").click()
        with p.expect_response(lambda r: r.request == held[0].request) as reply:
            held[0].continue_()
        reply.value.finished()
        expect(p.get_by_role("dialog", name="Using hug studio")).to_be_visible()
        p.keyboard.press("Escape")
        check.click()
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("combobox", name="Case").select_option("1")
        expect(dialog).to_contain_text("Full suite only")
        expect(dialog).not_to_contain_text("Private documentation")
        adapter = dialog.get_by_role("combobox", name="Adapter")
        for value, hint in (
            ("browser", "headless browser"),
            ("native", "offscreen desktop"),
        ):
            adapter.select_option(value)
            expect(dialog.get_by_role("status")).to_contain_text(hint)
        p.keyboard.press("Escape")
        expect(p.locator("#body")).to_be_empty()
        self.assertFalse(log.exists())

    def test_interface_check_missing_fixture_does_not_offer_execution(self):
        self.start()
        p = self.page
        p.get_by_role("button", name="Check interfaces").click()
        dialog = p.get_by_role("dialog")
        expect(dialog.get_by_role("alert")).to_be_visible()
        expect(dialog).to_contain_text("file.calculate_shipping.hug.json")
        expect(dialog.get_by_role("checkbox")).to_have_count(0)
        expect(dialog.get_by_role("button", name="Trust and test")).to_have_count(0)

    def test_synthetic_examples_do_not_validate_submit_or_persist(self):
        self.source.write_bytes(TRIPWIRE)
        self.start()
        p = self.page
        p.locator("#try").click()
        expect(p.get_by_role("button", name="New example")).to_have_count(0)
        state = p.get_by_role("combobox", name="Preview state")
        weight = self.preview.get_by_role("textbox", name="Weight")
        weight.clear()
        weight.press_sequentially("1,25")
        expect(weight).to_have_value("1,25")
        weight.fill("15.75")
        state.select_option("invalid")
        expect(weight).to_have_attribute("aria-invalid", "true")
        expect(self.preview.locator("[data-example]")).to_contain_text("Check Weight")
        for key, text in (
            ("loading", "Waiting"),
            ("busy", "Wait a moment"),
            ("failed", "Check what happened"),
            ("denied", "access"),
            ("empty", "No results"),
            ("long", "ExampleReference"),
        ):
            state.select_option(key)
            expect(self.preview.locator("[data-example]")).to_contain_text(text)
            expect(weight).not_to_have_attribute("aria-invalid", "true")
            expect(weight).to_have_value("15.75")
            expect(self.preview.locator("form, script, [href]")).to_have_count(0)
        p.get_by_role("button", name="Phone").click()
        self.assertTrue(
            self.preview.locator("html").evaluate("el=>el.scrollWidth<=el.clientWidth")
        )
        p.get_by_role("button", name="Return to design").click()
        expect(self.preview.locator("[data-example]")).to_have_count(0)
        expect(weight).to_have_value("15.75")
        expect(p.locator("#review")).to_be_disabled()
        self.assertEqual(self.source.read_bytes(), TRIPWIRE)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_synthetic_rows_use_only_visible_columns_and_resist_navigation(self):
        p = self.open_board()
        self.preview.locator('[data-hug-node="0.2"]').click()
        p.locator("#try").click()
        expect(p.get_by_role("combobox", name="Source example")).to_have_count(0)
        state = p.get_by_role("combobox", name="Preview state")
        state.select_option("rows")
        expect(self.preview.locator(".columns")).to_be_hidden()
        expect(self.preview.locator("table th")).to_have_text(["Created", "Text"])
        expect(self.preview.locator("tbody tr")).to_have_count(5)
        p.get_by_role("button", name="Next", exact=True).press("Enter")
        expect(self.preview.locator("tbody td").first).to_have_text("Example 6")
        p.get_by_role("button", name="Previous", exact=True).click()
        expect(self.preview.locator("tbody td").first).to_have_text("Example 1")
        expect(self.preview.locator("body")).not_to_contain_text("_email")
        state.select_option("denied")
        expect(self.preview.locator("tbody")).to_have_count(0)
        expect(self.preview.locator(".columns")).to_be_hidden()
        expect(self.preview.locator("[data-example]")).to_contain_text("Access denied")
        expect(self.preview.locator("form, [href], script")).to_have_count(0)
        p.locator("#design").click()
        expect(self.preview.locator("[data-example]")).to_have_count(0)
        expect(self.preview.locator(".columns")).to_be_visible()
        expect(p.locator("#review")).to_be_disabled()
        self.assertEqual(self.source.read_bytes(), BOARD)
        self.assertFalse((self.project / "board.sqlite3").exists())

    def test_repeat_writer_requires_explicit_identity_review(self):
        self.source.write_bytes(BOARD)
        self.start(".")
        p = self.page
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="home").click()
        self.preview.locator('[data-hug-node="0.1"]').click()
        p.get_by_role("button", name="Insert component").click()
        dialog.get_by_label("Form action").select_option(label="create_post · file.py")
        approve = dialog.get_by_role("button", name="Review insertion")
        expect(approve).to_be_disabled()
        dialog.get_by_label("Local binding").fill("second")
        dialog.get_by_label("Use another copy").check()
        approve.click()
        expect(dialog.locator("pre")).to_contain_text('key="create_post"')
        expect(dialog.locator("pre")).to_contain_text('key="second"')
        self.assertEqual(self.source.read_bytes(), BOARD)
        self.approve()
        current = self.source.read_bytes()
        self.assertIn(b"refresh_on=composer.success", current)
        self.preview.locator('[data-hug-node="0.2"]').click()
        p.get_by_role("button", name="Component key", exact=True).click()
        key = dialog.get_by_label("New key")
        key.fill("not a key")
        review = dialog.get_by_role("button", name="Review key")
        expect(review).to_be_disabled()
        key.fill("second-writer")
        review.click()
        expect(dialog.locator("pre")).to_contain_text('key="second-writer"')
        self.approve()
        self.assertEqual(
            self.source.read_bytes(),
            current.replace(b'key="second"', b'key="second-writer"'),
        )
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), current)
        self.assertFalse((self.project / "board.sqlite3").exists())

    def test_rename_repair_requires_explicit_choices(self):
        self.source.write_bytes(TRIPWIRE)
        self.settings.write_bytes(SAVED)
        self.start("file.py:calculate_shipping")
        p = self.page
        expect(p.locator("#tree")).to_contain_text("Mass (kg)")
        self.source.write_bytes(RENAMED)
        expect(p.locator("#empty")).to_contain_text("Repair saved settings")
        expect(p.locator("body")).not_to_contain_text("sibling-canary")
        mapping = p.get_by_role("combobox", name="weight · label, hint, order")
        expect(mapping).to_have_value("")
        mapping.select_option("mass")
        p.get_by_role("button", name="Review repair").click()
        expect(p.locator("#body .warning")).to_contain_text("Choose an action")
        p.keyboard.press("Escape")
        p.get_by_role("combobox", name="Saved order").select_option("remap")
        p.keyboard.press("Control+z")
        expect(p.get_by_role("combobox", name="Saved order")).to_have_value("")
        p.keyboard.press("Control+Shift+z")
        self.review()
        expect(p.locator("#body pre")).to_contain_text("fields.mass")
        expect(self.preview.locator("main")).to_contain_text("Mass (kg)")
        self.assertEqual(self.settings.read_bytes(), SAVED)
        self.save()
        expect(p.locator("#tree")).to_contain_text("Mass (kg)")
        self.assertEqual(self.source.read_bytes(), RENAMED)
        self.assertEqual(
            tomllib.loads(self.settings.read_text())[NAME]["order"],
            ["international", "mass"],
        )
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def test_trusted_run_of_source_only_form_uses_reviewed_route(self):
        self.source.write_text("""import hug
from pathlib import Path

def identify(request):
    Path("checked").touch()
    if Path("revoked").exists():
        raise PermissionError
    return "member"

@hug.ui("/quotes", provide={"_actor": identify}, title="Member quote")
def calculate_shipping(weight: int, *, _actor):
    Path("called").write_text(_actor)
    return weight * 2
""")
        self.start("file.py:calculate_shipping")
        p = self.page
        expect(p.locator("#empty")).to_contain_text("Read-only form")
        p.locator("#run").click()
        dialog = p.get_by_role("dialog")
        expect(dialog).to_contain_text("/quotes")
        expect(dialog).to_contain_text("Web with reload")
        expect(dialog.get_by_role("combobox", name="Run on")).to_have_count(0)
        expect(dialog.get_by_role("button", name="Cancel")).to_be_focused()
        dialog.get_by_role("button", name="Trust and run").click()
        link = dialog.get_by_role("link", name="Open running app")
        expect(link).to_be_visible()
        self.assertFalse((self.project / "checked").exists())
        with p.context.expect_page() as opened:
            link.click()
        app = opened.value
        app.set_default_timeout(5000)
        expect(app).to_have_title("Member quote")
        expect(app.locator("body")).not_to_contain_text("_actor")
        self.assertTrue((self.project / "checked").exists())
        (self.project / "revoked").touch()
        weight = app.get_by_role("textbox", name="Weight")
        expect(weight).to_have_attribute("inputmode", "numeric")
        weight.fill("4")
        with app.expect_response(lambda r: r.request.method == "POST") as reply:
            app.get_by_role("button").click()
        self.assertEqual(reply.value.status, 403)
        self.assertFalse((self.project / "called").exists())
        app.close()
        dialog.get_by_role("button", name="Stop app").click()
        expect(p.locator("#run")).to_have_text("Run locally")

    def test_run_review_preserves_private_input_denial(self):
        self.source.write_bytes(TRIPWIRE)
        self.start()
        self.page.locator("#run").click()
        dialog = self.page.get_by_role("dialog")
        expect(dialog.get_by_role("alert")).to_contain_text("private inputs")
        expect(dialog.get_by_role("button", name="Trust and run")).to_have_count(0)
        self.assertCountEqual(self.project.iterdir(), [self.source])

    def test_run_review_replaces_approval_on_surface_switch(self):
        self.source.write_bytes(TRIPWIRE.replace(b', _actor: str = "canary"', b""))
        self.start()
        p = self.page
        dialog = p.get_by_role("dialog")
        p.locator("#source").click()
        expect(dialog).to_contain_text("hug web file.py:calculate_shipping")
        p.keyboard.press("Escape")

        def is_review(response):
            return (
                response.url.endswith("/api")
                and response.request.post_data_json["op"] == "runreview"
            )

        with p.expect_response(is_review) as initial:
            p.locator("#run").click()
        surface = dialog.get_by_role("combobox", name="Run on")
        expect(surface).to_have_value("web")
        expect(surface.locator("option")).to_have_text(["Web", "Desktop"])
        trust = dialog.get_by_role("button", name="Trust and run")
        expect(trust).to_be_visible()
        pending = []

        def pause_native(route):
            if route.request.post_data_json.get("surface") == "native":
                pending.append(route)
            else:
                route.continue_()

        p.route("**/api", pause_native)
        with p.expect_request(
            lambda r: (
                r.url.endswith("/api") and r.post_data_json.get("surface") == "native"
            )
        ):
            surface.select_option("native")
        expect(trust).to_have_count(0)
        expect(surface).to_be_disabled()
        self.assertEqual(len(pending), 1)
        with p.expect_response(is_review) as native:
            pending[0].continue_()
        expect(dialog).to_contain_text("desktop window")
        expect(dialog.get_by_role("button", name="Cancel")).to_be_focused()
        with p.expect_response(is_review) as restored:
            surface.select_option("web")
        expect(dialog).to_contain_text("live form on loopback")
        expect(trust).to_be_visible()
        reviews = [r.value.json() for r in (initial, native, restored)]
        self.assertEqual([r["kind"] for r in reviews], ["web", "native", "web"])
        self.assertEqual(len({r["approval"] for r in reviews}), 3)
        p.keyboard.press("Escape")
        self.assertCountEqual(self.project.iterdir(), [self.source])

    def test_denied_native_review_preserves_web_choice_without_running(self):
        from test_native_run_runtime import GUARDED, MARKER

        # The second import makes the guarded page opaque to native discovery.
        self.source.write_bytes(MARKER + GUARDED + b"\nimport hug\n")
        self.start("file.py:home")
        p = self.page
        dialog = p.get_by_role("dialog")
        p.locator("#source").click()
        expect(dialog).to_contain_text("hug web file.py")
        p.keyboard.press("Escape")
        p.locator("#run").click()
        surface = dialog.get_by_role("combobox", name="Run on")
        expect(dialog).to_contain_text("registered pages and mounted assets")
        expect(surface).to_have_value("web")
        surface.select_option("native")
        expect(dialog.get_by_role("alert")).to_contain_text("verified component page")
        trust = dialog.get_by_role("button", name="Trust and run")
        expect(trust).to_have_count(0)
        surface.select_option("dev")
        expect(dialog).to_contain_text("every registered route")
        expect(dialog).to_contain_text("reloads local edits")
        expect(trust).to_be_visible()
        surface.select_option("web")
        expect(dialog).to_contain_text("Changes require a restart")
        expect(dialog).not_to_contain_text("reloads local edits")
        p.keyboard.press("Escape")
        self.assertCountEqual(self.project.iterdir(), [self.source])

    def test_desktop_run_from_web_checks_sign_in_or_reports_missing_qt(self):
        import time
        from unittest.mock import patch

        from test_native_run_runtime import GUARDED, OBSERVE, QT

        (self.project / "observer.py").write_bytes(OBSERVE)
        self.source.write_bytes(
            b"import observer\nfrom pathlib import Path\n"
            + GUARDED.replace(b'"/"', b'"/review"')
        )
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            self.start("file.py:home")
        p = self.page
        p.locator("#run").click()
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("combobox", name="Run on").select_option("native")
        expect(dialog).to_contain_text("/review")
        expect(dialog).to_contain_text("This page requests sign-in")
        self.assertFalse((self.project / "imported").exists())
        dialog.get_by_role("button", name="Trust and run").click()
        if QT:
            expect(dialog).to_contain_text("desktop process has started")
            deadline = time.monotonic() + 10
            while not (self.project / "ready").exists():
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertEqual(
                (self.project / "sign-in").read_text(), "Sign in to /review"
            )
            dialog.get_by_role("button", name="Back to design").click()
            expect(p.locator("#run")).to_have_text("Running · Stop")
            p.locator("#run").click()
            expect(dialog).to_contain_text("Desktop")
            expect(dialog).to_contain_text("/review")
            expect(dialog.get_by_role("link")).to_have_count(0)
            expect(dialog).not_to_contain_text("Address")
            dialog.get_by_role("button", name="Stop app").click()
            expect(p.locator("#status")).to_have_text("Stopped")
        else:
            expect(dialog.get_by_role("alert")).to_contain_text(
                "hug[native]", timeout=10000
            )
            expect(dialog.get_by_role("link")).to_have_count(0)
            expect(dialog.get_by_role("button", name="Stop app")).to_have_count(0)
        expect(p.locator("#run")).to_have_text("Run locally")
        self.assertEqual(len(p.context.pages), 1)
        self.assertFalse((self.project / "identity").exists())
        self.assertFalse((self.project / "leaked").exists())

    def test_explicit_untyped_greeting_round_trip(self):
        code = b"""from pathlib import Path
Path(__file__).with_name("imported").touch()

def greeting(name):
    return f"Hello {name}!"
"""
        self.source.write_bytes(code)
        self.start("greeting")
        p = self.page
        expect(p.locator("#properties")).to_contain_text("Unknown")
        expect(p.locator("#properties")).to_contain_text("raw text")
        expect(self.preview.locator('[name="name"]')).to_have_attribute("type", "text")
        p.locator("#prop-label").fill("Who")
        self.review()
        self.assertFalse(self.settings.exists())
        self.save()
        self.assertEqual(self.source.read_bytes(), code)
        self.assertFalse((self.project / "imported").exists())
        p.locator("#run").click()
        approve = p.get_by_role("button", name="Trust and run")
        expect(approve).to_be_visible()
        self.assertFalse((self.project / "imported").exists())
        approve.click()
        with p.context.expect_page() as opened:
            p.get_by_role("link", name="Open running app").click()
        app = opened.value
        app.set_default_timeout(5000)
        for value in ("007", " Ada ", ""):
            app.get_by_role("textbox", name="Who").fill(value)
            app.get_by_role("button", name="Greeting").click()
            expect(app.locator("#hug-result")).to_have_js_property(
                "textContent", f"Hello {value}!"
            )
        app.close()
        p.get_by_role("button", name="Stop app").click()
        expect(p.locator("#status")).to_have_text("Stopped")

    def test_trusted_run_and_stop_from_the_editor(self):
        self.start()
        p = self.page
        p.locator("#run").click()
        expect(p.get_by_role("button", name="Cancel")).to_be_focused()
        p.keyboard.press("Escape")
        expect(p.locator("#run")).to_have_text("Run locally")
        p.locator("#run").click()
        p.get_by_role("button", name="Trust and run").click()
        link = p.get_by_role("link", name="Open running app")
        expect(link).to_be_visible()
        self.assertEqual(len(p.context.pages), 1)
        with p.context.expect_page() as opened:
            link.click()
        app = opened.value
        app.set_default_timeout(5000)
        expect(app).to_have_title("Calculate Shipping")
        expect(app.locator("body > :first-child")).to_have_js_property(
            "tagName", "MAIN"
        )
        expect(app.locator("body")).not_to_contain_text("hug studio")
        expect(app.locator("body")).not_to_contain_text("Hug")
        app.get_by_role("textbox", name="Weight").fill("10")
        app.get_by_role("button", name="Calculate Shipping").click()
        expect(app.locator("#hug-result")).to_have_text("12.5")
        app.close()
        p.get_by_role("button", name="Stop app").click()
        expect(p.locator("#run")).to_have_text("Run locally")
        expect(p.locator("#status")).to_have_text("Stopped")

    def test_standalone_file_is_inert_and_excluded_from_composition(self):
        content = b"""from typing import Annotated
import hug
raise RuntimeError("inspection must not import")

def convert(png: Annotated[bytes, hug.File(max_bytes=24000, accept="image/png")], size: int=40):
    return len(png)
"""
        self.source.write_bytes(content)
        self.start(".")
        p = self.page
        expect(p.locator("#function")).to_have_text("convert")
        expect(p.locator("#properties")).to_contain_text("24000 bytes")
        expect(p.locator("#properties")).to_contain_text("image/png")
        picker = self.preview.locator('input[type="file"]')
        expect(picker).to_be_disabled()
        self.assertIsNone(picker.get_attribute("name"))
        p.locator('#tree [data-key="size"]').press("Enter")
        self.preview.locator('[data-key="png"]').click()
        expect(p.locator('#tree [data-key="png"]')).to_have_attribute(
            "aria-current", "true"
        )
        p.locator("#try").click()
        size = self.preview.locator('[name="size"]')
        expect(size).to_be_focused()
        p.get_by_role("combobox", name="Preview state").select_option("invalid")
        expect(picker).to_have_attribute("aria-invalid", "true")
        expect(size).not_to_have_attribute("aria-invalid", "true")
        p.get_by_role("combobox", name="Preview state").select_option("busy")
        expect(self.preview.locator("[data-example]")).to_contain_text(
            "Select your file again"
        )
        expect(picker).not_to_have_attribute("aria-invalid", "true")
        expect(picker).to_be_disabled()
        p.locator("#design").click()
        p.locator("#new").click()
        p.get_by_role("button", name="Create draft").click()
        p.get_by_label("Search components").fill("convert")
        expect(p.locator("#palette-list")).to_contain_text("No matching components.")
        self.assertEqual(self.source.read_bytes(), content)

    def draft_filtered_reader(self):
        from test_table_runtime import LIBRARY

        self.source.write_bytes(LIBRARY)
        self.start(".")
        p = self.page
        expect(p.locator("#function")).to_have_text("books")
        p.locator("#new").click()
        create = p.get_by_role("button", name="Create draft")
        expect(create).to_be_enabled()
        create.press("Enter")
        p.get_by_label("Search components").fill("books")
        p.get_by_role("button", name="Add table · books in file.py").press("Enter")
        p.get_by_label("Public columns").fill("title")
        p.get_by_role("button", name="Add table", exact=True).press("Enter")
        choice = p.get_by_role("checkbox", name="category")
        expect(choice).not_to_be_checked()
        choice.press("Space")
        return p

    def test_refresh_remembers_unavailable_filter_until_unchecked(self):
        p = self.draft_filtered_reader()
        updated = self.source.read_bytes().replace(b"category", b"genre")
        self.source.write_bytes(updated)
        p.locator("#project").click()
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="Refresh list").press("Enter")
        expect(dialog.get_by_role("status")).to_contain_text("1 updated")
        p.keyboard.press("Escape")
        retired = p.get_by_role("checkbox", name="category (unavailable)")
        expect(retired).to_be_checked()
        retired.uncheck()
        expect(retired).to_be_disabled()
        p.get_by_role("checkbox", name="genre").check()
        self.review()
        diff = p.locator("#body pre")
        expect(diff).to_contain_text("genre")
        expect(diff).not_to_contain_text("category")
        self.assertEqual(self.source.read_bytes(), updated)
        self.assertFalse((self.project / "app.py").exists())

    def test_create_filtered_reader_by_keyboard(self):
        p = self.draft_filtered_reader()
        self.review()
        expect(p.locator("#body pre")).to_contain_text("filters=")
        expect(p.get_by_role("dialog")).to_contain_text("Visitors")
        self.assertFalse((self.project / "app.py").exists())
        p.get_by_role("checkbox", name="I reviewed").check()
        self.save()
        self.assertIn(b"filters=", (self.project / "app.py").read_bytes())

    def copy_board_row(self):
        actions = BOARD.split(b"@hug.page")[0]
        self.source.write_bytes(actions)
        self.start(".")
        p = self.page
        dialog = p.get_by_role("dialog")
        p.locator("#project").click()
        dialog.get_by_role("button", name="New page").click()
        p.get_by_role("button", name="Create draft").click()
        p.get_by_role("button", name="Add form · create_post in file.py").click()
        p.get_by_role("button", name="Wrap in row").click()
        p.get_by_role("button", name="Add table · recent_posts in file.py").click()
        p.get_by_label("Public columns").fill("created, text")
        p.get_by_role("button", name="Add table", exact=True).click()
        p.locator("#prop-refresh_on").select_option("create_post_form")

        def layer(key):
            return p.locator(f'#tree [data-key="{key}"]')

        layer("0.1").press("Control+c")
        return layer, actions

    def test_two_copied_rows_retain_independent_refreshes_after_reopen(self):
        layer, _ = self.copy_board_row()
        p = self.page
        layer("0").press("Control+v")
        expect(layer("0.2.1")).to_be_visible()
        for index, binding in [(1, "create_post_form"), (2, "create_post_form_2")]:
            layer(f"0.{index}.1").press("Enter")
            expect(p.locator("#prop-refresh_on")).to_have_value(binding)
        self.review()
        code = p.get_by_role("dialog").locator("pre")
        for key in ("recent_posts_1", "recent_posts_2"):
            expect(code).to_contain_text(f'key="{key}"')
        p.get_by_role("checkbox", name="I reviewed").check()
        self.save()
        for index, binding in [(1, "create_post_form"), (2, "create_post_form_2")]:
            layer(f"0.{index}.1").click()
            expect(p.locator("#properties")).to_contain_text(f"recent_posts_{index}")
            expect(p.locator("#properties")).to_contain_text(binding + ".success")
        p.locator("#filter").fill("recent_posts_2")
        expect(p.locator("#tree button")).to_have_count(1)
        expect(layer("0.2.1")).to_contain_text("recent_posts_2")
        layer("0.2.1").press("Enter")
        p.locator("#checks").click()
        expect(p.get_by_role("dialog")).to_contain_text("recent_posts_2")
        self.assertFalse((self.project / "board.sqlite3").exists())

    def test_draft_clipboard_remaps_internal_events_and_moves_between_groups(self):
        layer, actions = self.copy_board_row()
        p = self.page
        dialog = p.get_by_role("dialog")
        # Keep the original writer and replace its reader with the copied pair.
        # The copied table must now follow the new binding, even after undo.
        layer("0.1.1").press("Delete")
        expect(layer("0.1.1")).to_have_count(0)
        layer("0").press("Control+v")
        expect(layer("0.2.1")).to_be_visible()
        layer("0.2.1").press("Enter")
        refresh = p.locator("#prop-refresh_on")
        expect(refresh).to_have_value("create_post_form_2")
        p.keyboard.press("Control+z")
        expect(layer("0.2")).to_have_count(0)
        p.keyboard.press("Control+Shift+z")
        expect(layer("0.2.1")).to_be_visible()
        # The first item moves into a later group. The destination's address changes.
        layer("0.0").press("Enter")
        p.get_by_label("Move into", exact=True).select_option("0.1")
        p.get_by_role("button", name="Move to end").click()
        expect(layer("0.0.1")).to_be_focused()
        expect(layer("0.0.1")).to_have_text("Welcome")
        layer("0.0.1").drag_to(layer("0.1"))
        expect(layer("0.1.2")).to_have_text("Welcome")
        layer("0.1.2").press("Control+d")
        expect(layer("0.1.3")).to_have_text("Welcome")
        layer("0.1.3").press("Delete")
        expect(layer("0.1.3")).to_have_count(0)
        self.review()
        source = dialog.locator("pre")
        for form in ("create_post_form", "create_post_form_2"):
            expect(source).to_contain_text(f'key="{form}"')
        expect(source).to_contain_text("refresh_on=create_post_form_2.success")
        expect(source).not_to_contain_text("refresh_on=create_post_form.success")
        self.assertFalse((self.project / "app.py").exists())
        self.assertEqual(self.source.read_bytes(), actions)
        self.assertFalse((self.project / "board.sqlite3").exists())

    def confirm_creation_history(self, label, expected):
        panel = self.page.get_by_role("dialog")
        confirm = panel.get_by_role("button", name=label)
        expect(confirm).to_be_disabled()
        expect(panel.locator(".review-block")).to_contain_text(expected)
        expect(panel.locator(".proposed-file pre")).to_contain_text("@@")
        panel.get_by_role("checkbox").check()
        confirm.press("Enter")

    def test_new_board_review_and_undo_saved_file(self):
        self.source.write_bytes(BOARD.split(b"@hug.page")[0])
        app = self.project / "app.py"
        self.start(".")
        p = self.page
        p.locator("#project").click()
        p.get_by_role("dialog").get_by_role("button", name="New page").click()
        p.locator("#new-heading").fill("Neighborhood board")
        p.get_by_role("button", name="Create draft").click()
        palette = p.locator("#palette-filter")
        expect(palette).to_be_focused()
        palette.fill("create_post")
        p.keyboard.press("Tab")
        p.keyboard.press("Enter")
        p.locator("#prop-button").fill("Share a post")
        palette.focus()
        p.keyboard.type("x")
        p.keyboard.press("Control+z")
        expect(p.locator("#prop-button")).to_have_value("Share a post")
        p.get_by_role("checkbox", name="text").check()
        p.locator("#prop-focus_on_success").select_option("text")
        expect(self.preview.locator(".outline .submit-caption")).to_have_text(
            "Share a post"
        )
        expect(
            self.preview.locator(".outline h2, .outline button, .outline form")
        ).to_have_count(0)
        palette.fill("table")
        p.get_by_role("button", name="Add table · recent_posts in file.py").click()
        p.get_by_label("Public columns").fill("created, text")
        p.get_by_role("button", name="Add table", exact=True).click()
        p.locator("#prop-refresh_on").select_option("create_post_form")
        p.locator("#prop-refresh_every").fill("30")
        self.assertFalse(app.exists())
        self.review()
        expect(p.locator("#body pre")).to_contain_text(
            "refresh_on=create_post_form.success"
        )
        expect(p.locator("#body")).to_contain_text("No access provider")
        expect(p.locator("#body pre")).not_to_contain_text("_email")
        expect(p.get_by_role("button", name="Save changes")).to_be_disabled()
        p.locator(".ack input").check()
        self.save()
        data = app.read_bytes()
        self.assertIn(b'clear_on_success=["text"]', data)
        self.assertFalse((self.project / "board.sqlite3").exists())
        expect(self.preview.locator("h1")).to_have_text("Neighborhood board")
        p.get_by_role("button", name="Undo page creation").click()
        self.confirm_creation_history("Remove created file", "Remove this entire file")
        expect(p.locator("#empty")).to_be_visible()
        self.assertFalse(app.exists())
        p.get_by_role("button", name="Redo page creation").click()
        expect(p.get_by_role("dialog").locator(".review-block")).to_contain_text(
            "No access provider"
        )
        expect(p.frame_locator("dialog iframe").locator("h1")).to_have_text(
            "Neighborhood board"
        )
        self.confirm_creation_history("Restore created file", "Restore the page")
        expect(p.get_by_role("dialog")).to_be_hidden()
        expect(p.locator("#framebox")).to_be_visible()
        expect(self.preview.locator("h1")).to_have_text("Neighborhood board")
        self.assertEqual(app.read_bytes(), data)
        self.assertEqual(self.source.read_bytes(), BOARD.split(b"@hug.page")[0])

    def test_canvas_field_move_cancel_and_keyboard_parity(self):
        self.source.write_bytes(TRIPWIRE)
        self.start()
        p = self.page
        p.locator("#zoom").select_option(".5")
        weight = self.preview.locator('[data-key="weight"]')
        check = self.preview.locator('[data-key="international"]')
        first = self.preview.locator(".preview-fields > [data-key]").first
        weight.hover()
        p.mouse.down()
        area = check.bounding_box()
        p.mouse.move(
            area["x"] + area["width"] / 2, area["y"] + area["height"] / 2, steps=6
        )
        expect(check).to_have_attribute("data-drop", "after")
        p.keyboard.press("Escape")
        p.mouse.up()
        expect(self.preview.locator("[data-drop]")).to_have_count(0)
        expect(p.locator("#undo")).to_be_disabled()
        weight.drag_to(check)
        expect(first).to_have_attribute("data-key", "international")
        expect(p.locator('#tree [data-key="weight"]')).to_be_focused()
        p.keyboard.press("Alt+ArrowUp")
        expect(first).to_have_attribute("data-key", "weight")
        p.keyboard.press("Control+z")
        expect(first).to_have_attribute("data-key", "international")
        self.review()
        expect(p.locator("#body pre")).to_contain_text("order")
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_canvas_saved_move_requires_review_and_current_source(self):
        p = self.open_board()
        p.locator("#zoom").select_option(".5")
        heading = self.preview.locator("h1")
        form = self.preview.locator('[data-hug-node="0.1"]')
        dialog = p.get_by_role("dialog")
        heading.drag_to(form)
        expect(dialog).to_have_accessible_name(
            "Move heading to position 2 in the outer column"
        )
        expect(dialog.locator("pre")).to_contain_text("composer")
        p.locator(".ack input").check()
        changed = BOARD + b"# From another editor\n"
        self.source.write_bytes(changed)
        p.get_by_role("button", name="Save page change").click()
        expect(dialog.get_by_role("alert")).to_be_visible()
        self.assertEqual(self.source.read_bytes(), changed)

    def test_canvas_move_to_another_group_and_undo(self):
        source = BOARD.replace(
            b"        composer,", b'        hug.column(composer, hug.text("By email")),'
        )
        p = self.open_board(source)
        p.locator("#zoom").select_option(".5")
        heading = self.preview.locator("h1")
        form = self.preview.locator('[data-hug-node="0.1.0"]')
        heading.drag_to(form)
        dialog = p.get_by_role("dialog")
        expect(dialog).to_have_accessible_name(
            "Move heading to position 3 in column 0.1"
        )
        expect(dialog.locator("pre")).to_contain_text("Post board")
        self.assertEqual(self.source.read_bytes(), source)
        self.approve()
        expect(self.preview.locator('h1[data-hug-node="0.0.2"]')).to_have_text(
            "Post board"
        )
        self.assertIn(b"refresh_on=composer.success", self.source.read_bytes())
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), source)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_canvas_layout_draft_move_and_undo(self):
        p = self.open_board()
        heading = self.preview.locator("h1")
        form = self.preview.locator('[data-hug-node="0.1"]')
        heading.drag_to(form)
        expect(p.locator("#body pre")).to_contain_text("composer")
        self.assertEqual(self.source.read_bytes(), BOARD)
        p.keyboard.press("Escape")
        p.get_by_role("button", name="Edit layout").click()
        heading.drag_to(form)
        expect(self.preview.locator('h1[data-hug-node="0.1"]')).to_be_visible()
        p.keyboard.press("Control+z")
        expect(self.preview.locator('h1[data-hug-node="0.0"]')).to_be_visible()
        self.assertEqual(list(self.project.iterdir()), [self.source])
        self.assertEqual(self.source.read_bytes(), BOARD)

    def test_palette_drag_cancel_and_scaled_drop(self):
        self.start()
        p = self.page
        p.locator("#new").click()
        p.get_by_role("button", name="Create draft").click()
        p.locator("#zoom").select_option(".5")
        item = p.get_by_role("button", name="Add form · calculate_shipping in file.py")
        heading = self.preview.locator("h1")
        expect(heading).to_be_visible()
        item.hover()
        p.mouse.down()
        area = heading.bounding_box()
        p.mouse.move(area["x"] + area["width"] / 2, area["y"] + area["height"] / 2)
        expect(self.preview.locator("h1.drop")).to_have_count(1)
        p.keyboard.press("Escape")
        p.mouse.up()
        expect(self.preview.locator(".drop")).to_have_count(0)
        item.drag_to(p.locator(".brand"))
        expect(self.preview.locator(".outline")).to_have_count(0)
        item.drag_to(heading)
        expect(self.preview.locator(".outline")).to_have_count(1)
        self.assertFalse((self.project / "app.py").exists())

    def test_drag_existing_function_to_page_and_resist_stale_writes(self):
        self.start()
        p = self.page
        p.locator("#new").click()
        p.locator("#new-heading").fill("Shipping quotes")
        p.locator("#new-route").fill("/shipping")
        p.get_by_role("button", name="Create draft").click()
        item = p.get_by_role("button", name="Add form · calculate_shipping in file.py")
        expect(self.preview.locator("h1")).to_have_text("Shipping quotes")
        item.drag_to(self.preview.locator("h1"))
        expect(self.preview.locator(".outline")).to_have_count(1)
        p.locator("#prop-button").fill("Get quote")
        self.review()
        expect(p.locator("#body pre")).to_contain_text('@hug.page("/shipping")')
        self.source.write_bytes(self.original + b"# edited outside\n")
        p.locator(".ack input").check()
        p.get_by_role("button", name="Save changes").click()
        expect(p.locator("#body .warning")).to_be_visible()
        self.assertFalse((self.project / "app.py").exists())
        p.keyboard.press("Escape")
        self.review()
        p.locator(".ack input").check()
        self.save()
        expect(self.preview.locator(".outline")).to_contain_text("Get quote")
        self.assertEqual(
            self.source.read_bytes(), self.original + b"# edited outside\n"
        )

    def test_parameterized_page_has_no_preview_or_fallback_to_root(self):
        self.source.write_bytes(b"""import hug
from pathlib import Path

Path("imported").touch()

@hug.page("/shelf/{section}")
def shelf(section: str):
    return hug.heading(section)
""")
        self.start("shelf")
        p = self.page
        expect(p.locator("#empty")).to_contain_text("Read-only route")
        expect(p.locator("#empty")).to_contain_text("concrete address")
        expect(p.locator("#run")).to_be_disabled()
        expect(p.locator("#try")).to_be_disabled()
        expect(p.locator("#review")).to_be_disabled()
        self.assertIsNone(p.locator("#preview").get_attribute("srcdoc"))
        p.get_by_role("button", name="View Python location").press("Enter")
        expect(p.get_by_role("dialog")).to_contain_text("file.py:7")
        self.assertFalse((self.project / "imported").exists())

    def test_provider_appearing_during_edit_preserves_the_local_draft(self):
        self.source.write_bytes(TRIPWIRE)
        self.start()
        p = self.page
        p.locator("#prop-label").fill("Local mass")
        guarded = b"import hug\n" + TRIPWIRE.replace(
            b"def calculate_shipping",
            b'@hug.ui("/quote", provide={"_actor": identify})\ndef calculate_shipping',
        )
        self.source.write_bytes(guarded)
        p.locator("#compare").click()
        dialog = p.get_by_role("dialog")
        expect(dialog).to_contain_text("declares a provider")
        expect(dialog).to_contain_text("Local mass")
        expect(dialog.get_by_role("button", name="Reapply and review")).to_have_count(0)
        p.get_by_role("button", name="Keep draft").click()
        expect(p.locator("#prop-label")).to_have_value("Local mass")
        p.locator("#compare").click()
        p.get_by_role("button", name="Discard draft and reopen").click()
        expect(p.locator("#empty")).to_contain_text("Read-only form")
        expect(p.locator("#try")).to_be_disabled()
        expect(p.locator("#review")).to_be_disabled()
        expect(p.locator("#checks")).to_be_disabled()
        self.assertIsNone(p.locator("#preview").get_attribute("srcdoc"))
        p.get_by_role("button", name="View Python location").press("Enter")
        expect(dialog.get_by_label("Source location")).to_have_value("file.py:6")
        p.keyboard.press("Escape")
        self.source.write_bytes(TRIPWIRE)
        expect(p.locator("#prop-label")).to_have_value("Weight")
        expect(p.locator("#try")).to_be_enabled()
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_registered_cli_does_not_suggest_live_form(self):
        self.source.write_bytes(
            b"import hug\n@hug.cli()\ndef submit(cost: int): return cost\n"
        )
        self.start("file.py:submit")
        expect(self.page.locator("#properties")).to_contain_text("Registered in Python")
        self.page.locator("#source").click()
        expect(self.page.locator("#body")).to_contain_text("cli")
        location = self.page.get_by_label("Source location")
        expect(location).to_have_value("file.py:3")
        expect(location).not_to_be_editable()
        expect(self.page.locator("#body")).not_to_contain_text("hug ui")
        expect(self.page.locator("#body")).not_to_contain_text("hug web")
        self.assertFalse(self.settings.exists())

    def test_bad_draft_and_external_edit(self):
        self.start()
        p = self.page
        label = p.locator("#prop-label")
        label.fill("")
        expect(p.locator("#problem")).to_contain_text("single-line")
        expect(label).to_have_value("")
        expect(self.preview.locator(".preview-fields")).to_contain_text("Weight")
        label.fill("Parcel mass")
        expect(p.locator("#notice")).to_be_hidden()
        p.evaluate("""() => {
            window.reviewFocus = [];
            document.querySelector("#modal").addEventListener("focusin", event =>
                window.reviewFocus.push(event.target.id || event.target.textContent));
        }""")
        self.review()
        expect(p.get_by_role("region", name="Proposed changes")).to_be_visible()
        self.assertEqual(p.evaluate("window.reviewFocus"), ["Back to design"])
        external = '# human note\n[calculate_shipping]\nbutton = "Estimate"\n'
        self.settings.write_text(external)
        p.get_by_role("button", name="Save changes").click()
        expect(p.locator("#body .warning")).to_contain_text("changed")
        self.assertEqual(self.settings.read_text(), external)
        p.keyboard.press("Escape")
        p.locator("#compare").click()
        p.get_by_role("button", name="Reapply and review").click()
        expect(p.locator("#title")).to_have_text("Review changes")
        expect(p.locator("#body pre")).to_contain_text("Parcel mass")
        self.save()
        self.assertTrue(self.settings.read_text().startswith(external))
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_two_windows_with_divergent_edits(self):
        self.start()
        second = self.tab()
        second.locator("#prop-label").fill("Changed elsewhere")
        self.page.locator("#prop-label").fill("Weight (kg)")
        self.review()
        self.save()
        second.locator("#compare").click()
        expect(second.locator("#body .warning")).to_contain_text("fields.weight.label")
        second.get_by_role("button", name="Keep editing").click()
        expect(second.locator("#prop-label")).to_have_value("Changed elsewhere")
        self.assertNotIn("Changed elsewhere", self.settings.read_text())
        second.locator("#compare").click()
        second.get_by_role("button", name="Discard draft").click()
        expect(second.locator("#prop-label")).to_have_value("Weight (kg)")

    def test_refresh_updates_interrupted_save_notice(self):
        stage = self.project / (".guibuilder-" + "a" * 32 + ".tmp")
        stage.write_bytes(b"draft-canary")
        self.start(".")
        p = self.page
        notice = p.locator("#save-recovery")
        expect(notice).to_contain_text(stage.name)
        expect(notice).not_to_contain_text("draft-canary")
        stage.rename(self.project / "backup.tmp")
        p.locator("#project").click()
        refresh = p.get_by_role("button", name="Refresh list")
        refresh.click()
        expect(notice).to_have_count(0)
        stage.write_bytes(b"second-canary")
        refresh.click()
        expect(notice).to_contain_text(stage.name)
        p.keyboard.press("Escape")
        expect(notice).to_be_visible()
        self.assertEqual(stage.read_bytes(), b"second-canary")

    def test_refresh_list_keeps_search_and_restores_missing_target_with_draft(self):
        self.start(".")
        p = self.page
        dialog = p.get_by_role("dialog")
        p.locator("#prop-label").fill("Package weight")
        p.locator("#project").click()
        search = dialog.get_by_role("searchbox")
        search.fill("express")
        refresh = dialog.get_by_role("button", name="Refresh list")
        extra = self.project / "express.py"
        extra.write_bytes(
            b'from pathlib import Path\nPath("imported").touch()\ndef express(urgent: bool): return urgent\n'
        )
        refresh.press("Enter")
        status = dialog.get_by_role("status")
        expect(status).to_contain_text("1 added")
        expect(search).to_be_focused()
        expect(search).to_have_value("express")
        expect(dialog.locator(".target")).to_contain_text("express.py")
        extra.write_bytes(b"def express(")
        refresh.click()
        expect(status).to_contain_text("previous list is unchanged")
        expect(dialog.locator(".target")).to_contain_text("express.py")
        extra.write_bytes(b"def express(count: int): return count\n")
        self.source.write_bytes(
            self.original.replace(b"calculate_shipping", b"_shipping")
        )
        refresh.click()
        expect(status).to_contain_text("1 updated · 1 removed")
        expect(status).to_contain_text("Your draft is still in this tab")
        search.clear()
        expect(dialog.locator(".target")).to_have_count(1)
        dialog.locator(".target").click()
        dialog.get_by_role("button", name="Keep editing").click()
        expect(p.locator("#prop-label")).to_have_value("Package weight")
        expect(p.locator("#compare")).to_be_visible()
        self.assertFalse(self.settings.exists())
        p.locator("#compare").click()
        expect(dialog.locator("pre")).to_contain_text("Package weight")
        self.source.write_bytes(self.original)
        dialog.get_by_role("button", name="Browse project").click()
        refresh.click()
        expect(status).to_contain_text("1 added")
        dialog.get_by_role("button", name=NAME).click()
        expect(p.locator("#compare")).to_be_hidden()
        expect(p.locator("#prop-label")).to_have_value("Package weight")
        self.review()
        self.save()
        self.assertEqual(
            tomllib.loads(self.settings.read_text())[NAME]["fields"]["weight"]["label"],
            "Package weight",
        )
        self.assertFalse((self.project / "imported").exists())

    def refresh_shipping_draft(self, source, change):
        self.start(".")
        p = self.page
        p.locator("#new").click()
        p.get_by_role("button", name="Create draft").click()
        p.get_by_role("button", name="Add form · calculate_shipping in file.py").click()
        p.locator("#prop-button").fill("Estimate")
        expect(self.preview.locator(".outline .submit-caption")).to_have_text(
            "Estimate"
        )
        props = p.locator("#properties")
        props.get_by_role("checkbox", name="weight").check()
        props.get_by_label("Focus on success").select_option("international")
        self.source.write_bytes(source)
        p.locator("#project").click()
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="Refresh list").press("Enter")
        expect(dialog.get_by_role("status")).to_contain_text(change)
        p.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        return p

    def test_refresh_draft_updates_inputs_without_reselecting_the_form(self):
        source = self.original.replace(b"False):", b"False, express: bool = False):")
        p = self.refresh_shipping_draft(source, "1 updated")
        props = p.locator("#properties")
        expect(p.locator("#prop-button")).to_have_value("Estimate")
        expect(
            props.get_by_text("weight, international, express", exact=True)
        ).to_be_visible()
        expect(props.get_by_role("checkbox", name="weight")).to_be_checked()
        expect(props.get_by_label("Focus on success")).to_have_value("international")
        props.get_by_role("checkbox", name="express").check()
        props.get_by_label("Focus on success").select_option("express")
        self.review()
        diff = p.locator("#body pre")
        expect(diff).to_contain_text('button="Estimate"')
        expect(diff).to_contain_text('clear_on_success=["weight", "express"]')
        expect(diff).to_contain_text('focus_on_success="express"')
        self.assertEqual(self.source.read_bytes(), source)
        self.assertFalse((self.project / "app.py").exists())

    def test_refresh_preserves_unavailable_success_choices_until_removed(self):
        source = self.original.replace(b"weight", b"mass").replace(
            b"international", b"overseas"
        )
        p = self.refresh_shipping_draft(source, "1 updated")
        props = p.locator("#properties")
        missing = props.get_by_role("checkbox", name="weight (unavailable)")
        focus = props.get_by_label("Focus on success")
        expect(missing).to_be_checked()
        expect(focus.locator("option:checked")).to_have_text(
            "international (unavailable)"
        )
        props.get_by_role("checkbox", name="mass").check()
        expect(missing).to_be_checked()
        missing.uncheck()
        expect(missing).to_be_disabled()
        focus.select_option("overseas")
        self.review()
        diff = p.locator("#body pre")
        expect(diff).to_contain_text('clear_on_success=["mass"]')
        expect(diff).to_contain_text('focus_on_success="overseas"')
        self.assertEqual(self.source.read_bytes(), source)
        self.assertFalse((self.project / "app.py").exists())

    def test_refresh_draft_keeps_missing_form_until_explicit_replacement(self):
        source = self.original.replace(b"calculate_shipping", b"shipping_quote")
        p = self.refresh_shipping_draft(source, "1 removed")
        tree = p.locator("#tree")
        tree.get_by_role("button", name="Welcome").click()
        tree.locator('[data-key="0.1"]').click()
        warning = p.locator("#properties").get_by_role("alert")
        expect(warning).to_contain_text("unavailable")
        expect(warning).to_contain_text("calculate_shipping")
        expect(
            p.get_by_role("button", name="Add form · calculate_shipping in file.py")
        ).to_have_count(0)
        add = p.get_by_role("button", name="Add form · shipping_quote in file.py")
        expect(add).to_be_visible()
        p.locator("#properties").get_by_role(
            "button", name="Remove", exact=True
        ).click()
        expect(tree.locator('[data-key="0.1"]')).to_have_count(0)
        add.click()
        expect(tree).to_contain_text("shipping_quote")
        self.review()
        diff = p.locator("#body pre")
        expect(diff).to_contain_text("hug.form(shipping_quote")
        expect(diff).not_to_contain_text("calculate_shipping")
        self.assertEqual(self.source.read_bytes(), source)
        self.assertFalse((self.project / "app.py").exists())

    def test_refresh_empty_project_and_choose_new_page(self):
        self.source.write_bytes(b"# Work in progress\n")
        self.start(".")
        p = self.page
        expect(p.locator("#empty")).to_contain_text("Start with a function or page")
        p.locator("#project").click()
        dialog = p.get_by_role("dialog")
        self.source.write_bytes(
            b'import hug\n@hug.page("/")\ndef collection():\n    return hug.heading("Portfolio")\n'
        )
        dialog.get_by_role("button", name="Refresh list").click()
        expect(dialog.get_by_role("status")).to_contain_text("1 added")
        expect(dialog.locator(".target .tag").first).to_have_text("page")
        dialog.locator(".target").click()
        expect(self.preview.locator("h1")).to_have_text("Portfolio")
        self.assertFalse(self.settings.exists())

    def test_project_search_and_reload(self):
        (self.project / "other.py").write_text("def add(n: int): return n + 2\n")
        self.start(".")
        p = self.page
        p.locator("#project").click()
        p.get_by_role("searchbox", name="Search files and functions").fill("other")
        p.locator(".target").click()
        expect(p.locator("#prop-label")).to_have_value("N")
        (self.project / "other.py").write_text(
            "def add(number: int): return number + 2\n"
        )
        expect(p.locator("#prop-label")).to_have_value("Number")
        self.assertFalse(self.settings.exists())

    def open_board(self, source=BOARD):
        self.source.write_bytes(source)
        self.start("file.py:home")
        expect(self.page.locator("#function")).to_have_text("home")
        expect(self.preview.locator("body > :first-child")).to_have_js_property(
            "tagName", "MAIN"
        )
        expect(self.preview.locator("form, script, [href]")).to_have_count(0)
        return self.page

    def test_trace_only_the_selected_placement_in_design_mode(self):
        source = (
            BOARD[: BOARD.index(b"@hug.page")]
            + b"""
@hug.page("/")
def home():
    left = hug.form(create_post, key="left")
    right = hug.form(create_post, key="right")
    return hug.column(
        hug.heading("Desks"),
        hug.row(left, right),
        hug.table(recent_posts, columns=["text"], key="today", refresh_on=left.success),
        hug.table(recent_posts, columns=["text"], key="archive", invalidate_on=left.success),
        hug.table(recent_posts, columns=["text"], key="other", refresh_on=right.success),
    )
"""
        )
        p = self.open_board(source)
        linked = self.preview.locator("[data-effect]")
        p.locator('#tree [data-key="0.1.0"]').click()
        expect(linked).to_have_count(2)
        expect(linked.first).to_have_attribute("data-effect", "refresh_on")
        linked.first.hover()
        expect(linked.first).to_have_css("outline-color", "rgb(23, 105, 101)")
        expect(linked.last).to_have_attribute("data-effect", "invalidate_on")
        self.assertEqual(
            linked.first.evaluate("e=>getComputedStyle(e).outlineStyle"), "dashed"
        )
        self.assertEqual(
            linked.last.evaluate("e=>getComputedStyle(e).outlineStyle"), "dotted"
        )
        p.get_by_role(
            "button", name="On success, mark stale recent_posts · archive"
        ).press("Enter")
        expect(linked).to_have_count(1)
        expect(linked).to_have_attribute("data-key", "0.1.0")
        p.locator('#tree [data-key="0.1.1"]').click()
        expect(linked).to_have_attribute("data-key", "0.4")
        p.locator("#try").click()
        expect(linked).to_have_count(0)
        self.assertEqual(self.source.read_bytes(), source)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_invalidation_is_distinct_from_refresh_in_review_and_layers(self):
        source = BOARD.replace(b"refresh_on=", b"invalidate_on=")
        p = self.open_board(source)
        p.locator("#checks").click()
        dialog = p.get_by_role("dialog")
        expect(dialog).to_contain_text("Mark stale after composer.success")
        expect(dialog).not_to_contain_text("Refresh after composer.success")
        dialog.get_by_role("button", name="Read · recent_posts").click()
        p.get_by_role("button", name="Marked stale by create_post").click()
        expect(p.get_by_role("button", name="Remove component")).to_have_count(0)
        p.get_by_role("button", name="On success, mark stale recent_posts").press(
            "Enter"
        )
        expect(p.locator("#properties")).to_contain_text("Mark stale on")
        self.assertEqual(self.source.read_bytes(), source)

    def test_review_heading_order_and_follow_automatic_updates(self):
        source = BOARD.replace(
            b'hug.heading("Post board"),',
            b'hug.heading("Post board"), hug.heading("Contribute", level=3),',
        )
        p = self.open_board(source)
        report = p.get_by_role("button", name="Accessibility and behavior")
        report.press("Enter")
        dialog = p.get_by_role("dialog")
        expect(dialog).to_contain_text("H1 is followed by H3")
        expect(dialog).to_contain_text("Clear text. Focus text.")
        expect(dialog).to_contain_text("Refresh after composer.success")
        expect(dialog).to_contain_text("Poll every 30 seconds")
        dialog.get_by_role("button", name="Check heading level").press("Enter")
        expect(p.locator('#tree [data-key="0.1"]')).to_be_focused()
        p.get_by_role("button", name="Edit layout").click()
        p.locator("#prop-level").select_option("2")
        expect(self.preview.locator('h2[data-hug-node="0.1"]')).to_have_text(
            "Contribute"
        )
        report.click()
        expect(dialog).not_to_contain_text("Check heading level")
        dialog.get_by_role("button", name="Read · recent_posts").click()
        expect(p.locator('#tree [data-key="0.3"]')).to_be_focused()
        self.assertEqual(self.source.read_bytes(), source)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_review_repeated_labels_does_not_read_sample_values(self):
        self.source.write_bytes(TRIPWIRE)
        self.start()
        p = self.page
        dialog = p.get_by_role("dialog")
        p.locator("#prop-label").fill("International")
        expect(self.preview.locator('[data-key="weight"] label')).to_contain_text(
            "International"
        )
        p.locator("#try").click()
        self.preview.locator('[name="weight"]').fill("1234567")
        p.locator("#checks").click()
        expect(dialog).to_contain_text("Repeated label · International")
        expect(dialog).not_to_contain_text("1234567")
        expect(dialog).not_to_contain_text("_actor")
        axe = os.environ.get("HUG_AXE_JS")
        if axe:
            p.evaluate(Path(axe).read_text(encoding="utf-8"))
        for width in (1440, 320):
            p.set_viewport_size({"width": width, "height": 780})
            self.assertTrue(dialog.evaluate("d=>d.scrollWidth<=d.clientWidth"))
            if axe:
                self.assertEqual(
                    p.evaluate(
                        "async()=> (await axe.run()).violations.map(v=>[v.id,v.nodes.map(n=>n.target)])"
                    ),
                    [],
                )
        dialog.get_by_role("button", name="Repeated label").press("Enter")
        expect(p.locator('#tree [data-key="international"]')).to_be_focused()
        expect(p.locator("#design")).to_have_attribute("aria-pressed", "true")
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_success_picker_omits_record_groups_and_preserves_unresolved_settings(self):
        source = b"""import hug
from dataclasses import dataclass

@dataclass
class Parcel:
    weight: int

def send(parcel: Parcel, note: str):
    raise AssertionError("no calls")

@hug.page("/")
def home():
    return hug.column(hug.heading("Dispatch"), hug.form(send))
"""
        p = self.open_board(source)
        self.preview.locator('[data-hug-node="0.1"]').click()
        p.get_by_role("button", name="Success settings").click()
        dialog = p.get_by_role("dialog")
        expect(dialog.get_by_role("checkbox")).to_have_count(2)
        expect(dialog.get_by_role("checkbox", name="note")).to_be_visible()
        expect(
            dialog.get_by_role("checkbox", name="parcel.weight", exact=True)
        ).to_be_visible()
        expect(dialog.get_by_role("checkbox", name="parcel", exact=True)).to_have_count(
            0
        )
        expect(dialog.locator("select option")).to_have_text(
            ["No explicit focus", "parcel.weight", "note"]
        )
        dialog.get_by_role("checkbox", name="parcel.weight").check()
        dialog.get_by_label("Focus after success").select_option("parcel.weight")
        dialog.get_by_role("button", name="Review success settings").click()
        expect(dialog.locator("pre")).to_contain_text(
            'clear_on_success=["parcel.weight"]'
        )
        expect(dialog.locator("pre")).to_contain_text(
            'focus_on_success="parcel.weight"'
        )
        dialog.get_by_role("button", name="Back to success settings").click()
        dialog.get_by_role("button", name="Cancel").click()
        self.assertEqual(self.source.read_bytes(), source)
        changed = source.replace(
            b"form(send)", b'form(send, focus_on_success="parcel")'
        )
        self.source.write_bytes(changed)
        expect(p.locator('#tree [data-key="0"]')).to_have_attribute(
            "aria-current", "true"
        )
        self.preview.locator('[data-hug-node="0.1"]').click()
        expect(p.locator("#properties")).to_contain_text("Read-only section")
        expect(p.get_by_role("button", name="Success settings")).to_have_count(0)
        expect(p.locator("#properties")).to_contain_text("Edit it in Python")
        self.assertEqual(self.source.read_bytes(), changed)

    def test_success_settings_reset_both_fields_only_after_a_post(self):
        p = self.open_board()
        self.preview.locator('[data-hug-node="0.1"]').click()
        p.get_by_role("button", name="Success settings").press("Enter")
        dialog = p.get_by_role("dialog")
        review = dialog.get_by_role("button", name="Review success settings")
        expect(review).to_be_disabled()
        email = dialog.get_by_role("checkbox", name="email")
        email.check()
        focus = dialog.get_by_label("Focus after success")
        focus.select_option("email")
        review.click()
        dialog.get_by_role("button", name="Back to success settings").click()
        expect(email).to_be_checked()
        expect(focus).to_have_value("email")
        review.press("Enter")
        self.approve()
        expected = BOARD.replace(
            b'clear_on_success=["text"]', b'clear_on_success=["text", "email"]'
        ).replace(b'focus_on_success="text"', b'focus_on_success="email"')
        self.assertEqual(self.source.read_bytes(), expected)
        with server(self.project, HUG, "dev", "file.py", python=RUNTIME) as url:
            app = self.browser.new_page()
            self.addCleanup(app.close)
            app.goto(url.geturl())
            address = app.get_by_label("Email")
            text = app.get_by_label("Text")
            address.fill("reader@example.com")
            text.fill("   ")
            submit = app.get_by_role("button", name="Create Post")
            submit.click()
            expect(app.get_by_text("whitespace", exact=False).first).to_be_visible()
            expect(address).to_have_value("reader@example.com")
            text.fill("Kiosk post")
            submit.click()
            expect(app.locator("[data-hug-table]")).to_contain_text("Kiosk post")
            expect(text).to_have_value("")
            expect(address).to_have_value("")
            expect(address).to_be_focused()
            expect(app.locator('[aria-invalid="true"]')).to_have_count(0)
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), BOARD)

    def test_review_board_source_and_edges(self):
        marker = b'from pathlib import Path\nPath("imported").touch()\n'
        p = self.open_board(marker + BOARD)
        self.preview.locator('[data-hug-node="0.0"]').click()
        expect(p.locator("#prop-text")).to_have_count(0)
        p.get_by_role("button", name="Edit layout").click()
        text = p.locator("#prop-text")
        expect(text).to_be_focused()
        text.fill("Dispatches")
        expect(self.preview.locator("h1")).to_have_text("Dispatches")
        p.get_by_role("button", name="Text", exact=True).click()
        expect(text).to_have_value("New text")
        text.fill("Use fictional posts.")
        expect(self.preview.locator('[data-hug-node="0.1"]')).to_have_text(
            "Use fictional posts."
        )
        p.locator('#tree [data-key="0.2"]').press("Enter")
        expect(p.locator("#prop-button")).to_be_focused()
        p.locator("#prop-button").fill("Share")
        expect(self.preview.locator(".outline .submit-caption").first).to_have_text(
            "Share"
        )
        expect(p.locator("#properties")).to_contain_text("Clear on success")
        expect(p.locator("#properties")).to_contain_text("Focus on success")
        p.get_by_role("button", name="On success, refresh recent_posts").click()
        expect(p.locator("#properties")).to_contain_text("composer.success")
        expect(p.locator("#properties")).not_to_contain_text("_email")
        self.review()
        expect(p.locator("#body")).to_contain_text("Python file")
        expect(p.locator("#body pre")).to_contain_text('button="Share"')
        self.assertEqual(self.source.read_bytes(), marker + BOARD)
        self.save()
        self.assertEqual(self.source.read_bytes(), marker + expected_board())
        self.assertEqual(list(self.project.iterdir()), [self.source])
        p.reload()
        expect(self.preview.locator("h1")).to_have_text("Dispatches")
        expect(p.locator("#undo")).to_be_disabled()
        expect(p.get_by_role("button", name="Edit layout")).to_be_visible()

    def test_page_composition_undo_drag_and_nesting(self):
        p = self.open_board()
        p.get_by_role("button", name="Edit layout").click()
        first = p.locator('#tree [data-key="0.0"]')
        second = p.locator('#tree [data-key="0.1"]')
        first.press("Alt+ArrowDown")
        expect(second).to_have_text("Post board")
        expect(second).to_be_focused()
        second.drag_to(first)
        expect(first).to_have_text("Post board")
        p.get_by_role("button", name="Duplicate").click()
        expect(second).to_have_text("Post board")
        p.locator("#prop-level").select_option("2")
        expect(self.preview.locator('h2[data-hug-node="0.1"]')).to_have_text(
            "Post board"
        )
        p.get_by_role("button", name="Wrap in row").click()
        expect(second).to_have_text("Row")
        nested = p.locator('#tree [data-key="0.1.0"]')
        expect(nested).to_have_text("Post board")
        p.keyboard.press("Control+z")
        expect(second).to_have_text("Post board")
        p.keyboard.press("Control+Shift+z")
        expect(second).to_have_text("Row")
        p.keyboard.press("Control+z")
        expect(second).to_have_text("Post board")
        p.get_by_role("button", name="Remove").click()
        expect(second).to_have_text("create_post")
        self.assertEqual(self.source.read_bytes(), BOARD)

    def test_reapply_page_wording_after_an_unrelated_python_edit(self):
        p = self.open_board()
        p.locator('#tree [data-key="0.0"]').click()
        p.get_by_role("button", name="Edit layout").click()
        p.locator("#prop-text").fill("Dispatches")
        expect(self.preview.locator("h1")).to_have_text("Dispatches")
        external = b'from pathlib import Path\nPath("imported").touch()\n' + BOARD
        self.source.write_bytes(external)
        p.locator("#compare").click()
        reapply = p.get_by_role("button", name="Reapply and review")
        expect(reapply).to_be_visible()
        newer = b"# edited twice\n" + external
        self.source.write_bytes(newer)
        reapply.press("Enter")
        expect(p.get_by_role("dialog").get_by_role("alert")).to_contain_text("changed")
        p.keyboard.press("Escape")
        expect(p.locator("#prop-text")).to_have_value("Dispatches")
        p.locator("#compare").click()
        reapply.press("Enter")
        diff = p.get_by_role("region", name="Proposed changes")
        expect(diff).to_contain_text("Dispatches")
        expect(diff).not_to_contain_text("imported")
        self.assertEqual(self.source.read_bytes(), newer)
        p.keyboard.press("Escape")
        p.locator("#undo").click()
        expect(self.preview.locator("h1")).to_have_text("Post board")
        p.locator("#redo").click()
        expect(self.preview.locator("h1")).to_have_text("Dispatches")
        self.review()
        self.save()
        self.assertEqual(
            self.source.read_bytes(), newer.replace(b"Post board", b"Dispatches")
        )
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_reapply_rejects_changed_controls_and_structural_drafts(self):
        p = self.open_board()
        p.locator('#tree [data-key="0.0"]').click()
        p.get_by_role("button", name="Edit layout").click()
        p.locator("#prop-text").fill("Dispatches")
        expect(self.preview.locator("h1")).to_have_text("Dispatches")
        changed = BOARD.replace(b"refresh_every=30", b"refresh_every=60")
        self.source.write_bytes(changed)
        p.locator("#compare").click()
        reapply = p.get_by_role("button", name="Reapply and review")
        discard = p.get_by_role("button", name="Discard draft and reopen")
        expect(discard).to_be_visible()
        expect(reapply).to_have_count(0)
        discard.click()
        p.locator('#tree [data-key="0.0"]').click()
        p.get_by_role("button", name="Edit layout").click()
        p.get_by_role("button", name="Text", exact=True).click()
        expect(p.locator("#prop-text")).to_have_value("New text")
        self.source.write_bytes(b"# comment\n" + changed)
        p.locator("#compare").click()
        expect(discard).to_be_visible()
        expect(reapply).to_have_count(0)

    def test_page_conflict_requires_new_review(self):
        p = self.open_board()
        p.locator('#tree [data-key="0.0"]').click()
        p.get_by_role("button", name="Edit layout").click()
        p.locator("#prop-text").fill("Dispatches")
        self.review()
        external = BOARD.replace(b"Post board", b"Announcements")
        self.source.write_bytes(external)
        p.get_by_role("button", name="Save changes").click()
        expect(p.locator("#body .warning")).to_contain_text("changed")
        p.keyboard.press("Escape")
        p.locator("#compare").click()
        expect(p.locator("#body")).to_contain_text("Announcements")
        expect(p.locator("#body")).to_contain_text("Dispatches")
        expect(p.get_by_role("button", name="Reapply and review")).to_have_count(0)
        p.get_by_role("button", name="Discard draft and reopen").click()
        expect(self.preview.locator("h1")).to_have_text("Announcements")
        self.assertEqual(self.source.read_bytes(), external)

    def test_opaque_page_keeps_implementation_private(self):
        source = b"""import hug
@hug.page("/")
def home():
    if permission():
        return hug.text("private-canary")
    return hug.text("Sign in")
"""
        p = self.open_board(source)
        expect(p.get_by_role("button", name="Edit layout")).to_have_count(0)
        expect(p.locator("#inspector .warning")).to_contain_text("unsupported")
        expect(p.locator("body")).not_to_contain_text("private-canary")
        expect(self.preview.locator("body")).not_to_contain_text("private-canary")
        expect(p.locator("#review")).to_be_disabled()
        self.assertEqual(self.source.read_bytes(), source)

    def manage(self, name):
        p = self.page
        p.get_by_role("button", name="Manage page").click()
        p.get_by_role("dialog").get_by_role("button", name=name, exact=True).click()

    def approve(self, label="Save page change"):
        p = self.page
        panel = p.get_by_role("dialog")
        submit = panel.get_by_role("button", name=label, exact=True)
        expect(submit).to_be_disabled()
        expect(panel.locator(".proposed-file h3")).to_have_text("file.py")
        expect(panel.locator("pre")).to_contain_text("@@")
        panel.get_by_role("checkbox").check()
        expect(submit).to_be_enabled()
        submit.click()
        try:
            expect(panel).to_be_hidden()
        except AssertionError as exc:
            notice = panel.get_by_role("alert").all_text_contents()
            raise AssertionError(
                f"{label} left the review open. Alerts {notice}"
            ) from exc

    def test_guarded_page_link_is_inert_until_followed_in_a_live_app(self):
        source = b"""import hug

def identify(request) -> str:
    raise PermissionError

@hug.page("/staff", provide={"_actor": identify})
def staff(*, _actor):
    return hug.text("Team desk")

@hug.page("/")
def home():
    return hug.column(
        hug.heading("Library"),
    )
"""
        self.source.write_bytes(source)
        self.start(".")
        p = self.page
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="home").click()
        self.preview.locator("h1").click()
        p.get_by_role("button", name="Insert component").click()
        dialog.get_by_role("combobox", name="Component", exact=True).select_option(
            "link"
        )
        review = dialog.get_by_role("button", name="Review insertion")
        expect(review).to_be_disabled()
        dialog.get_by_label("Link text").fill("Staff desk")
        expect(review).to_be_disabled()
        dialog.get_by_label("Destination page").select_option("/staff")
        expect(dialog).to_contain_text("reveals its address")
        review.press("Enter")
        expect(dialog).to_contain_text("grants no access")
        expect(dialog.locator("pre")).to_contain_text(
            'hug.link("Staff desk", "/staff")'
        )
        self.assertEqual(self.source.read_bytes(), source)
        self.approve()
        expect(self.preview.locator("[href]")).to_have_count(0)
        self.preview.get_by_text("Staff desk", exact=True).click()
        p.get_by_role("button", name="Edit page link").click()
        dialog.get_by_label("Link text").fill("Staff only")
        dialog.get_by_role("button", name="Review link").press("Enter")
        expect(dialog.locator("pre")).to_contain_text(
            'hug.link("Staff only", "/staff")'
        )
        self.approve()
        self.assertEqual(
            self.source.read_bytes(),
            source.replace(
                b'        hug.heading("Library"),',
                b'        hug.heading("Library"),\n        hug.link("Staff only", "/staff"),',
            ),
        )
        p.reload()
        dialog.get_by_role("button", name="home").click()
        expect(self.preview.get_by_text("Staff only", exact=True)).to_be_visible()
        expect(self.preview.locator("[href]")).to_have_count(0)
        with server(self.project, HUG, "dev", "file.py", python=RUNTIME) as url:
            app = self.browser.new_page()
            self.addCleanup(app.close)
            app.goto(url.geturl())
            link = app.get_by_role("link", name="Staff only")
            with app.expect_response(lambda r: r.url.endswith("/staff")) as denied:
                link.press("Enter")
            self.assertEqual(denied.value.status, 403)
            expect(app.locator("body")).not_to_contain_text("Team desk")

    def test_route_duplicate_refresh_and_remove(self):
        p = self.open_board()
        self.manage("Duplicate page")
        p.get_by_label("New page function").fill("archive")
        p.get_by_label("New route").fill("/history")
        p.get_by_role("button", name="Review change", exact=True).click()
        expect(p.locator(".proposed-file pre")).to_contain_text("def archive")
        self.assertEqual(self.source.read_bytes(), BOARD)
        self.approve()
        expect(p.locator("#function")).to_have_text("archive")
        self.manage("Change route")
        p.get_by_label("New route").fill("/archive")
        p.get_by_role("button", name="Review change", exact=True).click()
        self.approve()
        self.assertIn(b'@hug.page("/archive")', self.source.read_bytes())
        self.manage("Change table refresh")
        p.get_by_label("Refresh after").select_option("")
        p.get_by_role("button", name="Review change", exact=True).click()
        self.approve()
        self.assertEqual(self.source.read_bytes().count(b"refresh_on="), 1)
        self.manage("Remove page")
        p.get_by_role("button", name="Review change", exact=True).click()
        self.approve()
        expect(p.locator("#empty")).to_contain_text("Page removed")
        self.assertEqual(self.source.read_bytes().rstrip(), BOARD.rstrip())
        self.assertFalse((self.project / "board.sqlite3").exists())
        p.locator("#reverse").click()
        self.approve("Undo page change")
        expect(p.locator("#function")).to_have_text("archive")
        p.locator("#reverse").click()
        self.approve("Redo page change")
        expect(p.locator("#empty")).to_contain_text("Page removed")
        self.assertEqual(self.source.read_bytes().rstrip(), BOARD.rstrip())

    def test_attached_page_link_uses_an_existing_destination(self):
        p = self.open_board()
        self.manage("Add page to this file")
        p.get_by_role("button", name="Create draft").click()
        p.get_by_role("button", name="Add link · home").press("Enter")
        p.get_by_label("Link text").fill("Back to posts")
        expect(self.preview.get_by_text("Back to posts", exact=True)).to_be_visible()
        expect(self.preview.locator("[href]")).to_have_count(0)
        self.review()
        expect(p.locator("#body pre")).to_contain_text('hug.link("Back to posts", "/")')
        p.get_by_role("dialog").get_by_role("checkbox").check()
        self.save()
        self.assertTrue(self.source.read_bytes().startswith(BOARD))
        self.assertIn(b'hug.link("Back to posts", "/")', self.source.read_bytes())
        self.assertFalse((self.project / "board.sqlite3").exists())

    def test_attach_discards_without_writing_then_saves_selected_module(self):
        p = self.open_board()
        for discard in (True, False):
            self.manage("Add page to this file")
            expect(p.locator("#new-file")).to_have_value("file.py")
            expect(p.locator("#new-file")).not_to_be_editable()
            p.locator("#new-heading").fill("Archives")
            p.get_by_role("button", name="Create draft").click()
            expect(self.preview.locator("h1")).to_have_text("Archives")
            self.assertEqual(self.source.read_bytes(), BOARD)
            if discard:
                p.locator("#discard").click()
                p.get_by_role("dialog").get_by_role(
                    "button", name="Discard draft"
                ).click()
                expect(p.locator("#function")).to_have_text("home")
                continue
            self.review()
            expect(p.locator("#body pre")).to_contain_text("def archive")
            p.get_by_role("dialog").get_by_role("checkbox").check()
            self.save()
        self.assertTrue(self.source.read_bytes().startswith(BOARD))
        self.assertIn(b'hug.heading("Archives")', self.source.read_bytes())
        self.assertFalse((self.project / "app.py").exists())

    def test_manage_review_expires_on_manual_edit(self):
        p = self.open_board()
        self.manage("Change route")
        p.get_by_label("New route").fill("/other")
        p.get_by_role("button", name="Review change", exact=True).click()
        p.locator(".ack input").check()
        hand_edited = BOARD + b"\n# Local addition\n"
        self.source.write_bytes(hand_edited)
        p.get_by_role("button", name="Save page change").click()
        expect(p.get_by_role("dialog").get_by_role("alert")).to_be_visible()
        self.assertEqual(self.source.read_bytes(), hand_edited)

    @unittest.skipUnless(os.name == "posix", "Private history is Unix only")
    def test_keep_one_page_across_restarts_and_forget(self):
        import tempfile
        from unittest.mock import patch

        with (
            tempfile.TemporaryDirectory() as private,
            patch.dict(
                os.environ, HUG_DESIGNER_HISTORY_DIR=str(Path(private).resolve())
            ),
        ):
            self.start(".")
            p = self.page
            p.locator("#new").click()
            p.get_by_role("button", name="Create draft").click()
            expect(p.locator("#discard")).to_be_visible()
            self.review()
            remember = p.get_by_role(
                "checkbox", name="Remember this creation", exact=False
            )
            expect(remember).not_to_be_checked()
            remember.check()
            p.get_by_role("checkbox", name="I reviewed", exact=False).check()
            self.save()
            p.close()
            self.start(".")
            p = self.page
            expect(p.get_by_role("dialog")).to_be_visible()
            p.keyboard.press("Escape")
            p.locator("#saved-history").click()
            self.confirm_creation_history(
                "Remove created file", "Remove this entire file"
            )
            expect(p.locator("#saved-history")).to_have_text("Redo page creation")
            p.locator("#saved-history").click()
            p.get_by_role("button", name="Forget history").click()
            p.get_by_role("button", name="Forget history").click()
            expect(p.locator("#saved-history")).to_be_hidden()
            self.assertFalse((self.project / "app.py").exists())

    def test_choose_identity_and_inspect_repeated_actions_after_save(self):
        from test_actor_runtime import AUTH, TASKS

        self.source.write_bytes(TASKS)
        (self.project / "auth.py").write_bytes(AUTH)
        self.start(".")
        p = self.page
        p.get_by_role("dialog").get_by_role("button", name="New page").click()
        providers = p.get_by_label("Page access")
        expect(providers).to_have_value("")
        expect(p.locator(".choose-access")).to_contain_text("Anyone who can reach")
        providers.select_option(index=1)
        expect(p.locator(".choose-access")).to_contain_text("PermissionError")
        p.get_by_role("button", name="Create draft").click()
        p.get_by_role("button", name="Add form · save in file.py").click()
        p.locator("#prop-button").fill("Save above")
        expect(self.preview.locator(".outline .submit-caption")).to_have_text(
            "Save above"
        )
        p.get_by_role("button", name="Duplicate", exact=True).click()
        expect(self.preview.locator(".outline .submit-caption")).to_have_count(2)
        p.locator("#prop-button").fill("Save below")
        self.review()
        expect(p.locator("#body pre")).to_contain_text('provide={"_actor": identify}')
        expect(p.locator("#body pre")).to_contain_text('key="save_form_2"')
        expect(p.locator(".review-block")).to_contain_text("PermissionError")
        p.locator(".ack input").check()
        self.save()
        expect(p.locator("#properties")).to_contain_text("auth.py:5")
        expect(p.get_by_role("button", name="Edit layout")).to_have_count(0)
        expect(self.preview.locator(".outline .submit-caption")).to_have_text(
            ["Save above", "Save below"]
        )
        expect(self.preview.locator("body")).not_to_contain_text("_actor")
        self.preview.locator('[data-hug-node="0.1"]').click()
        expect(p.locator("#properties")).to_contain_text("Passed as _actor")
        self.assertFalse((self.project / "imported").exists())
        self.assertFalse((self.project / "read").exists())
        self.assertFalse((self.project / "entries").exists())
        p.locator("#saved-history").click()
        self.confirm_creation_history("Remove created file", "Remove this entire file")
        expect(p.locator("#empty")).to_contain_text("Page creation undone")
        self.assertFalse((self.project / "app.py").exists())

    def test_suggest_page_preserves_selected_order_and_defers_reader(self):
        library = Path(__file__).resolve().parents[1] / "research/acceptance/library.py"
        source = library.read_bytes().split(b"@hug.page")[0]
        self.source.write_bytes(source)
        self.start(".")
        p = self.page
        dialog = p.get_by_role("dialog")
        p.locator("#project").click()
        dialog.get_by_role("button", name="Start from functions").click()
        suggest = dialog.get_by_role("button", name="Suggest layout")
        expect(suggest).to_be_disabled()
        for fn in ("receive", "lend", "shelf"):
            dialog.get_by_label("Find functions").fill(fn)
            checkbox = dialog.get_by_role("checkbox", name=fn)
            checkbox.focus()
            p.keyboard.press("Space")
        suggest.click()
        expect(dialog.locator(".suggested-layout")).to_contain_text("Needs a decision")
        expect(dialog.locator(".change-summary")).to_contain_text("No access provider")
        self.assertEqual(list(self.project.iterdir()), [self.source])
        dialog.get_by_role("button", name="Back to selection").click()
        expect(dialog.get_by_role("checkbox", name="shelf")).to_be_checked()
        suggest.click()
        dialog.get_by_role("button", name="Use draft").click()
        expect(self.preview.locator(".outline .submit-caption")).to_have_text(
            ["Receive", "Lend"]
        )
        self.review()
        diff = dialog.locator("pre").inner_text()
        # Local assignments can be sorted independently of visual order.
        self.assertIn("hug.form(receive", diff)
        self.assertIn("hug.form(lend", diff)
        layout = diff.split("return hug.column(", 1)[1]
        self.assertLess(layout.index("receive_form"), layout.index("lend_form"))
        self.assertNotIn("shelf", diff)
        self.assertNotIn("refresh_on=", diff)
        dialog.locator(".ack input").check()
        self.save()
        self.assertEqual(self.source.read_bytes(), source)
        self.assertEqual(
            sorted(x.name for x in self.project.iterdir()), ["app.py", "file.py"]
        )

    def test_insert_reads_current_public_inputs_of_unreferenced_sibling(self):
        page = b"""import hug

@hug.page("/")
def home():
    return hug.column(hug.heading("Postal desk"))
"""
        self.source.write_bytes(page)
        action = self.project / "actions.py"
        original = b"""from pathlib import Path
Path("imported").touch()

def quote(weight: float):
    return weight
"""
        action.write_bytes(original)
        self.start(".")
        p = self.page
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="home").click()
        expect(p.locator("#function")).to_have_text("home")

        # This page does not import actions.py, so its own revision is unchanged.
        updated = original.replace(
            b"weight: float", b"weight: float, express: bool = False"
        )
        action.write_bytes(updated)
        self.manage("Insert component")
        dialog.get_by_label("Form action").select_option(label="quote · actions.py")
        expect(dialog.get_by_text("weight, express", exact=True)).to_be_visible()
        dialog.get_by_role("button", name="Review insertion").click()
        expect(dialog.locator(".review-block")).to_contain_text("[weight, express]")
        self.assertEqual(self.source.read_bytes(), page)
        self.approve()
        p.locator("#tree").get_by_role("button", name="quote").click()
        p.get_by_role("button", name="Success settings").click()
        expect(dialog.get_by_role("checkbox", name="express")).to_be_visible()
        dialog.get_by_label("Focus after success").select_option("express")
        self.assertEqual(action.read_bytes(), updated)
        self.assertFalse((self.project / "imported").exists())

    def test_cancel_insert_refresh_keeps_the_new_project_picker(self):
        p = self.open_board()
        pending = []

        def pause_refresh(route):
            if route.request.post_data_json["op"] == "rescan":
                pending.append(route)
            else:
                route.continue_()

        # Let the real request finish only after opening a different dialog.
        p.route("**/api", pause_refresh)
        with p.expect_request(
            lambda r: r.url.endswith("/api") and r.post_data_json["op"] == "rescan"
        ):
            p.locator("#properties").get_by_role(
                "button", name="Insert component"
            ).press("Enter")
        expect(p.get_by_role("dialog")).to_be_visible()
        p.keyboard.press("Escape")
        p.locator("#project").click()
        search = p.get_by_label("Search files and functions")
        expect(search).to_be_focused()
        self.assertEqual(len(pending), 1)
        with p.expect_response(lambda r: r.request == pending[0].request) as reply:
            pending[0].continue_()
        reply.value.finished()
        p.keyboard.type("home")
        expect(search).to_have_value("home")
        expect(search).to_be_focused()
        self.assertEqual(self.source.read_bytes(), BOARD)

    def test_insert_on_saved_page_uses_existing_provider_and_explicit_event(self):
        from test_actor_runtime import AUTH, TASKS

        self.source.write_bytes(
            b'import hug\nfrom auth import identify\n\n@hug.page("/", provide={"_actor": identify})\ndef home(*, _actor):\n    return hug.column(hug.heading("Desk"), hug.text("Instructions"))\n'
        )
        (self.project / "auth.py").write_bytes(AUTH)
        (self.project / "tasks.py").write_bytes(TASKS)
        self.start(".")
        p = self.page
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="home").click()
        for i, kind in enumerate(("form", "table"), 1):
            p.locator("#properties").get_by_role(
                "button", name="Insert component"
            ).click()
            dialog.get_by_role("combobox", name="Component", exact=True).select_option(
                kind
            )
            if kind == "form":
                dialog.get_by_label("Form action").select_option(
                    label="save · tasks.py"
                )
                dialog.get_by_label("Local binding").fill("writer")
            else:
                dialog.get_by_label("Table reader").select_option(
                    label="summary · tasks.py"
                )
                dialog.get_by_label("Public columns").fill("count")
                dialog.get_by_label("Refresh after").select_option("writer")
            dialog.get_by_label("Position").select_option(str(i))
            before = self.source.read_bytes()
            dialog.get_by_role("button", name="Review insertion").click()
            expect(dialog.locator("pre")).to_contain_text("from tasks import")
            self.assertEqual(self.source.read_bytes(), before)
            self.approve()
        source = self.source.read_bytes()
        self.assertIn(b'provide={"_actor": identify}', source)
        self.assertIn(b"refresh_on=writer.success", source)
        self.assertIn(b'columns=["count"]', source)
        self.assertFalse((self.project / "read").exists())
        self.assertFalse((self.project / "imported").exists())

    def test_review_moving_a_saved_writer_preserves_the_connection(self):
        before = (
            BOARD.replace(b"\r\n", b"\n")
            .replace(
                b"        composer,\n",
                b'        hug.row(composer, hug.text("Share an update")),\n',
            )
            .replace(
                b"        hug.table(\n",
                b'        hug.column(hug.heading("News", level=2), hug.table(\n',
            )
            .replace(
                b"            refresh_every=30,\n        ),",
                b"            refresh_every=30,\n        )),",
            )
        )
        p = self.open_board(before)

        def layer(key):
            return p.locator(f'#tree [data-key="{key}"]')

        layer("0.1.0").click()
        p.get_by_role("button", name="Move component").press("Enter")
        dialog = p.get_by_role("dialog")
        dialog.get_by_label("Destination").select_option("0.2")
        dialog.get_by_label("Position").select_option("2")
        dialog.get_by_role("button", name="Review move").click()
        expect(dialog.locator("pre")).to_contain_text("composer")
        self.assertEqual(self.source.read_bytes(), before)
        self.approve()
        expect(layer("0.2.2")).to_be_visible()
        moved = self.source.read_bytes()
        self.assertIn(b"refresh_on=composer.success", moved)
        self.assertEqual(
            moved.split(b"return hug.column")[0], before.split(b"return hug.column")[0]
        )
        layer("0.2.2").drag_to(layer("0.1"))
        expect(dialog.locator("pre")).to_contain_text("composer")
        p.keyboard.press("Escape")
        self.assertEqual(self.source.read_bytes(), moved)
        layer("0.2.2").press("Alt+ArrowUp")
        expect(dialog.locator("pre")).to_contain_text("composer")
        self.approve()
        layer("0.2.2").click()
        expect(p.locator("#properties")).to_contain_text("composer.success")
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), moved)
        self.assertFalse((self.project / "board.sqlite3").exists())

    def test_guarded_captions_and_detached_removal(self):
        from test_actor_runtime import AUTH, IMPORTS, PAGE, TASKS

        before = b"import hug\n" + IMPORTS + PAGE
        self.source.write_bytes(before)
        (self.project / "auth.py").write_bytes(AUTH)
        (self.project / "tasks.py").write_bytes(TASKS)
        self.start(".")
        p = self.page
        p.get_by_role("dialog").get_by_role("button", name="home").click()
        self.preview.locator('[data-hug-node="0.0"]').click()
        expect(p.locator("#properties")).to_contain_text("Disconnect the table refresh")
        remove = p.get_by_role("button", name="Remove component", exact=True)
        expect(remove).to_have_count(0)
        self.preview.locator('[data-hug-node="0.2"]').click()
        p.get_by_role("button", name="Edit display text").press("Enter")
        expect(p.locator("#prop-button")).to_be_focused()
        expect(p.locator("#tree [draggable=true]")).to_have_count(0)
        expect(p.get_by_role("button", name="Move up")).to_have_count(0)
        p.locator("#prop-button").fill("Submit request")
        expect(self.preview.locator(".outline .submit-caption").last).to_have_text(
            "Submit request"
        )
        self.review()
        expect(p.locator("#body pre")).to_contain_text('button="Submit request"')
        self.assertEqual(self.source.read_bytes(), before)
        self.save()
        renamed = before.replace(b"Save below", b"Submit request")
        self.assertEqual(self.source.read_bytes(), renamed)
        self.preview.locator('[data-hug-node="0.2"]').click()
        remove.press("Enter")
        expect(p.locator(".proposed-file pre")).to_contain_text("Submit request")
        self.assertEqual(self.source.read_bytes(), renamed)
        self.approve()
        self.assertNotIn(b"Submit request", self.source.read_bytes())
        self.assertIn(b"refresh_on=first.success", self.source.read_bytes())
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), renamed)
        self.assertEqual((self.project / "auth.py").read_bytes(), AUTH)
        self.assertEqual((self.project / "tasks.py").read_bytes(), TASKS)
        self.assertFalse((self.project / "imported").exists())
        self.assertFalse((self.project / "read").exists())

    def test_repair_across_pages_requires_each_choice_and_reverses_both(self):
        page = b"""import hug
from posts import send

@hug.page("/")
def home():
    editor = hug.form(send, clear_on_success=["text"], focus_on_success="text")  # text stays
    return hug.column(hug.heading("Compose a message"), editor)
"""
        sibling = (
            page.replace(b'"/"', b'"/reply"')
            .replace(b"Compose a message", b"Write a reply")
            .replace(b"\n", b"\r\n")
        )
        reply = self.project / "reply.py"
        action = self.project / "posts.py"
        self.source.write_bytes(page)
        reply.write_bytes(sibling)
        action.write_bytes(
            b"def send(text: str): raise RuntimeError('private-canary')\n"
        )
        self.start(".")
        p = self.page
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="home").filter(has_text="file.py").click()
        expect(self.preview.locator("h1")).to_have_text("Compose a message")
        changed = b"def send(message: str, title: str): raise RuntimeError('private-canary')\n"
        action.write_bytes(changed)
        p.locator("#properties").get_by_role(
            "button", name="Repair form references"
        ).click()
        expect(dialog).not_to_contain_text("private-canary")
        entries = dialog.locator(".repair-entry")
        expect(entries.locator("h3")).to_have_text(
            ["file.py · home", "reply.py · home"]
        )
        choices = entries.get_by_role("combobox")
        expect(choices.first).to_be_focused()
        check = dialog.get_by_role("button", name="Review repair")
        expect(check).to_be_disabled()
        choices.first.select_option("message")
        expect(check).to_be_disabled()
        choices.last.select_option("title")
        check.press("Enter")
        files = dialog.locator(".proposed-file")
        expect(files.locator("h3")).to_have_text(["file.py", "reply.py"])
        expect(files.locator("pre").first).to_contain_text('focus_on_success="message"')
        expect(files.locator("pre").last).to_contain_text('focus_on_success="title"')
        dialog.get_by_role("button", name="Back to inputs").click()
        expect(choices.first).to_have_value("message")
        expect(choices.last).to_have_value("title")
        choices.last.select_option("message")
        check.click()
        expect(files.locator("pre").last).to_contain_text('focus_on_success="message"')
        toggle = dialog.get_by_label("Preview affected page")
        expect(toggle.locator("option")).to_have_text(
            ["file.py · home", "reply.py · home"]
        )
        toggle.select_option("1")
        sample = dialog.frame_locator("iframe[title='Proposed page layout']")
        expect(sample.locator("h1")).to_have_text("Write a reply")
        expect(sample.locator("script,form")).to_have_count(0)
        self.assertEqual(self.source.read_bytes(), page)
        self.assertEqual(reply.read_bytes(), sibling)

        def save(label):
            submit = dialog.get_by_role("button", name=label)
            expect(submit).to_be_disabled()
            dialog.get_by_role("checkbox").check()
            submit.click()
            expect(dialog).to_be_hidden()

        save("Save page change")
        for path, old in [(self.source, page), (reply, sibling)]:
            self.assertEqual(path.read_bytes(), old.replace(b'"text"', b'"message"'))
        p.locator("#reverse").click()
        expect(files.locator("pre")).to_have_count(2)
        expect(toggle.locator("option")).to_have_count(2)
        save("Undo page change")
        self.assertEqual(self.source.read_bytes(), page)
        self.assertEqual(reply.read_bytes(), sibling)
        self.assertEqual(action.read_bytes(), changed)

    def test_confirm_renamed_input_updates_success_options_only(self):
        p = self.open_board()
        after = BOARD.replace(b"text: Annotated", b"body: Annotated").replace(
            b"Post(email, text,", b"Post(email, body,"
        )
        self.source.write_bytes(after)
        p.locator("#properties").get_by_role(
            "button", name="Repair form references"
        ).click()
        dialog = p.get_by_role("dialog")
        check = dialog.get_by_role("button", name="Review repair")
        expect(check).to_be_disabled()
        dialog.get_by_label("Replacement input").select_option("body")
        check.click()
        expect(dialog.locator("pre")).to_contain_text('focus_on_success="body"')
        self.assertEqual(self.source.read_bytes(), after)
        self.approve()
        self.assertEqual(
            self.source.read_bytes(),
            after.replace(
                b'clear_on_success=["text"]', b'clear_on_success=["body"]'
            ).replace(b'focus_on_success="text"', b'focus_on_success="body"'),
        )
        expect(p.locator("#properties")).not_to_contain_text("Input changed")
        self.assertFalse((self.project / "board.sqlite3").exists())

    def test_show_connection_hint_without_creating_an_event(self):
        source = BOARD.replace(b"\r\n", b"\n").replace(
            b"            refresh_on=composer.success,\n", b""
        )
        p = self.open_board(source)
        self.preview.locator('[data-hug-node="0.2"]').click()
        p.get_by_role("button", name="Review composer.success").click()
        expect(p.locator("#body pre")).to_contain_text("refresh_on=composer.success")
        self.assertEqual(self.source.read_bytes(), source)
        p.keyboard.press("Escape")
        self.assertFalse((self.project / "board.sqlite3").exists())
        self.assertEqual(self.source.read_bytes(), source)

    def test_search_and_page_through_a_large_reusable_library(self):
        helpers = "".join(
            f'def desk_{n:03}(): return hug.text("Desk {n}")\n' for n in range(1, 101)
        )
        source = (
            "import hug\n"
            + helpers
            + '@hug.page("/")\ndef home(): return hug.column(hug.heading("Library"),hug.heading("Hours",level=2))\n'
        ).encode()
        self.source.write_bytes(source)
        self.start(".")
        p = self.page
        p.get_by_label("Search files and functions").fill("home")
        p.get_by_role("dialog").get_by_role("button", name="home").click()
        expect(p.locator("#function")).to_have_text("home")
        expect(self.preview.locator("h2")).to_have_text("Hours")
        p.set_viewport_size({"width": 320, "height": 780})
        p.locator("#filter").fill("heading")
        expect(p.locator("#tree button")).to_have_count(2)
        p.locator("#filter").press("Tab")
        expect(p.locator('#tree [data-key="0.0"]')).to_be_focused()
        p.keyboard.press("ArrowDown")
        expect(p.locator('#tree [data-key="0.1"]')).to_be_focused()
        p.keyboard.press("ArrowUp")
        expect(p.locator('#tree [data-key="0.0"]')).to_be_focused()
        expect(p.locator("#palette-list .component")).to_have_count(8)
        p.get_by_role("button", name="Next components").press("Enter")
        expect(p.get_by_role("button", name="Add section · desk_009")).to_be_focused()
        p.get_by_role("button", name="Previous components").click()
        expect(p.get_by_role("button", name="Add section · desk_001")).to_be_focused()
        p.locator("#palette-filter").fill("desk_100")
        expect(p.locator("#palette-list .component")).to_have_count(1)
        p.get_by_role("button", name="Add section · desk_100").press("Enter")
        expect(p.get_by_label("Section function")).to_have_value("desk_100")
        self.assertEqual(self.source.read_bytes(), source)

    def test_extract_copy_and_restore_a_display_group(self):
        source = b"""import hug


def unrelated(name: str):
    return name


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Library"),
        hug.row(hug.heading("Pickup", level=2), hug.text("Bring a card.")),
    )
"""
        p = self.open_board(source)
        dialog = p.get_by_role("dialog")
        row = p.locator('#tree [data-key="0.1"]')
        row.press("Enter")
        p.get_by_role("button", name="Create reusable section").press("Enter")
        name = dialog.get_by_label("Section function name")
        name.fill("_private")
        review = dialog.get_by_role("button", name="Review section")
        expect(review).to_be_disabled()
        name.fill("pickup")
        review.press("Enter")
        expect(dialog.locator("pre")).to_contain_text("def pickup()")
        dialog.get_by_role("button", name="Back to section name").click()
        expect(name).to_have_value("pickup")
        review.click()
        self.assertEqual(self.source.read_bytes(), source)
        self.approve()
        extracted = self.source.read_bytes()
        self.assertIn(b"def pickup():", extracted)
        helper = p.get_by_role("button", name="Add section · pickup")
        expect(helper).to_be_visible()
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), source)
        expect(helper).to_have_count(0)
        p.locator("#reverse").click()
        self.approve("Redo page change")
        expect(helper).to_be_visible()
        row.press("Control+c")
        expect(p.locator("#properties")).to_contain_text("Copied pickup")
        p.locator('#tree [data-key="0"]').press("Control+v")
        expect(dialog.locator("pre")).to_contain_text("pickup()")
        self.approve()
        expect(self.preview.locator("[data-hug-section=pickup]")).to_have_count(2)
        self.assertEqual(self.source.read_bytes().count(b"pickup()"), 3)
        row.press("Enter")
        expect(p.get_by_role("button", name="Paste after")).to_have_count(0)
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), extracted)
        p.locator("#project").click()
        expect(dialog).not_to_contain_text("unrelated")

    def test_duplicate_a_connected_group_and_refuse_a_table_alone(self):
        source = b"""import hug


def save(text: str):
    raise AssertionError("no submission")


def recent():
    raise AssertionError("no reads")


@hug.page("/")
def home():
    editor = hug.form(save)
    return hug.row(
        hug.column(editor, hug.table(recent, columns=["text"], refresh_on=editor.success)),
    )
"""
        p = self.open_board(source)
        dialog = p.get_by_role("dialog")
        p.locator('#tree [data-key="0.0.1"]').press("Control+d")
        expect(dialog.locator(".warning")).to_be_visible()
        expect(dialog.get_by_role("button", name="Save page change")).to_have_count(0)
        self.assertEqual(self.source.read_bytes(), source)
        p.keyboard.press("Escape")
        p.locator('#tree [data-key="0.0"]').press("Control+d")
        expect(dialog.locator("#title")).to_have_text(
            "Copy column to position 2 in the outer row"
        )
        expect(dialog.locator("pre")).to_contain_text("editor_copy.success")
        self.approve()
        copied = self.source.read_bytes()
        self.assertEqual(copied.count(b"editor.success"), 1)
        self.assertEqual(copied.count(b"editor_copy.success"), 1)
        self.assertIn(b'key="column_copy"', copied)
        self.assertEqual(copied.count(b"hug.form(save"), 2)
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), source)

    def test_turn_a_shared_caption_into_a_local_input(self):
        source = b"""import hug

def notice():
    return hug.column(hug.heading("Pickup",level=2),hug.text("Monday"))

@hug.page("/")
def home():
    return hug.column(hug.heading("Reservations"),notice())

@hug.page("/east")
def east():
    return hug.column(hug.heading("East desk"),notice())
"""
        self.source.write_bytes(source)
        self.start(".")
        p = self.page
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="east").click()
        section = self.preview.locator("[data-hug-section=notice]")
        section.get_by_text("Monday").click()
        p.get_by_role("button", name="Edit shared text").press("Enter")
        dialog.get_by_label("Text to change").select_option(index=1)
        p.set_viewport_size({"width": 320, "height": 820})
        dialog.get_by_role("checkbox", name="Give each use its own text").press("Space")
        field = dialog.get_by_label("New Python parameter")
        expect(field).to_be_focused()
        hint = dialog.get_by_text("This adds a required keyword-only input")
        bounds = hint.bounding_box()
        self.assertLessEqual(
            bounds["y"] + bounds["height"],
            p.locator("#buttons").bounding_box()["y"] + 1,
        )
        p.set_viewport_size({"width": 1440, "height": 940})
        review = dialog.get_by_role("button", name="Review shared change")
        expect(review).to_be_disabled()
        field.fill("day")
        review.press("Enter")
        expect(dialog.locator("pre")).to_contain_text("def notice(*, day: str)")
        expect(dialog.get_by_label("Preview affected page")).to_be_visible()
        self.assertEqual(self.source.read_bytes(), source)
        self.approve()
        expect(section).to_contain_text("Monday")
        section.get_by_text("Monday").click()
        p.get_by_role("button", name="Edit this use").press("Enter")
        dialog.get_by_label("Text for this use").fill("Tuesday")
        dialog.get_by_role("button", name="Review this use").press("Enter")
        self.approve()
        expect(section).to_contain_text("Tuesday")
        updated = self.source.read_bytes()
        self.assertIn(b'notice(day="Tuesday")', updated)
        self.assertIn(b'notice(day="Monday")', updated)

    def test_reuse_notice_with_different_inputs(self):
        source = b'''import hug

hug.site(accent="#245c90", font="serif-headings")


def desk_notice(*, location: str, hours: str):
    """Developer-only instructions.

    Designer: Display visitor directions at pickup.
    Designer.hours: List staffed times in local time.
    """
    return hug.column(
        hug.heading(location, level=2),
        hug.text(hours),
        hug.text("Bring your library card."),
    )


@hug.page("/")
def loans():
    return hug.column(
        hug.heading("Library loans"),
        desk_notice(location="Main desk", hours="Monday to Friday"),
    )


@hug.page("/returns")
def returns():
    return hug.column(
        hug.heading("Book returns"),
        hug.text("Use the drop box when the desk is closed."),
    )
'''
        self.source.write_bytes(source)
        self.start(".")
        p, frame = self.page, self.preview
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="returns").click()
        p.get_by_label("Search components").fill("staffed")
        expect(p.locator("#palette-list")).to_contain_text("Display visitor directions")
        p.get_by_role("button", name="Add section · desk_notice").press("Enter")
        expect(dialog.get_by_label("Section function")).to_have_value("desk_notice")
        review = dialog.get_by_role("button", name="Review insertion")
        expect(review).to_be_disabled()
        dialog.get_by_label("location · Heading").fill("East entrance")
        hours = dialog.get_by_label("hours · Text")
        expect(hours).to_have_accessible_description(
            "List staffed times in local time."
        )
        expect(dialog).not_to_contain_text("Developer-only instructions")
        hours.fill("Saturday, 9 am to noon")
        review.press("Enter")
        expect(dialog.locator("pre")).to_contain_text("East entrance")
        dialog.get_by_role("button", name="Back to section").click()
        expect(hours).to_have_value("Saturday, 9 am to noon")
        review.click()
        self.approve()
        inserted = self.source.read_bytes()
        use = frame.locator("[data-hug-section=desk_notice]")
        expect(use).to_contain_text("Saturday, 9 am to noon")
        use.get_by_text("East entrance").click()
        p.get_by_role("button", name="Edit this use").click()
        dialog.get_by_label("Input to change").select_option(index=1)
        text = dialog.get_by_label("Text for this use")
        text.fill("Saturday, 8 am to noon")
        dialog.get_by_role("button", name="Review this use").click()
        expect(dialog.locator("pre")).to_contain_text("Saturday, 8 am")
        dialog.get_by_role("button", name="Back to this use").click()
        expect(text).to_have_value("Saturday, 8 am to noon")
        dialog.get_by_role("button", name="Review this use").press("Enter")
        self.approve()
        expect(use).to_contain_text("Saturday, 8 am")
        self.assertEqual(
            self.source.read_bytes(), inserted.replace(b"Saturday, 9", b"Saturday, 8")
        )
        use.get_by_text("East entrance").click()
        p.get_by_role("button", name="Edit shared text").click()
        expect(dialog.locator("select option")).to_have_count(1)
        expect(dialog.get_by_label("Shared text", exact=True)).to_have_value(
            "Bring your library card."
        )
        dialog.get_by_role("button", name="Cancel").click()
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), inserted)

    def test_shared_section_insert_edit_follow_and_reverse(self):
        source = b"""import hug

hug.site(accent="#245c90", font="serif-headings")


def visiting_hours():
    return hug.column(
        hug.heading("Visit the studio", level=2),
        hug.text("Saturday, 10 am to 4 pm"),
    )


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Coastal print studio"),
        hug.text("Small editions printed by hand on the Oregon coast."),
        visiting_hours(),
    )


@hug.page("/classes")
def classes():
    return hug.column(
        hug.heading("Field sketching"),
        hug.text("Bring a sketchbook. Ink and paper are provided."),
    )
"""
        self.source.write_bytes(source)
        self.start(".")
        p, frame = self.page, self.preview
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="classes").click()
        self.manage("Insert component")
        dialog.get_by_role("combobox", name="Component", exact=True).select_option(
            "section"
        )
        insert = dialog.get_by_role("button", name="Review insertion")
        expect(insert).to_be_disabled()
        dialog.get_by_label("Section function").select_option("visiting_hours")
        insert.press("Enter")
        expect(dialog.locator("pre")).to_contain_text("visiting_hours()")
        self.assertEqual(self.source.read_bytes(), source)
        self.approve()
        inserted = self.source.read_bytes()
        self.assertEqual(inserted.count(b"visiting_hours()"), 3)
        use = frame.locator("[data-hug-section=visiting_hours]")
        expect(use).to_have_count(1)
        expect(use).to_contain_text("Saturday, 10 am")
        expect(frame.locator("h1")).to_have_css(
            "font-family", "ui-serif, Georgia, serif"
        )
        use.get_by_text("Visit the studio").click()
        p.get_by_role("button", name="home · 0.2").press("Enter")
        expect(p.locator("#function")).to_have_text("home")
        expect(p.locator("#tree [aria-current=true]")).to_have_text("visiting_hours")
        expect(p.get_by_role("button", name="Move component")).to_have_count(0)
        p.get_by_role("button", name="Edit shared text").press("Enter")
        select = dialog.get_by_label("Text to change")
        select.select_option(index=1)
        wording = dialog.get_by_label("Shared text", exact=True)
        wording.fill("Sunday, noon to 5 pm")
        expect(select).to_be_disabled()
        dialog.get_by_role("button", name="Review shared change").click()
        expect(dialog.locator("pre")).to_contain_text("Sunday, noon")
        affected = dialog.get_by_label("Preview affected page")
        expect(affected).to_be_visible()
        proposed = p.frame_locator("iframe[title='Proposed page layout']")
        expect(proposed.locator("h1")).to_have_text("Coastal print studio")
        affected.select_option(label="classes")
        expect(proposed.locator("h1")).to_have_text("Field sketching")
        expect(proposed.locator("[data-hug-section]")).to_contain_text("Sunday, noon")
        expect(proposed.locator("script, form, [href]")).to_have_count(0)
        dialog.get_by_role("button", name="Back to shared text").click()
        expect(wording).to_have_value("Sunday, noon to 5 pm")
        dialog.get_by_role("button", name="Review shared change").press("Enter")
        self.approve()
        expect(use).to_contain_text("Sunday, noon")
        self.assertEqual(
            self.source.read_bytes(),
            inserted.replace(b"Saturday, 10 am to 4 pm", b"Sunday, noon to 5 pm"),
        )
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), inserted)
        expect(use).to_contain_text("Saturday, 10 am")
        frame.locator("h1").click()
        p.get_by_role("button", name="Edit display text").click()
        expect(p.locator("#tree [draggable=true]")).to_have_count(0)
        expect(p.get_by_label("Insert position")).to_have_count(0)
        edit = p.locator("#prop-text")
        edit.fill("Oregon coast print studio")
        expect(frame.locator("h1")).to_have_text("Oregon coast print studio")
        expect(use).to_contain_text("Saturday, 10 am")
        use.get_by_text("Visit the studio").click()
        expect(p.get_by_role("button", name="Edit shared text")).to_have_count(0)
        expect(p.locator("#properties")).to_contain_text("Save or undo local edits")
        self.review()
        expect(dialog.locator("pre")).to_contain_text("Oregon coast print studio")
        expect(dialog.locator("pre")).not_to_contain_text("Saturday")
        self.assertEqual(self.source.read_bytes(), inserted)
        self.save()
        self.assertEqual(
            self.source.read_bytes(),
            inserted.replace(b"Coastal print studio", b"Oregon coast print studio"),
        )
        expect(use).to_contain_text("Saturday, 10 am")
        use.get_by_text("Visit the studio").click()
        expect(p.get_by_role("button", name="Edit shared text")).to_be_visible()

    def test_replace_missing_navigation_preserves_label_and_theme(self):
        source = b"""import hug
hug.site(
    navigation=[
        ("Home", "/"),
        ("Back issues", "/old"),
    ],
    accent="#245c90",
    font="serif-headings",
)


@hug.page("/")
def home():
    return hug.heading("Field notes")


@hug.page("/archive")
def archive():
    return hug.heading("Past issues")
"""
        self.source.write_bytes(source)
        self.start(".")
        p, frame = self.page, self.preview
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="home").click()
        expect(p.locator("#properties")).to_contain_text("Missing navigation")
        expect(frame.locator("nav")).to_have_count(0)
        self.manage("Site appearance")
        review = dialog.get_by_role("button", name="Review site changes")
        expect(review).to_be_disabled()
        dialog.get_by_label("Replacement for /old").select_option("/archive")
        expect(review).to_be_enabled()
        review.press("Enter")
        expect(dialog.locator("pre")).to_contain_text('("Back issues", "/archive")')
        self.assertEqual(self.source.read_bytes(), source)
        self.approve()
        expect(frame.locator("nav span")).to_have_text(["Home", "Back issues"])
        self.assertEqual(self.source.read_bytes(), source.replace(b"/old", b"/archive"))
        p.locator("#reverse").click()
        expect(dialog.locator(".review-block")).to_contain_text("Undo restores missing")
        self.approve("Undo page change")
        expect(frame.locator("nav")).to_have_count(0)
        self.assertEqual(self.source.read_bytes(), source)
        p.locator("#reverse").click()
        self.approve("Redo page change")
        expect(frame.locator("nav span")).to_have_text(["Home", "Back issues"])

    def test_classic_blue_site_review_inert_preview_and_live_navigation(self):
        source = b"""import hug

@hug.page("/")
def home():
    return hug.column(
        hug.heading("Field notes"),
        hug.text("Observations from the north coast."),
        hug.heading("December", level=2),
        hug.text("Sandpipers gather near the tide pools at dusk."),
    )

@hug.page("/archive")
def archive():
    return hug.column(hug.heading("Archive"), hug.text("November"))
"""
        self.source.write_bytes(source)
        self.start(".")
        p = self.page
        dialog = p.get_by_role("dialog")
        dialog.get_by_role("button", name="home").click()
        self.manage("Site appearance")
        sample = p.frame_locator("iframe[title='Site preview']")
        review = dialog.get_by_role("button", name="Review site changes")
        expect(review).to_be_disabled()
        dialog.get_by_label("Accent color").fill("#efefef")
        expect(dialog.locator(".warning")).to_contain_text("darker")
        expect(review).to_be_disabled()
        dialog.get_by_role("button", name="Classic blue").click()
        expect(review).to_be_enabled()
        expect(sample.locator("h1")).to_have_css(
            "font-family", "ui-serif, Georgia, serif"
        )
        expect(sample.locator("header, nav, [href], form, script")).to_have_count(0)
        self.assertEqual(self.source.read_bytes(), source)
        review.click()
        expect(dialog.locator("pre")).to_contain_text('accent="#245c90"')
        expect(dialog.locator("pre")).not_to_contain_text("navigation")
        dialog.get_by_role("button", name="Back to appearance").click()
        expect(dialog.get_by_label("Typography")).to_have_value("serif-headings")
        dialog.get_by_label("Spacing").select_option("spacious")
        for path, label in (("/archive", "Archive"), ("/", "Field notes")):
            dialog.get_by_label("Page to link").select_option(path)
            dialog.get_by_role("button", name="Add link").click()
            dialog.get_by_label("Label for " + path, exact=True).fill(label)
        dialog.get_by_role("button", name="Move / up", exact=True).click()
        expect(review).to_be_enabled()
        expect(sample.locator("nav span")).to_have_text(["Field notes", "Archive"])
        expect(sample.locator("[href], form, script")).to_have_count(0)
        for width in (320, 1440):
            p.set_viewport_size({"width": width, "height": 870})
            self.assertTrue(
                dialog.evaluate("(dialog)=>dialog.scrollWidth<=dialog.clientWidth")
            )
        review.click()
        expect(dialog.locator("pre")).to_contain_text('("Archive", "/archive")')
        self.assertEqual(self.source.read_bytes(), source)
        self.approve()
        styled = self.source.read_bytes()
        self.assertIn(b'font="serif-headings"', styled)
        self.assertIn(b'spacing="spacious"', styled)
        expect(self.preview.locator("nav span")).to_have_text(
            ["Field notes", "Archive"]
        )
        expect(self.preview.locator("[href]")).to_have_count(0)
        p.locator("#reverse").click()
        self.approve("Undo page change")
        self.assertEqual(self.source.read_bytes(), source)
        expect(self.preview.locator("nav")).to_have_count(0)
        p.locator("#reverse").click()
        self.approve("Redo page change")
        self.assertEqual(self.source.read_bytes(), styled)
        p.reload()
        dialog.get_by_role("button", name="home").click()
        self.preview.locator('[data-hug-node="0.0"]').click()
        p.get_by_role("button", name="Edit layout").click()
        p.locator("#prop-text").fill("Coastal diary")
        expect(self.preview.locator("h1")).to_have_text("Coastal diary")
        expect(self.preview.locator("nav span")).to_have_text(
            ["Field notes", "Archive"]
        )
        expect(self.preview.locator("h1")).to_have_css(
            "font-family", "ui-serif, Georgia, serif"
        )
        self.review()
        self.save()
        self.assertEqual(
            self.source.read_bytes(),
            styled.replace(b'heading("Field notes")', b'heading("Coastal diary")'),
        )
        p.locator("#run").click()
        p.get_by_role("button", name="Trust and run").click()
        with p.context.expect_page() as opened:
            p.get_by_role("link", name="Open running app").click()
        live = opened.value
        live.set_viewport_size({"width": 320, "height": 740})
        expect(live.locator("h1")).to_have_text("Coastal diary")
        expect(live.locator("header")).to_have_count(0)
        expect(live).to_have_title("Coastal diary")
        expect(live.locator("h1")).to_have_css(
            "font-family", "ui-serif, Georgia, serif"
        )
        expect(live.locator("nav a")).to_have_text(["Field notes", "Archive"])
        archive = live.get_by_role("link", name="Archive")
        expect(archive).to_have_css("color", "rgb(36, 92, 144)")
        archive.press("Enter")
        expect(live.locator("h1")).to_have_text("Archive")
        expect(archive).to_have_attribute("aria-current", "page")
        expect(live.locator("body")).not_to_contain_text("Hug")
        live.close()
        p.get_by_role("button", name="Stop app").click()
        expect(p.locator("#run")).to_have_text("Run locally")

    def test_brand_stays_with_the_editor(self):
        self.start()
        expect(self.page.locator(".brand")).to_have_text("hug studio")
        self.assertTrue(self.page.title().endswith(" — hug studio"))
        doc = self.preview
        expect(doc.locator("body > :first-child")).to_have_js_property(
            "tagName", "MAIN"
        )
        expect(doc.locator("main h1")).to_have_text("Calculate Shipping")
        expect(doc.locator("main + footer")).to_contain_text("Preview only")
        expect(doc.locator("body")).not_to_contain_text("hug studio")
        expect(doc.locator("body")).not_to_contain_text("Hug")
        expect(doc.locator("title")).not_to_contain_text("Hug")

    def test_responsive_preview_and_accessibility(self):
        self.start()
        p = self.page
        p.get_by_role("button", name="Phone").click()
        expect(p.locator("#size")).to_contain_text("375 ×")
        p.locator("#zoom").select_option("1")
        expect(p.locator("#size")).to_contain_text("100%")
        expect(self.preview.get_by_role("button")).to_be_disabled()
        axe = os.environ.get("HUG_AXE_JS")
        if axe:
            p.evaluate(Path(axe).read_text(encoding="utf-8"))
        for width in (1440, 1024, 850, 375, 320):
            p.set_viewport_size({"width": width, "height": 800})
            self.assertEqual(p.evaluate("document.body.scrollWidth"), width)
            if axe and width in (1440, 320):
                self.assertEqual(
                    p.evaluate(
                        "async()=> (await axe.run()).violations.map(v=>[v.id,v.nodes.map(n=>n.target)])"
                    ),
                    [],
                )
        p.emulate_media(forced_colors="active", reduced_motion="reduce")
        p.locator("#filter").fill("checkbox")
        expect(p.locator("#tree button")).to_have_count(1)
        p.locator("#tree button").click()
        expect(p.locator("#properties")).to_contain_text("Checkbox")


if __name__ == "__main__":
    unittest.main()
