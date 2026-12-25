"""Exercise the spreadsheet wrapper's public correction on an installed wheel."""

import html
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import test_runtime
from test_runtime import api_request, request, server

CSV_TOOL = Path(__file__).resolve().parents[1] / "examples" / "csv_tool"
INVALID = 'code\tcompany\n001\t"Oak & <Inc.>'
MESSAGE = "Check the quotation marks and cell lengths in the pasted rows."


class CsvErrors(unittest.TestCase):
    cli = test_runtime.RuntimeTests.cli

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for file in ["app.py", "app.hug.toml", "file.py"]:
            shutil.copy(CSV_TOOL / file, self.root)

    def test_only_the_wrapper_offers_a_field_correction(self):
        wrapped = self.cli("spreadsheet_to_csv", INVALID, code=2)
        self.assertEqual(wrapped.stdout, "")
        self.assertIn(MESSAGE, wrapped.stderr)
        for private in ["Oak", "near line", "Traceback"]:
            self.assertNotIn(private, wrapped.stderr)
        direct = self.cli("convert_csv", INVALID, "--source", "tab", code=1)
        self.assertIn("Check the CSV near line", direct.stderr)
        self.assertNotIn("input_error", direct.stderr)

    def test_edit_the_retained_rows_and_resubmit(self):
        with server(self.root, "spreadsheet_to_csv") as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            cookie = cookie.split(";")[0]
            self.assertIn('aria-describedby="hug-field-text-hint"', page)
            self.assertIn("Input delimiter", page)
            self.assertIn("Output delimiter", page)
            rows = INVALID.replace("\t", ";")

            def submit(rows):
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
                return request(
                    host,
                    {
                        "text": rows,
                        "trim": "true",
                        "source": "semicolon",
                        "target": "tab",
                        "_hug_csrf": token,
                    },
                    Cookie=cookie,
                )

            status, _, page = submit(rows)
            self.assertEqual(status, 400)
            self.assertIn(MESSAGE, page)
            self.assertNotIn("near line", page)
            self.assertNotIn("<Inc.>", page)
            field = re.search(r"<textarea [^>]+>(.*?)</textarea>", page, re.DOTALL)
            self.assertIn('data-code="input_error"', field[0])
            self.assertIn('aria-invalid="true"', field[0])
            self.assertIn(
                'aria-describedby="hug-field-text-error hug-field-text-hint"', field[0]
            )
            self.assertIn('href="#hug-field-text"', page)
            self.assertEqual(html.unescape(field[1]).strip(), rows)
            self.assertRegex(page, r'name="trim"[^>]*checked')
            for name, value in [("source", "semicolon"), ("target", "tab")]:
                select = re.search(
                    rf'<select [^>]*name="{name}"[^>]*>(.*?)</select>', page, re.DOTALL
                )
                self.assertIn(f'<option value="{value}" selected>', select[1])
            status, _, page = submit(rows + '"')
            self.assertEqual(status, 200)
            self.assertNotIn(MESSAGE, page)
            self.assertNotIn('aria-invalid="true"', page)
            self.assertIn('class="unwrapped" tabindex="0"', page)
            answer = re.search(
                r'<pre id="hug-result"[^>]*>(.*?)</pre>', page, re.DOTALL
            )
            self.assertEqual(
                html.unescape(answer[1]).splitlines(),
                ["code\tcompany", "001\tOak & <Inc.>"],
            )

    def test_bad_choices_fail_before_conversion_and_unexpected_errors_stay_private(
        self,
    ):
        (self.root / "file.py").write_text(
            "class InvalidCSV(ValueError): pass\n"
            'def convert_csv(*args, **kwargs): raise ValueError("private detail")\n',
            encoding="utf-8",
        )
        with server(self.root, "spreadsheet_to_csv") as host:
            for source, expected in [("pipe", 400), ("comma", 500)]:
                _, cookie, page = request(host)
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
                status, _, answer = request(
                    host,
                    {"text": "1,2", "source": source, "_hug_csrf": token},
                    Cookie=cookie.split(";")[0],
                )
                self.assertEqual(status, expected)
                self.assertNotIn("private detail", answer)
                self.assertNotIn(MESSAGE, answer)
                if expected == 400:
                    self.assertIn("invalid_choice", answer)

    def test_route_with_providers_keeps_callback_failure_private(self):
        with (self.root / "app.py").open("a", encoding="utf-8") as app:
            app.write("""
def member(request):
    return "member"

@hug.post("/convert", provide={"_actor": member})
def protected(text: str, *, _actor: str):
    return spreadsheet_to_csv(text)
""")
        with server(self.root, "app.py", dev=True) as host:
            status, body = api_request(host, "/convert", json.dumps({"text": INVALID}))
            self.assertEqual(status, 500)
            self.assertNotIn(MESSAGE.encode(), body)
            self.assertNotIn(b"input_error", body)
            status, body = api_request(host, "/convert", json.dumps({"text": "a\tb"}))
            self.assertEqual((status, json.loads(body)), (200, "a,b"))

    def test_guarded_page_can_correct_a_public_field_only_after_access(self):
        with (self.root / "app.py").open("a", encoding="utf-8") as app:
            app.write("""
def member(request):
    if request.authorization != "test":
        raise PermissionError
    return "member"

def convert(text: str, *, _actor: str):
    return spreadsheet_to_csv(text)

@hug.page("/", provide={"_actor": member})
def home(*, _actor):
    return hug.form(convert)
""")
        with server(self.root, "app.py", dev=True) as host:
            status, cookie, page = request(host, Authorization="test")
            self.assertEqual(status, 200)
            form = dict(
                re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
            )
            form["text"] = INVALID
            cookie = cookie.split(";")[0]
            status, _, denied = request(host, form, Cookie=cookie)
            self.assertEqual(status, 403)
            self.assertNotIn(MESSAGE, denied)
            status, _, corrected = request(
                host, form, Cookie=cookie, Authorization="test"
            )
            self.assertEqual(status, 400)
            self.assertIn(MESSAGE, corrected)
