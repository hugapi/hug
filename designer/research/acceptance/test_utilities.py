"""Edit real examples, then invoke only the trusted copies in a Hug-only worker."""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from test_runtime import EXAMPLES, HUG, SUFFIX, api, server

SAMPLE = "drawer-481-synthetic"
PNG = re.search(
    r"hug run png_to_text (\S+)",
    (EXAMPLES / "image_tool/README.md").read_text(encoding="utf-8"),
)[1]


class Utilities(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        cls.hug = Path(cls.worker).with_name("hug" + SUFFIX)
        subprocess.run(
            [
                cls.worker,
                "-IB",
                "-c",
                (
                    "import hug, packaging, PIL, importlib.util; "
                    "assert importlib.util.find_spec('hug_studio') is None"
                ),
            ],
            check=True,
            timeout=10,
        )
        if HUG.read_bytes() != cls.hug.read_bytes():
            raise RuntimeError("Install the same Hug wheel in both environments.")
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def project(self, folder):
        temp = self.enterContext(
            tempfile.TemporaryDirectory(prefix="hug studio utilities ")
        )
        self.root = Path(temp)
        source = EXAMPLES / folder
        for path in (*source.glob("*.py"), *source.glob("*.hug.toml")):
            shutil.copyfile(path, self.root / path.name)
        if folder == "expenses":
            shutil.copyfile(HERE / "utilities.py", self.root / "utilities.py")
        self.expected = self.sources()
        self.addCleanup(lambda: self.assertEqual(self.expected, self.sources()))

    def sources(self):
        return {p.name: p.read_bytes() for p in self.root.glob("*.py")}

    @contextmanager
    def static_files(self):
        """Instrument both example modules ahead of imports, including Pillow."""
        guarded = {}
        for filename in ("app.py", "file.py"):
            if filename in self.expected:
                marked = re.sub(
                    rb"^(?=import |from )",
                    b'__import__("pathlib").Path("imported").touch()\n',
                    self.expected[filename],
                    count=1,
                    flags=re.MULTILINE,
                )
                self.assertNotEqual(marked, self.expected[filename])
                (self.root / filename).write_bytes(marked)
                guarded[filename] = marked
        try:
            yield
        finally:
            self.assertFalse((self.root / "imported").exists())
            self.assertEqual(self.sources(), self.expected | guarded)
            for name in guarded:
                (self.root / name).write_bytes(self.expected[name])

    def command(self, *args, actor="", status=0):
        process = subprocess.run(
            [self.hug, *args],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=self.worker, EXPENSES_ACTOR=actor),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(process.returncode, status, process.stderr)
        if status:
            self.assertFalse(process.stdout)
            return process.stderr
        return process.stdout.strip()

    @contextmanager
    def live(self, name, actor=""):
        command = ("dev", name) if actor else ("ui", name, "--no-open")
        with (
            patch.dict(os.environ, EXPENSES_ACTOR=actor),
            server(self.root, self.hug, *command, python=self.worker) as url,
            self.browser.new_page() as page,
        ):
            page.set_default_timeout(5000)
            page.goto(url.geturl())
            yield page

    def edit(self, name, labels, caption, sample, controls, *, rows=None, wrap=None):
        """Change the label and caption and prove that the samples stay in the tab."""
        with (
            self.static_files(),
            server(
                self.root, HUG, "design", name, "--no-open", python=sys.executable
            ) as url,
            self.browser.new_page() as page,
        ):
            field = next(iter(labels))
            opened = api(url, "open", target=0)
            self.assertEqual([f["control"] for f in opened["fields"]], controls)
            settings = self.root / opened["settings"]
            expected = (
                tomllib.loads(settings.read_text(encoding="utf-8"))[name]
                if settings.exists()
                else {}
            )
            self.assertEqual(opened["overrides"], expected)
            for invalid in (
                {"wrap_result": "false"},
                {"fields": {field: {"rows": 41}}},
                {"fields": {opened["fields"][-1]["name"]: {"rows": 8}}},
                {"fields": {field: {"control": "file"}}},
                {"result": "image"},
            ):
                api(
                    url,
                    "review",
                    target=0,
                    revision=opened["revision"],
                    overrides=invalid,
                    status=409,
                )
            leaked = []

            def inspect_request(request):
                if (
                    not request.url.startswith(f"http://{url.netloc}/")
                    or SAMPLE in request.url
                    or SAMPLE in (request.post_data or "")
                ):
                    leaked.append(True)

            page.on("request", inspect_request)
            page.set_default_timeout(5000)
            page.goto(url.geturl())
            frame = page.frame_locator("#preview")
            field_selector = f'[name="{field}"]'
            if "title" in expected:
                expect(frame.locator("h1")).to_have_text(expected["title"])
                page.locator('#tree [data-key="@form"]').press("Enter")
                expect(page.get_by_label("Form title", exact=True)).to_have_value(
                    expected["title"]
                )
            for key, label in labels.items():
                page.locator(f'#tree [data-key="{key}"]').click()
                page.locator("#prop-label").fill(label)
                expected.setdefault("fields", {}).setdefault(key, {})["label"] = label
                height = page.get_by_role("combobox", name="Visible rows")
                if key == field and rows is not None:
                    expect(height).to_have_value("8")
                    height.select_option(str(rows))
                    expect(frame.locator(field_selector)).to_have_attribute(
                        "rows", str(rows)
                    )
                    expected["fields"][key]["rows"] = rows
                elif key != field or controls[0] != "text":
                    expect(height).to_have_count(0)
            page.locator('#tree [data-key="@button"]').click()
            page.locator("#prop-button").fill(caption)
            expected["button"] = caption
            expect(frame.get_by_role("button", name=caption)).to_be_disabled()
            page.locator('#tree [data-key="@result"]').click()
            if "result_label" in expected:
                expect(page.locator("#prop-result_label")).to_have_value(
                    expected["result_label"]
                )
                expect(frame.locator(".result h2")).to_have_text(
                    expected["result_label"]
                )
            result = frame.locator("#hug-result")
            if wrap is not None:
                wrapping = page.get_by_role("combobox", name="Line wrapping")
                if not wrap:
                    expect(wrapping).to_have_value("false")
                wrapping.select_option("true")
                expect(result).to_have_css("white-space", "pre-wrap")
                if not wrap:
                    wrapping.select_option("false")
                    expect(result).to_have_attribute("tabindex", "0")
                    expect(result).to_have_css("white-space", "pre")
                expected["wrap_result"] = wrap
            page.locator("#sample").fill(sample + "\n" + SAMPLE)
            expect(result).to_contain_text(SAMPLE)
            self.assertEqual(result.text_content(), sample + "\n" + SAMPLE)
            page.locator("#try").click()
            frame.locator(field_selector).fill(SAMPLE)
            page.locator("#review").click()
            expect(page.locator("#body pre")).to_contain_text(caption)
            expect(page.locator("#body pre")).not_to_contain_text(SAMPLE)
            page.get_by_role("button", name="Save changes").click()
            expect(page.locator("#status")).to_have_text("Saved")
            self.assertFalse(
                leaked, "A sample left the tab or a network request left the editor."
            )
            reopened = api(url, "open", target=0)
            self.assertNotIn(SAMPLE, json.dumps(reopened))
            self.assertEqual(reopened["overrides"], expected)
            self.assertEqual(
                tomllib.loads(settings.read_text(encoding="utf-8"))[name], expected
            )
        return settings

    def submit(self, page, caption, status=200):
        with page.expect_response(lambda r: r.request.method == "POST") as sent:
            page.get_by_role("button", name=caption, exact=True).click()
        self.assertEqual(sent.value.status, status)

    def test_csv_dialect_quoting_and_recovery(self):
        self.project("csv_tool")
        missing = self.command("design", "convert_csv", "--no-open", status=2)
        self.assertIn("Flutter studio bundle for desktop", missing)
        self.assertIn("hug[studio] for --web", missing)
        self.assertIn("hug_studio", missing)
        caption = "Convert rows"
        settings = self.edit(
            "convert_csv",
            {
                "text": "Delimited rows",
                "source": "Input delimiter",
                "target": "Output delimiter",
                "trim": "Trim spaces",
            },
            caption,
            '001,"Oak, Inc.",paid',
            ["text", "select", "select", "checkbox"],
            rows=12,
            wrap=False,
        )
        hidden = "local-file-must-stay-unread"
        (self.root / "private.csv").write_text(hidden)
        with self.live("convert_csv") as page:
            page.set_viewport_size({"width": 320, "height": 800})
            expect(page.locator("h1")).to_have_text("CSV converter")
            cells = page.get_by_label("Delimited rows")
            expect(cells).to_have_attribute("rows", "12")
            expect(page.locator('input[type="file"]')).to_have_count(0)
            cells.fill("private.csv")
            self.submit(page, caption)
            expect(page.locator("#hug-result")).to_have_text("private.csv")
            expect(page.locator(".result h2")).to_have_text("Converted rows")
            self.assertFalse(hidden in page.content())
            cells.fill('"unclosed')
            self.submit(page, caption, 500)
            expect(page.locator("#hug-result")).to_have_count(0)
            expect(cells).to_have_value('"unclosed')
            long = "Meadow " * 18 + "Press"
            cells.fill('001;"Oak, Inc.";  paid \n002;' + long + "; new ")
            page.get_by_label("Input delimiter").select_option("semicolon")
            page.get_by_label("Output delimiter").select_option("comma")
            page.get_by_label("Trim spaces").check()
            self.submit(page, caption)
            result = page.locator("#hug-result")
            expect(result).to_have_css("white-space", "pre")
            expect(result).to_have_attribute("tabindex", "0")
            self.assertEqual(
                result.text_content().splitlines(),
                ['001,"Oak, Inc.",paid', f"002,{long},new"],
            )
            self.assertTrue(result.evaluate("e => e.scrollWidth > e.clientWidth"))
            self.assertLessEqual(
                page.evaluate("document.documentElement.scrollWidth"), 320
            )
            result.press("ArrowRight")
            expect(result).not_to_have_js_property("scrollLeft", 0)
        self.assertIn(
            "invalid_choice",
            self.command("run", "convert_csv", "a", "--target", "pipe", status=2),
        )
        settings.unlink()
        self.assertEqual(self.command("run", "convert_csv", "a,b"), "a\tb")
        with self.live("convert_csv") as page:
            expect(page.get_by_label("Delimited rows")).to_have_count(0)
            expect(page.locator('input[name="text"]')).to_have_count(1)

    def test_multiline_csv_uses_python_hint(self):
        self.project("csv_tool")
        original = (self.root / "file.hug.toml").read_bytes()
        self.edit(
            "spreadsheet_to_csv",
            {"text": "Spreadsheet cells"},
            "Make CSV",
            "code,company",
            ["textarea", "checkbox", "select", "select"],
            wrap=True,
        )
        self.assertEqual((self.root / "file.hug.toml").read_bytes(), original)
        with self.live("spreadsheet_to_csv") as page:
            cells = page.get_by_label("Spreadsheet cells")
            expect(cells).to_have_attribute("rows", "8")
            cells.fill('"Oak')
            self.submit(page, "Make CSV", 400)
            expect(cells).to_have_value('"Oak')
            expect(cells).to_have_attribute("aria-invalid", "true")
            expect(cells).to_have_attribute("data-code", "input_error")
            error_id, hint_id = cells.get_attribute("aria-describedby").split()
            expect(page.locator(f"#{hint_id}")).to_contain_text("non-sensitive")
            expect(page.locator(f"#{error_id}")).to_contain_text(
                "Check the quotation marks and cell lengths"
            )
            expect(page.locator("#hug-result")).to_have_count(0)
            cells.fill("code\tcompany\n001\tOak, Inc.")
            self.submit(page, "Make CSV")
            expect(cells).not_to_have_attribute("aria-invalid", "true")
            expect(page.locator("#hug-result")).to_have_css("white-space", "pre-wrap")
            self.assertEqual(
                page.locator("#hug-result").text_content().splitlines(),
                ["code,company", '001,"Oak, Inc."'],
            )

    def test_still_png_text_path_failure_and_inversion(self):
        self.project("image_tool")
        icon = self.root / "icon.png"
        icon.write_bytes(base64.b64decode(PNG, validate=True))
        self.edit(
            "png_to_text",
            {
                "png": "Base64 PNG",
                "size": "Maximum pixels",
                "invert": "Dark background",
            },
            "Show thumbnail",
            "    @@\n@@@@@@@@@@",
            ["text", "number", "checkbox"],
            wrap=False,
        )
        with self.live("png_to_text") as page:
            expect(page.locator('input[type="file"]')).to_have_count(0)
            page.set_viewport_size({"width": 320, "height": 800})
            expect(page.locator("h1")).to_have_text("PNG to text")
            field = page.get_by_label("Base64 PNG")
            expect(page.locator('input[name="png"]')).to_have_count(1)
            field.fill(icon.name)
            self.submit(page, "Show thumbnail", 500)
            expect(page.locator("#hug-result")).to_have_count(0)
            self.assertFalse(PNG in page.content())
            field.fill(PNG)
            page.get_by_label("Maximum pixels").fill("81")
            self.submit(page, "Show thumbnail", 500)
            expect(field).to_have_value(PNG)
            page.get_by_label("Maximum pixels").fill("5")
            self.submit(page, "Show thumbnail")
            expect(page.locator(".result h2")).to_have_text("Text thumbnail")
            result = page.locator("#hug-result")
            expect(result).to_have_css("white-space", "pre")
            expect(result).to_have_attribute("tabindex", "0")
            self.assertLessEqual(
                page.evaluate("document.documentElement.scrollWidth"), 320
            )
            self.assertEqual(
                page.locator("#hug-result").text_content().splitlines(),
                ["    @@", "    @@", "@@@@@@@@@@", "    @@", "    @@"],
            )
            page.get_by_label("Dark background").check()
            self.submit(page, "Show thumbnail")
            self.assertEqual(
                page.locator("#hug-result").text_content().splitlines()[0], "@@@@  @@@@"
            )
        self.assertEqual(icon.read_bytes(), base64.b64decode(PNG))

    def expense(self, actor, *args, status=0):
        return self.command("run", "expenses.py", *args, actor=actor, status=status)

    def test_command_binding_cannot_be_changed_by_visual_edits(self):
        self.project("expenses")
        self.edit(
            "submit",
            {"purpose": "Business purpose", "amount_cents": "Total in cents"},
            "Log expense",
            "Expense recorded",
            ["text", "number"],
        )
        self.assertFalse((self.root / "expenses.sqlite3").exists())
        self.assertIn(
            "authored bindings", self.command("ui", "submit", "--no-open", status=2)
        )
        self.assertIn("EXPENSES_ACTOR", self.expense("", "recent", status=1))
        self.assertEqual(self.expense("alex", "submit", "Train", "50000"), "1")
        self.expense("alex", "approve", "1", "--actor", "max", status=2)
        self.assertIn("Approval denied", self.expense("jo", "approve", "1", status=1))
        self.assertEqual(self.expense("pat", "recent"), "[]")
        self.assertEqual(self.expense("max", "approve", "1"), "Approved")
        self.assertEqual(
            json.loads(self.expense("alex", "totals")),
            {"approved": 50000, "pending": 0},
        )

    def edit_notebook(self):
        self.command("check", "--strict", "utilities.py")
        self.expected["utilities.py"] = (
            self.expected["utilities.py"]
            .replace(b"My expense notebook", b"Personal expenses")
            .replace(b'button="Show summary"', b'button="Calculate totals"')
        )
        with (
            server(
                self.root, HUG, "design", "personal", "--no-open", python=sys.executable
            ) as url,
            self.browser.new_page() as page,
        ):
            page.set_default_timeout(5000)
            page.goto(url.geturl())
            frame = page.frame_locator("#preview")
            expect(frame.locator("h1")).to_have_text("My expense notebook")
            expect(frame.locator("form")).to_have_count(0)
            page.locator('#tree [data-key="0.0"]').click()
            page.get_by_role("button", name="Edit layout").click()
            page.locator("#prop-text").fill("Personal expenses")
            expect(frame.locator("h1")).to_have_text("Personal expenses")
            page.locator('#tree [data-key="0.8"]').click()
            page.locator("#prop-button").fill("Calculate totals")
            page.locator("#review").click()
            expect(page.locator("#body pre")).to_contain_text(
                'button="Calculate totals"'
            )
            page.get_by_role("button", name="Save changes").click()
            expect(page.locator("#status")).to_have_text("Saved")
        self.assertEqual(self.sources(), self.expected)
        self.assertFalse((self.root / "expenses.sqlite3").exists())

    def test_personal_categories_and_filtering(self):
        self.project("expenses")
        self.edit_notebook()
        self.expense("jo", "submit", "Other desk", "7300")
        with self.live("utilities.py", "alex") as page:
            expect(page.get_by_role("heading", level=1)).to_have_text(
                "Personal expenses"
            )
            expect(page.locator("body")).not_to_contain_text("Other desk")
            for item, cents in (("Train", "50000"), ("Lunch", "850")):
                page.get_by_label("Purpose").fill(item)
                page.get_by_label("Amount Cents").fill(cents)
                self.submit(page, "Record expense", 303)
                expect(page.get_by_role("table")).to_contain_text(item)
                expect(page.get_by_label("Purpose")).to_have_value("")

            def classify(number, category, status=303):
                page.get_by_label("Expense Id").fill(number)
                page.get_by_role("combobox", name="Category").select_option(category)
                self.submit(page, "Set category", status)
                if status == 303:
                    expect(page.get_by_label("Expense Id")).to_have_value("")

            classify("1", "Travel", 403)
            classify("2", "Supplies")
            classify("2", "Travel")
            self.assertEqual(self.expense("max", "approve", "2"), "Approved")
            for state, lines in (
                (
                    "All",
                    [
                        "All expenses · 50,850 cents",
                        "Travel  50,000 cents",
                        "Unfiled  850 cents",
                    ],
                ),
                ("Pending", ["Pending expenses · 850 cents", "Unfiled  850 cents"]),
                (
                    "Approved",
                    ["Approved expenses · 50,000 cents", "Travel  50,000 cents"],
                ),
            ):
                page.get_by_role("combobox", name="Status").select_option(state)
                self.submit(page, "Calculate totals", 303)
                result = page.locator('[data-hug-form="summary"] pre')
                expect(result).to_contain_text(lines[0])
                self.assertEqual(result.text_content().splitlines(), lines)

        with self.live("utilities.py", "max") as page:
            expect(page.locator("body")).not_to_contain_text("Train")
            page.get_by_label("Expense Id").fill("2")
            page.get_by_role("combobox", name="Category").select_option("Meals")
            self.submit(page, "Set category", 403)
        self.assertEqual(
            json.loads(self.expense("alex", "totals")),
            {"pending": 850, "approved": 50000},
        )


if __name__ == "__main__":
    unittest.main()
