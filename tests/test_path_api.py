"""Exercise captured fields through installed HTTP routes and OpenAPI export."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

from test_runtime import HUG, api_request, server

APP = """
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
import hug

def member(request):
    Path("acquired").touch()
    if request.authorization != "test member":
        raise PermissionError
    return "member"

@dataclass
class Order:
    copies: int

@hug.get("/shelves/{shelf}/books/{book_id}", provide={"_actor": member})
@hug.post("/shelves/{shelf}/books/{book_id}", provide={"_actor": member})
def price(book_id: int, order: Order, shelf: Literal["art", "science"], gift: bool = False, *, _actor) -> int:
    Path("called").touch()
    assert _actor == "member" and type(book_id) is int and type(order.copies) is int
    return book_id * order.copies + int(gift) + (100 if shelf == "science" else 0)

@hug.post("/archive/{book_id}")
def archive(book_id: int) -> int:
    Path("called").touch()
    return book_id

@hug.get("/labels/{slug}")
def label(slug: str) -> str:
    Path("called").touch()
    return slug
"""

ROUTE = "/shelves/{shelf}/books/{book_id}"
BOOK = "/shelves/science/books/7"
QUERY = "?order.copies=3&gift=true"
BODY = '{"order":{"copies":3},"gift":true}'
MEMBER = {"Authorization": "test member"}


class PathAPI(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp)
        self.script = self.root / "app.py"
        self.script.write_text(APP, encoding="utf-8")

    def untouched(self):
        for marker in ("acquired", "called"):
            self.assertFalse((self.root / marker).exists(), marker)

    def export(self, valid=True):
        result = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py", "--openapi"],
            cwd=self.root,
            check=False,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.untouched()
        self.assertNotIn("_actor", result.stdout)
        if not valid:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["paths"]

    def test_path_fields_leave_the_query_and_body_schemas(self):
        paths = self.export()
        get, post = paths[ROUTE]["get"], paths[ROUTE]["post"]
        self.assertNotEqual(get["operationId"], post["operationId"])
        self.assertNotIn("requestBody", get)
        path_args = post["parameters"]
        self.assertEqual(get["parameters"][:2], path_args)
        self.assertEqual([p["name"] for p in path_args], ["shelf", "book_id"])
        for param in path_args:
            self.assertEqual(param["in"], "path")
            self.assertTrue(param["required"])
            self.assertNotIn("default", param["schema"])
        self.assertEqual(path_args[0]["schema"]["enum"], ["art", "science"])
        self.assertEqual(path_args[1]["schema"], {"type": "integer", "format": "int64"})
        remaining = get["parameters"][2:]
        self.assertEqual([p["name"] for p in remaining], ["order.copies", "gift"])
        self.assertTrue(all(p["in"] == "query" for p in remaining))
        body = post["requestBody"]["content"]["application/json"]["schema"]
        self.assertEqual(set(body["properties"]), {"order", "gift"})
        self.assertEqual(body["required"], ["order"])
        self.assertEqual(body["properties"]["order"]["required"], ["copies"])
        self.assertFalse(body["additionalProperties"])
        archive = paths["/archive/{book_id}"]["post"]["requestBody"]
        self.assertTrue(archive["required"])
        empty = archive["content"]["application/json"]["schema"]
        self.assertEqual(empty["properties"], {})
        self.assertEqual(empty["required"], [])
        self.assertFalse(empty["additionalProperties"])

    def test_both_methods_require_the_grant_and_use_typed_inputs(self):
        with server(self.root, "app.py", dev=True) as host:
            for path, body in [(BOOK + QUERY, None), (BOOK, BODY)]:
                self.assertEqual(api_request(host, path, body)[0], 403)
            self.assertFalse((self.root / "called").exists())
            for path, body in [(BOOK + QUERY, None), (BOOK, BODY)]:
                self.assertEqual(api_request(host, path, body, **MEMBER), (200, b"122"))
            self.assertEqual(api_request(host, "/archive/7", "{}"), (200, b"7"))
            status, result = api_request(host, "/labels/A+B%20%C3%89")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(result), "A+B É")
            self.assertEqual(api_request(host, "/openapi.json")[0], 404)

    def test_bad_values_and_duplicate_sources_stop_before_acquisition(self):
        with server(self.root, "app.py", dev=True) as host:
            for path, body, field, code in [
                (BOOK + QUERY + "&book_id=7", None, "book_id", "duplicate_source"),
                (BOOK + "?%62ook_id=7", BODY, "book_id", "duplicate_source"),
                (
                    BOOK,
                    json.dumps(json.loads(BODY) | {"shelf": "science"}),
                    "shelf",
                    "duplicate_source",
                ),
                (BOOK, BODY.replace("3", '"3"'), "order.copies", "invalid_integer"),
                (BOOK + "?extra=3", BODY, "extra", "unexpected_source"),
                (
                    BOOK.replace("7", "bad-canary") + QUERY,
                    None,
                    "book_id",
                    "invalid_integer",
                ),
                (BOOK.replace("7", "bad-canary"), BODY, "book_id", "invalid_integer"),
                (
                    BOOK.replace("science", "bad-canary"),
                    BODY,
                    "shelf",
                    "invalid_choice",
                ),
            ]:
                with self.subTest(path=path, body=body):
                    status, raw = api_request(host, path, body, **MEMBER)
                    self.assertEqual(status, 400, raw)
                    self.assertNotIn(b"bad-canary", raw)
                    issues = json.loads(raw)["errors"]
                    self.assertIn(
                        (field, code), [(e["field"], e["code"]) for e in issues]
                    )
                    if code == "duplicate_source":
                        self.assertIn("only in the path", issues[0]["message"])
                    self.untouched()
            for payload in ("", "[]", "null", '{"book_id":7}', '{"extra":false}'):
                self.assertEqual(api_request(host, "/archive/7", payload)[0], 400)
            self.assertEqual(
                api_request(host, "/archive/7", "{}", **{"Content-Type": "text/plain"})[
                    0
                ],
                415,
            )
            self.untouched()

    def test_text_schema_and_decoder_agree_on_whole_segments(self):
        label = self.export()["/labels/{slug}"]["get"]
        schema = label["parameters"][0]["schema"]
        self.assertEqual(schema["minLength"], 1)
        forbidden = re.compile(schema["not"]["pattern"])

        with server(self.root, "app.py", dev=True) as host:
            for text in (
                "bad/one",
                "a\\b",
                "50%",
                ".",
                "..",
                "a\x00",
                "a\n",
                "\x7f",
                "\x85",
                "\x9f",
                "A+B É",
                "...",
                "v.1",
                "\xa0",
            ):
                with self.subTest(text=text):
                    status, raw = api_request(host, "/labels/" + quote(text, safe=""))
                    if forbidden.search(text):
                        self.assertEqual(status, 400, raw)
                    else:
                        self.assertEqual(status, 200, raw)
                        self.assertEqual(json.loads(raw), text)

    def test_invalid_encoded_path_is_rejected_without_echo(self):
        with server(self.root, "app.py", dev=True) as host:
            for segment in (
                "bad%2Fcanary",
                "bad%5Ccanary",
                "bad%FFcanary",
                "bad%zzcanary",
                "bad%252Fcanary",
                "bad%00canary",
                "bad%C2%9Fcanary",
                "bad%",
                ".",
                "..",
                "%2e%2e",
            ):
                with self.subTest(segment=segment):
                    status, raw = api_request(host, "/labels/" + segment)
                    self.assertEqual(status, 400, raw)
                    self.assertNotIn(b"canary", raw)
                    self.untouched()

    def test_unbindable_paths_never_create_partial_contracts(self):
        for replacement in (
            "item: int",
            "book_id: int | None",
            "book_id: list[str]",
            "book_id: int = 7",
            'book_id: Literal["a", ".."]',
            'book_id: Literal["a/b"]',
            'book_id: Literal[""]',
            'book_id: Literal["50%"]',
        ):
            with self.subTest(parameter=replacement):
                self.script.write_text(
                    APP.replace("archive(book_id: int)", f"archive({replacement})")
                )
                self.export(valid=False)
