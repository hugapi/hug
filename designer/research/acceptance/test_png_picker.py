"""Real PNG picker in a trusted worker. Designer and preview remain inert."""

import ast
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
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tests")]
from test_converters import ICON, PLUS
from test_runtime import EXAMPLES, HUG, SUFFIX, api, request, server

UPLOAD = "upload_thumbnail"
FILENAME = "Orchard draft 928.png"
MARKER = "private-png-928"
PNG = b64decode(ICON, validate=True)


class Picker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.python = os.environ["GUIBUILDER_HUG_ONLY_PYTHON"]
        cls.hug = Path(cls.python).with_name("hug" + SUFFIX)
        if cls.hug.read_bytes() != HUG.read_bytes():
            raise RuntimeError("Install matching Hug wheels.")
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.environ.get("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Image check "))
        )
        folder = EXAMPLES / "image_tool"
        for p in (*folder.glob("*.py"), *folder.glob("*.hug.toml")):
            shutil.copyfile(p, self.root / p.name)
        self.app = self.root / "app.py"
        self.settings = self.root / "app.hug.toml"

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}

    def inert(self, frame):
        picker = frame.locator("input[type=file]")
        expect(picker).to_be_disabled()
        expect(picker).to_have_attribute("accept", "image/png")
        self.assertIsNone(picker.get_attribute("name"))
        self.assertIsNone(picker.get_attribute("value"))
        expect(frame.locator("form,script,[href],img")).to_have_count(0)
        expect(frame.locator("body")).to_contain_text("24000 bytes")
        expect(frame.locator("body")).to_contain_text("File selection is disabled")

    def design(self):
        original = self.files()
        for path in self.root.glob("*.py"):
            marked = re.sub(
                rb"^(?=import |from )",
                b'open("imported","w").close()\n',
                original[path.name],
                count=1,
                flags=re.MULTILINE,
            )
            self.assertNotEqual(original[path.name], marked)
            path.write_bytes(marked)
        guarded = self.files()
        with (
            server(
                self.root, HUG, "design", UPLOAD, "--no-open", python=sys.executable
            ) as url,
            self.browser.new_page() as p,
        ):
            p.set_default_timeout(6000)
            opened = api(url, "open", target=0)
            self.assertEqual(
                [x["control"] for x in opened["fields"]], ["file", "number", "checkbox"]
            )
            for override in ({"rows": 5}, {"control": "text"}, {"max_bytes": 99999}):
                api(
                    url,
                    "review",
                    target=0,
                    revision=opened["revision"],
                    overrides={"fields": {"png": override}},
                    status=409,
                )
            p.goto(url.geturl())
            frame = p.frame_locator("#preview")
            self.inert(frame)
            p.locator('#tree [data-key="png"]').press("Enter")
            expect(p.locator("#properties")).to_contain_text("24000 bytes")
            expect(p.locator("#properties")).to_contain_text("image/png")
            p.locator("#prop-label").fill("Local icon")
            expect(frame.get_by_label("Local icon")).to_be_disabled()
            p.locator("#try").click()
            self.inert(frame)
            size = frame.locator('[name="size"]')
            expect(size).to_be_focused()

            self.inert(frame)
            p.get_by_role("button", name="Return to design").click()
            p.locator('#tree [data-key="@result"]').press("Enter")
            p.locator("#prop-result_label").fill("Printable icon")
            p.keyboard.press("Control+s")
            expect(p.locator("#body pre")).to_contain_text("Local icon")
            expect(p.locator("#body pre")).to_contain_text("Printable icon")
            self.assertEqual(self.files(), guarded)
            p.get_by_role("button", name="Save changes").click()
            expect(p.locator("#status")).to_have_text("Saved")
            p.reload()
            expect(frame.get_by_label("Local icon")).to_be_disabled()
            self.inert(frame)
            updated = self.settings.read_bytes()
            settings = tomllib.loads(original[self.settings.name].decode())
            settings[UPLOAD]["fields"]["png"]["label"] = "Local icon"
            settings[UPLOAD]["result_label"] = "Printable icon"
            self.assertEqual(tomllib.loads(updated.decode()), settings)
        with (
            server(self.root, HUG, "ui", "--preview", UPLOAD, "--no-open") as url,
            self.browser.new_page() as page,
        ):
            page.goto(url.geturl())
            self.inert(page)
            request(url, body=b"", status=405)
        self.assertEqual(self.files(), guarded | {self.settings.name: updated})
        for path in self.root.glob("*.py"):
            path.write_bytes(original[path.name])
        self.assertEqual(self.files(), original | {self.settings.name: updated})

    def start(self):
        self.url = self.enterContext(
            server(self.root, self.hug, "ui", UPLOAD, "--no-open", python=self.python)
        )
        self.page = page = self.enterContext(
            self.browser.new_page(
                java_script_enabled=False, viewport={"width": 320, "height": 800}
            )
        )
        page.set_default_timeout(6000)
        page.goto(self.url.geturl())
        expect(page.locator("form")).to_have_attribute("enctype", "multipart/form-data")
        self.pick = page.locator("input[type=file]")
        expect(self.pick).to_be_enabled()
        expect(self.pick).to_have_attribute("accept", "image/png")
        expect(page.locator("body")).to_contain_text("including embedded metadata")
        expect(page.locator("body")).to_contain_text("filename")
        self.posts = []
        page.on(
            "request",
            lambda req: self.posts.append(req.method) if req.method == "POST" else None,
        )

    def choose(self, data):
        before = len(self.posts)
        self.pick.set_input_files(
            {"name": FILENAME, "mimeType": "image/png", "buffer": data}
        )
        self.assertEqual(self.pick.evaluate("p=>p.files[0].size"), len(data))
        self.assertEqual(len(self.posts), before)

    def private(self, body):
        for text in (FILENAME, MARKER, ICON, "Traceback"):
            self.assertNotIn(text, body)

    def submit(self, status):
        count = len(self.posts)
        with self.page.expect_response(lambda r: r.request.method == "POST") as sent:
            self.page.get_by_role("button", name="Send PNG and convert").press("Enter")
        response = sent.value
        self.assertEqual(response.status, status)
        self.assertEqual(len(self.posts), count + 1)
        self.assertTrue(
            response.request.headers["content-type"].startswith("multipart/form-data")
        )
        self.private(response.text())
        if status in (200, 400):
            expect(self.pick).to_have_value("")
            self.assertTrue(
                self.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
        if status == 400:
            expect(self.page.locator(".errors")).to_contain_text(
                "Select the file again"
            )
            expect(self.page.locator("#hug-result")).to_have_count(0)

    def test_selected_file_in_preview_and_review(self):
        before = self.files()
        with (
            server(
                self.root, HUG, "design", UPLOAD, "--no-open", python=sys.executable
            ) as url,
            self.browser.new_page() as page,
        ):
            page.set_default_timeout(6000)
            page.goto(url.geturl())
            frame = page.frame_locator("#preview")
            self.inert(frame)
            page.locator('#tree [data-key="png"]').press("Enter")
            page.locator("#try").click()
            size = frame.locator('[name="size"]')
            expect(size).to_be_focused()
            page.get_by_role("combobox", name="Preview state").select_option("invalid")
            expect(frame.get_by_label("PNG file")).to_have_attribute(
                "aria-invalid", "true"
            )
            expect(size).not_to_have_attribute("aria-invalid", "true")
            page.get_by_role("button", name="Return to design").click()
            page.locator('#tree [data-key="size"]').press("Enter")
            frame.locator('[data-key="png"]').click()
            expect(page.locator("#prop-label")).to_have_value("PNG file")
            page.locator("#checks").click()
            panel = page.get_by_role("dialog")
            panel.get_by_role("button", name="PNG file").press("Enter")
            expect(page.locator('#tree [data-key="png"]')).to_be_focused()
            self.assertEqual(self.files(), before)

    def test_choose_clear_replace_and_correct(self):
        self.design()
        before = self.files()
        self.start()
        expect(self.page.get_by_label("Local icon")).to_be_enabled()
        self.choose(PNG)
        self.pick.set_input_files([])
        expect(self.pick).to_have_value("")
        self.choose(MARKER.encode())
        self.choose(PNG)
        self.assertEqual(self.posts, [])
        size = self.page.locator('[name="size"]')
        invert = self.page.locator('[name="invert"]')
        size.fill("81")
        invert.check()
        self.submit(400)
        expect(size).to_have_value("81")
        expect(invert).to_be_checked()
        self.page.locator(".errors a").press("Enter")
        expect(size).to_be_focused()
        size.fill("5")
        invert.uncheck()
        self.choose(PNG)
        self.submit(200)
        expect(self.page.locator(".result h2")).to_have_text("Printable icon")
        self.assertEqual(self.page.locator("#hug-result").text_content(), PLUS)
        self.assertEqual(self.files(), before)

    def test_picker_is_standalone_only(self):
        original = self.files()
        with server(
            self.root, HUG, "design", ".", "--no-open", python=sys.executable
        ) as url:
            records = {rec["name"]: rec for rec in api(url, "project")["targets"]}
            self.assertTrue(records[UPLOAD]["standalone_only"])
            self.assertFalse(records["thumbnail"]["standalone_only"])
            form = {
                "kind": "form",
                "target": {"path": "app.py", "name": UPLOAD},
                "binding": "editor",
                "clear_on_success": [],
            }
            intent = {
                "kind": "create_page",
                "path": "gallery.py",
                "name": "home",
                "route": "/",
                "root": {"kind": "column", "children": [form]},
            }
            api(url, "create", intent=intent, mode="review", status=409)
            form["target"]["name"] = "thumbnail"
            proposal = api(url, "create", intent=intent, mode="review")
            self.assertIn("thumbnail", proposal["diff"])
            self.assertEqual(self.files(), original)

    def instrument(self, fail=False):
        # A disposable test-only variant counts invocations without retaining bytes.
        text = self.app.read_text(encoding="utf-8")
        (upload,) = (
            node
            for node in ast.parse(text).body
            if isinstance(node, ast.FunctionDef) and node.name == "upload_thumbnail"
        )
        # Count at handler entry, independently of the image conversion helper.
        start = upload.body[1 if ast.get_docstring(upload) is not None else 0]
        lines = text.splitlines(keepends=True)
        probe = "    with open('calls', 'a', encoding='ascii') as log:\n        log.write('1')\n"
        if fail:
            probe += "    raise RuntimeError(png)\n"
        lines.insert(start.lineno - 1, probe)
        self.app.write_text("".join(lines), encoding="utf-8")

    def calls(self):
        path = self.root / "calls"
        return path.stat().st_size if path.exists() else 0

    def test_picker_rejects_unauthorized_and_oversized_submissions(self):
        self.instrument()
        self.start()
        reply = self.page.request.post(
            self.url.geturl(),
            multipart={
                "png": {
                    "name": FILENAME,
                    "mimeType": "image/png",
                    "buffer": MARKER.encode(),
                },
                "_hug_csrf": "wrong",
            },
        )
        self.assertEqual(reply.status, 403)
        self.private(reply.text())
        self.assertEqual(self.calls(), 0)
        self.choose(MARKER.encode() + b"0" * 65536)
        self.submit(413)
        expect(self.page.locator("h1")).to_have_text("Form too large")
        self.assertEqual(self.calls(), 0)
        self.page.get_by_role("link", name="Open a fresh form").press("Enter")
        expect(self.pick).to_have_value("")
        self.choose(PNG)
        self.submit(200)
        self.assertEqual(self.calls(), 1)

    def test_real_selection_bytes_and_recovery(self):
        self.instrument()
        self.start()
        fixtures = json.loads(
            subprocess.run(
                [self.python, "-IB", HERE / "png_cases.py"],
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            ).stdout
        )
        total = 0
        for name, (encoded, answer) in fixtures.items():
            with self.subTest(case=name):
                data = b64decode(encoded, validate=True)
                self.choose(data)
                self.assertEqual(self.calls(), total)
                self.submit(200 if answer is not None else 400)
                if len(data) <= 24000:
                    total += 1
                self.assertEqual(self.calls(), total)
                if answer is None:
                    code = "file_too_large" if len(data) > 24000 else "input_error"
                    expect(self.pick).to_have_attribute("data-code", code)
                    self.page.locator(".errors a").press("Enter")
                    expect(self.pick).to_be_focused()
                else:
                    self.assertEqual(
                        self.page.locator("#hug-result").text_content(), answer
                    )
        self.choose(PNG)
        self.submit(200)
        self.assertEqual(self.calls(), total + 1)

    def test_unexpected_handler_error_is_generic(self):
        self.instrument(fail=True)
        self.start()
        self.choose(MARKER.encode())
        self.submit(500)
        self.assertEqual(self.calls(), 1)
        self.private(self.page.content())
        self.assertFalse((self.root / FILENAME).exists())


if __name__ == "__main__":
    unittest.main()
