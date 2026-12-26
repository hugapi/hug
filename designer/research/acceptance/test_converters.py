"""Installed visual editing, then real field corrections in two trusted paste forms."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from base64 import b64decode
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from test_runtime import EXAMPLES, HUG, SUFFIX, api, request, server

ICON = re.search(
    r"hug run png_to_text (\S+)",
    (EXAMPLES / "image_tool/README.md").read_text(encoding="utf-8"),
)[1]
PLUS = "    @@\n    @@\n@@@@@@@@@@\n    @@\n    @@"
SAMPLE = "synthetic-result-4291"
CATALOG = "spreadsheet_to_csv"
THUMB = "thumbnail"
PNG_LABELS = {
    "png": "Paste PNG data",
    "size": "Maximum side",
    "invert": "Invert shading",
}
CSV_LABELS = {
    "text": "Catalog rows",
    "source": "Read as",
    "target": "Write as",
    "trim": "Remove surrounding spaces",
}
PRESENT = {
    CATALOG: {
        "title": "Convert a catalog",
        "button": "Reformat catalog",
        "result_label": "Converted catalog",
        "result_hint": "Review formulas before importing into a spreadsheet.",
    },
    THUMB: {
        "title": "Print a small icon",
        "button": "Render text",
        "result_label": "Shaded thumbnail",
        "result_hint": "Copy into a fixed-width font. Whitespace matters.",
    },
}


class Converters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        cls.hug = Path(cls.worker).with_name("hug" + SUFFIX)
        if HUG.read_bytes() != cls.hug.read_bytes():
            raise RuntimeError("Use matching Hug wheels.")
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.environ.get("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def copy(self, name):
        self.name = name
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Converters "))
        )
        source = EXAMPLES / ("csv_tool" if name == CATALOG else "image_tool")
        for path in (*source.glob("*.py"), *source.glob("*.hug.toml")):
            shutil.copyfile(path, self.root / path.name)
        self.labels = CSV_LABELS if name == CATALOG else PNG_LABELS
        self.props = PRESENT[name]

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}

    def design(self):
        before = self.files()
        for name, content in before.items():
            if name.endswith(".py"):
                guarded = re.sub(
                    rb"^(?=import |from )",
                    b'open("imported","w").close()\n',
                    content,
                    count=1,
                    flags=re.MULTILINE,
                )
                self.assertNotEqual(content, guarded)
                (self.root / name).write_bytes(guarded)
        staged = self.files()
        with (
            server(
                self.root, HUG, "design", self.name, "--no-open", python=sys.executable
            ) as url,
            self.browser.new_page() as page,
        ):
            page.set_default_timeout(6000)
            sent = []

            def monitor(req):
                if not req.url.startswith(f"http://{url.netloc}/") or any(
                    x in req.url + (req.post_data or "") for x in (SAMPLE, ICON[:24])
                ):
                    sent.append(True)

            page.on("request", monitor)
            page.goto(url.geturl())
            preview = page.frame_locator("#preview")
            loaded = api(url, "open", target=0)
            companion = loaded["settings"]
            expected = loaded["overrides"] | self.props | {"wrap_result": False}
            fields = expected.setdefault("fields", {})

            def choose(key):
                page.locator(f'#tree [data-key="{key}"]').press("Enter")

            choose("@form")
            page.get_by_label("Form title", exact=True).fill(self.props["title"])
            for key, label in self.labels.items():
                choose(key)
                page.locator("#prop-label").fill(label)
                fields.setdefault(key, {})["label"] = label
                if key == "text":
                    expect(
                        page.get_by_role("combobox", name="Visible rows")
                    ).to_have_count(0)
                    expect(preview.locator('[name="text"]')).to_have_attribute(
                        "rows", "8"
                    )
            choose("@button")
            page.locator("#prop-button").fill(self.props["button"])
            choose("@result")
            page.locator("#prop-result_label").fill(self.props["result_label"])
            page.locator("#prop-result_hint").fill(self.props["result_hint"])
            page.get_by_role("combobox", name="Line wrapping").select_option("false")
            page.locator("#sample").fill(SAMPLE)
            expect(preview.locator("#hug-result")).to_have_text(SAMPLE)
            page.locator("#try").click()
            page.get_by_role("button", name="Phone").click()
            first = next(iter(self.labels))
            control = preview.locator(f'[name="{first}"]')
            sample = ICON if self.name == THUMB else SAMPLE
            control.fill(sample)
            expect(
                preview.get_by_role("button", name=self.props["button"])
            ).to_be_disabled()
            state = page.get_by_role("combobox", name="Preview state")
            for key, effect in [
                ("invalid", "Check"),
                ("loading", "Waiting"),
                ("busy", "Wait a moment"),
                ("failed", "Check what happened"),
                ("denied", "access"),
                ("empty", "No results"),
                ("long", "ExampleReference"),
            ]:
                state.select_option(key)
                expect(preview.locator("[data-example]")).to_contain_text(effect)
                expect(control).to_have_value(sample)
                expect(
                    preview.locator("form,script,img,[href],input[type=file]")
                ).to_have_count(0)
            page.get_by_role("button", name="Return to design").click()
            page.keyboard.press("Control+s")
            diff = page.locator("#body pre")
            expect(diff).to_contain_text(self.props["result_hint"])
            self.assertEqual(self.files(), staged)
            page.get_by_role("button", name="Save changes").click()
            expect(page.locator("#status")).to_have_text("Saved")
            self.assertEqual(api(url, "open", target=0)["overrides"], expected)
            saved = (self.root / companion).read_bytes()
            settings = tomllib.loads(before[companion].decode())
            self.assertEqual(
                tomllib.loads(saved.decode()), settings | {self.name: expected}
            )
            self.assertEqual(self.files(), staged | {companion: saved})
            page.reload()
            choose("@result")
            expect(page.locator("#sample")).to_have_value("")
            expect(preview.locator(".result h2")).to_have_text(
                self.props["result_label"]
            )
            expect(control).not_to_have_value(sample)
            self.assertFalse(sent, "A sample or external request left the editor.")
        for name, original in before.items():
            if name.endswith(".py"):
                (self.root / name).write_bytes(original)
        self.assertEqual(self.files(), before | {companion: saved})

    def live(self):
        self.url = self.enterContext(
            server(
                self.root, self.hug, "ui", self.name, "--no-open", python=self.worker
            )
        )
        page = self.enterContext(
            self.browser.new_page(
                java_script_enabled=False, viewport={"width": 320, "height": 820}
            )
        )
        page.set_default_timeout(6000)
        page.goto(self.url.geturl())
        denied = request(
            self.url,
            body=b"png=untrusted&text=untrusted",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            status=403,
        )[0]
        self.assertNotIn("untrusted", denied)
        expect(page).to_have_title(self.props["title"])
        expect(page.locator("input[type=file],img,#hug-result")).to_have_count(0)
        return page

    def submit(self, page, status):
        with page.expect_response(lambda r: r.request.method == "POST") as result:
            page.get_by_role("button", name=self.props["button"], exact=True).press(
                "Enter"
            )
        self.assertEqual(result.value.status, status)
        if status != 413:
            expect(page.locator("h1")).to_have_text(self.props["title"])
            self.assertTrue(
                page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
        return len(result.value.request.post_data_buffer)

    def recover(self, page, field, rejected):
        expect(page.get_by_role("heading", level=1)).to_have_text("Form too large")
        expect(page.locator("body")).to_contain_text("65536 bytes")
        expect(page.locator("body")).to_contain_text("The action did not run")
        expect(page.locator("form,#hug-result")).to_have_count(0)
        self.assertNotIn(rejected[:40], page.content())
        self.assertNotIn("_hug_csrf", page.content())
        with page.expect_response(lambda r: r.request.is_navigation_request()) as fresh:
            page.get_by_role("link", name="Open a fresh form").press("Enter")
        self.assertEqual((fresh.value.status, fresh.value.request.method), (200, "GET"))
        expect(page).to_have_title(self.props["title"])
        expect(field).to_have_value("")

    def correction(self, page, key, reason):
        field = page.locator(f'[name="{key}"]')
        expect(field).to_have_attribute("aria-invalid", "true")
        expect(field).to_have_attribute("data-code", "input_error")
        expect(page.locator("#hug-result")).to_have_count(0)
        error = field.get_attribute("aria-describedby").split()[0]
        expect(page.locator("#" + error)).to_contain_text(reason)
        summary = page.locator(".errors a")
        expect(summary).to_contain_text(self.labels[key])
        summary.press("Enter")
        expect(field).to_be_focused()

    def result(self, page, expected):
        expect(page.locator(".errors,[aria-invalid=true]")).to_have_count(0)
        expect(page.locator(".result h2")).to_have_text(self.props["result_label"])
        if hint := self.props.get("result_hint"):
            expect(page.locator(".result")).to_contain_text(hint)
        out = page.locator("#hug-result")
        expect(out).to_have_css("white-space", "pre")
        expect(out).to_have_attribute("tabindex", "0")
        self.assertEqual(out.text_content(), expected)

    def test_delimiters(self):
        self.copy(CATALOG)
        self.design()
        page = self.live()
        data = page.get_by_label("Catalog rows")
        expect(data).to_have_attribute("rows", "8")
        expect(page.get_by_label("Read as")).to_have_value("tab")
        expect(page.get_by_label("Write as")).to_have_value("comma")
        large = "migrating-public-catalog-" * 3000
        data.fill(large)
        self.assertGreater(self.submit(page, 413), 65536)
        self.recover(page, data, large)
        data.fill('001;"Oak')
        page.get_by_label("Read as").select_option("semicolon")
        page.get_by_label("Write as").select_option("tab")
        trim = page.get_by_label("Remove surrounding spaces")
        trim.check()
        self.submit(page, 400)
        self.correction(page, "text", "quotation marks")
        expect(data).to_have_value('001;"Oak')
        expect(trim).to_be_checked()
        expect(page.get_by_label("Read as")).to_have_value("semicolon")
        expect(page.get_by_label("Write as")).to_have_value("tab")
        data.fill('001;"Oak, Inc.";  paid \n002;"Birds\nand Bees";   =1+2')
        self.submit(page, 200)
        self.result(page, '001\tOak, Inc.\tpaid\n002\t"Birds\nand Bees"\t=1+2')
        page.get_by_label("Write as").select_option("comma")
        self.submit(page, 200)
        self.result(page, '001,"Oak, Inc.",paid\n002,"Birds\nand Bees",=1+2')

    def test_thumbnail(self):
        self.copy(THUMB)
        self.design()
        page = self.live()
        data = page.get_by_label("Paste PNG data")
        size = page.get_by_label("Maximum side")
        # This is a paste form. A filename is data, even when it exists.
        icon = self.root / "sample.png"
        icon.write_bytes(b64decode(ICON))
        data.fill(icon.name)
        self.submit(page, 400)
        self.correction(page, "png", "Paste a still PNG")
        self.assertNotIn(ICON, page.content())
        data.fill(ICON)
        size.fill("81")
        self.submit(page, 400)
        self.correction(page, "size", "1 to 80")
        expect(data).to_have_value(ICON)
        size.fill("5")
        self.submit(page, 200)
        self.result(page, PLUS)
        page.get_by_label("Invert shading").check()
        self.submit(page, 200)
        self.result(page, "@@@@  @@@@\n@@@@  @@@@\n\n@@@@  @@@@\n@@@@  @@@@")
        self.assertEqual(icon.read_bytes(), b64decode(ICON))

    def test_transport_boundaries(self):
        # Use stock settings here, with the same inputs as the converter study.
        self.copy(THUMB)
        self.labels = {"png": "PNG data"}
        self.props = tomllib.loads(self.files()["app.hug.toml"].decode())[THUMB]
        fixtures = json.loads(
            subprocess.run(
                [self.worker, "-IB", HERE / "png_cases.py"],
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            ).stdout
        )
        self.assertEqual(fixtures["plus"], [ICON, PLUS])
        page = self.live()
        data = page.locator('[name="png"]')
        for name, (sample, expected) in fixtures.items():
            with self.subTest(sample=name):
                expect(data).to_be_visible()
                data.fill(sample)
                status = 413 if name == "expanded" else 400 if expected is None else 200
                count = self.submit(page, status)
                if os.environ.get("GUIBUILDER_MEASURE"):
                    print(
                        name,
                        len(b64decode(sample)),
                        len(sample),
                        count,
                        status,
                        flush=True,
                    )
                if status == 413:
                    self.assertGreater(count, 65536)
                    self.assertEqual(expected, "@@")
                    self.recover(page, data, sample)
                    continue
                self.assertLessEqual(count, 65536)
                # Current paste forms redraw all input, including the whole image.
                self.assertTrue(
                    data.input_value() == sample, "Pasted value did not round trip."
                )
                if expected is None:
                    self.correction(page, "png", "Paste a still PNG")
                else:
                    self.result(page, expected)
        data.fill(ICON)
        self.submit(page, 200)
        self.result(page, PLUS)


if __name__ == "__main__":
    unittest.main()
