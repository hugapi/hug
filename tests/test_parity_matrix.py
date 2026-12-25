"""Exercise the same disposable catalog through installed adapters and saved evidence."""

import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from html import unescape
from pathlib import Path

from test_runtime import HUG, api_request, request, server

CATALOG = """
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import hug

@dataclass
class Book:
    title: str
    _shelf_note: str

def catalog(count: int, *, shelf: Literal["new", "archive"] = "new") -> hug.Page[Book]:
    '''Read books from a shelf.'''
    with Path(__file__).with_name("calls").open("a") as log:
        log.write("!")
    books = [Book(f"<{shelf} {i}>", "private-marker") for i in range(min(count, 10))]
    return hug.Page(books, next_cursor="next" if shelf == "new" else None)
"""


def content(body):
    return body["content"]["application/json"]["schema"]


class ParityMatrix(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "app.py"
        self.source.write_text(CATALOG)
        self.calls = self.root / "calls"

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            check=False,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        self.check_private(result.stdout + result.stderr)
        if status == 2:
            self.assertFalse(result.stdout)
            return result.stderr.decode("utf-8")
        self.assertFalse(result.stderr)
        return result.stdout

    def check_private(self, data):
        for marker in (b"_shelf_note", b"private-marker"):
            self.assertNotIn(marker, data)

    def test_documentation_and_plain_python(self):
        self.assertIn(b"Read books from a shelf.", self.cli("docs", "catalog"))
        self.assertFalse(self.calls.exists())
        app = runpy.run_path(str(self.source))
        page = app["catalog"](1)
        self.assertEqual(page.next_cursor, "next")
        self.assertEqual(page.items, (app["Book"]("<new 0>", "private-marker"),))
        self.assertEqual(self.calls.read_text(), "!")

    def test_schema_to_diagnostics_and_correction(self):
        with (
            server(self.root, "catalog", api=True) as api,
            server(self.root, "catalog") as ui,
        ):
            status, raw = api_request(api, "/openapi.json")
            self.assertEqual(status, 200)
            self.check_private(raw)
            post = json.loads(raw)["paths"]["/catalog"]["post"]
            schema = content(post["requestBody"])
            fields = schema["properties"]
            (number,) = schema["required"]
            (choice,) = [key for key in fields if "enum" in fields[key]]
            self.assertEqual((number, choice), ("count", "shelf"))
            self.assertEqual(fields[number]["type"], "integer")
            options = fields[choice]["enum"]
            self.assertEqual(options, ["new", "archive"])
            self.assertEqual(fields[choice]["default"], "new")
            self.check_schema(post, "title")

            status, cookie, page = request(ui)
            self.assertEqual(status, 200)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            cookie = cookie.split(";")[0]

            def submit(values):
                return request(ui, values | {"_hug_csrf": token}, Cookie=cookie)

            self.assertEqual(request(ui, {number: 2}, Cookie=cookie)[0], 403)
            # Derive mutations from the actual schema. Own the expected diagnostics independently.
            valid = {number: 2, choice: options[-1]}
            for values, field, code in (
                ({choice: options[-1]}, number, "required"),
                (valid | {number: "bad"}, number, "invalid_integer"),
                (valid | {choice: options[-1] + "-other"}, choice, "invalid_choice"),
            ):
                with self.subTest(code=code):
                    args = [str(values[number])] if number in values else []
                    diagnostic = self.cli(
                        "run", "catalog", *args, f"--{choice}", values[choice], status=2
                    )
                    self.assertIn(f"{field} / {code}", diagnostic)
                    status, raw = api_request(api, "/catalog", json.dumps(values))
                    self.assertEqual(status, 400)
                    self.check_private(raw)
                    (issue,) = json.loads(raw)["errors"]
                    self.assertEqual((issue["field"], issue["code"]), (field, code))

                    status, _, page = submit(values)
                    self.assertEqual(status, 400)
                    self.check_private(page.encode())
                    self.assertIn(f'href="#hug-field-{field}"', page)
                    self.assertIn(f'id="hug-field-{field}-error"', page)
                    self.assertRegex(
                        page,
                        rf'name="{field}"[^>]*data-code="{code}"[^>]*aria-invalid="true"',
                    )
                    self.assertNotIn('id="hug-result"', page)
                    if field == number:
                        self.assertIn('<option value="archive" selected>', page)
                    else:
                        self.assertRegex(page, r'name="count"[^>]*value="2"')
                    self.assertFalse(self.calls.exists())

            # Correct the same session. The last page has a null cursor.
            expected = b'{"items":[{"title":"<archive 0>"},{"title":"<archive 1>"}],"next_cursor":null}'
            status, _, page = submit(valid)
            self.assertEqual(status, 200)
            self.check_private(page.encode())
            self.assertNotIn('aria-invalid="true"', page)
            result = re.search(r'<pre id="hug-result">(.*?)</pre>', page, re.DOTALL)[1]
            self.assertIn("&lt;archive 0&gt;", result)
            self.assertEqual(json.loads(unescape(result)), json.loads(expected))
            self.assertEqual(self.calls.read_text(), "!")
            self.assertEqual(
                api_request(api, "/catalog", json.dumps(valid)), (200, expected)
            )
            self.assertEqual(self.calls.read_text(), "!!")
            answer = self.cli("run", "catalog", "2", "--shelf", "archive")
            self.assertEqual(answer.splitlines(), [expected])
            self.assertEqual(self.calls.read_text(), "!!!")

    def check_schema(self, operation, field):
        page = content(operation["responses"]["200"])
        self.assertFalse(page["additionalProperties"])
        self.assertCountEqual(page["required"], ["items", "next_cursor"])
        row = {
            "type": "object",
            "properties": {field: {"type": "string"}},
            "required": [field],
            "additionalProperties": False,
        }
        self.assertEqual(
            page["properties"],
            {
                "items": {"type": "array", "items": row},
                "next_cursor": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            },
        )

    def test_paged_field_rename_matches_public_bytes(self):
        for field in ("title", "label"):
            self.source.write_text(
                CATALOG.replace("title: str", f"{field}: str")
                + '\nhug.post("/catalog")(catalog)\n'
            )
            snapshot = self.cli("inspect", "--runtime", "app.py", "--json")
            (binding,) = json.loads(snapshot)["bindings"]
            self.assertEqual(
                binding["output_types"],
                {
                    "items": "list[record]",
                    f"items.{field}": "str",
                    "next_cursor": "optional[str]",
                },
            )
            (self.root / field).write_bytes(snapshot)
            schema = self.cli("inspect", "--runtime", "app.py", "--openapi")
            self.check_schema(json.loads(schema)["paths"]["/catalog"]["post"], field)
            self.assertFalse(self.calls.exists())
            with server(self.root, "app.py", dev=True) as host:
                status, raw = api_request(host, "/catalog", '{"count":1}')
                self.assertEqual(status, 200)
                self.assertEqual(
                    raw,
                    b'{"items":[{"FIELD":"<new 0>"}],"next_cursor":"next"}'.replace(
                        b"FIELD", field.encode()
                    ),
                )
            self.assertEqual(self.calls.read_text(), "!")
            self.calls.unlink()
        report = json.loads(
            self.cli("diff", "--strict", "--json", "title", "label", status=1)
        )
        self.assertCountEqual(
            [(item["kind"], item["field"]) for item in report["changes"]],
            [("output_removed", "items.title"), ("output_added", "items.label")],
        )
        self.assertFalse(self.calls.exists())

    def test_unresolved_items_keep_the_whole_page_unknown(self):
        self.source.write_text(
            CATALOG.replace("hug.Page[Book]", "hug.Page[dict]")
            + '\nhug.post("/catalog")(catalog)\n'
        )
        snapshot = self.cli("inspect", "--runtime", "app.py", "--json")
        (binding,) = json.loads(snapshot)["bindings"]
        self.assertIsNone(binding["output"])
        schema = self.cli("inspect", "--runtime", "app.py", "--openapi")
        operation = json.loads(schema)["paths"]["/catalog"]["post"]
        self.assertEqual(content(operation["responses"]["200"]), {})
        self.assertFalse(self.calls.exists())
