"""Exercise repeated text through real adapters, including no-script draft edits."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode

from test_runtime import HUG, api_request, request, server

SOURCE = """\
from pathlib import Path

def collect(tag: list[str], count: int = 1):
    with Path("calls").open("a") as stream:
        stream.write("!")
    assert type(tag) is list and all(type(value) is str for value in tag)
    return tag * count
"""
TAGS = ["one,two", "", "three & four", "one,two"]


class Form(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.inputs = []
        self.buttons = []
        self.labels = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            self.inputs.append(dict(attrs))
        elif tag == "button":
            self.buttons.append(dict(attrs))
        elif tag == "label":
            self.labels.append(dict(attrs).get("for"))

    def rows(self):
        return [field for field in self.inputs if field.get("name") == "tag"]

    def hidden(self):
        return [
            (field["name"], field["value"])
            for field in self.inputs
            if field.get("type") == "hidden"
        ]


class StringListTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "file.py"
        self.source.write_text(SOURCE)
        self.calls = self.root / "calls"

    def cli(self, *args, code=0):
        result = subprocess.run(
            [HUG, "run", "collect", *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr if code else result.stdout

    def test_repeated_flags_preserve_order_duplicates_and_empty_strings(self):
        self.assertIn("tag / required", self.cli(code=2))
        self.assertIn("--tag", self.cli("--help"))
        self.cli("--tag", "a", "--count", "1", "--count", "2", code=2)
        self.assertIn("invalid_string_list", self.cli(*(["--tag", "x"] * 129), code=2))
        self.assertFalse(self.calls.exists())
        flags = [item for tag in TAGS for item in ("--tag", tag)]
        self.assertEqual(json.loads(self.cli(*flags)), TAGS)
        self.assertEqual(json.loads(self.cli("--tag", "")), [""])

    def test_numeric_flags_and_inspection(self):
        self.source.write_text(
            "def collect(tag:list[int])->int:\n    return sum(tag)\n"
        )
        self.assertEqual(self.cli("--tag", "1", "--tag", "2").strip(), "3")
        self.assertIn("invalid_integer", self.cli("--tag", "bad", code=2))
        report = json.loads(
            subprocess.check_output(
                [HUG, "inspect", "collect", "--json"], cwd=self.root
            )
        )
        self.assertEqual(report["fields"][0]["control"], "repeatable_text")
        self.assertEqual(report["fields"][0]["type"], "list[int]")

    def test_tuple_flags_and_import_free_inspection(self):
        self.source.write_text(
            "def collect(tag:tuple[int,...])->tuple[int,...]:\n"
            "    assert type(tag) is tuple\n"
            "    return tag[::-1]\n"
        )
        self.assertEqual(json.loads(self.cli("--tag", "1", "--tag", "2")), [2, 1])
        self.assertIn("invalid_integer", self.cli("--tag", "bad", code=2))
        self.source.write_text(
            "raise AssertionError('imported')\n"
            "def collect(tag:tuple[int,...], flags:tuple[bool,...]|None=None):pass\n"
        )
        fields = json.loads(
            subprocess.check_output(
                [HUG, "inspect", "collect", "--json"], cwd=self.root
            )
        )["fields"]
        self.assertEqual(
            [f["control"] for f in fields],
            ["repeatable_text", "nullable_repeatable_text"],
        )
        self.assertEqual(fields[0]["type"], "tuple[int, ...]")

    def test_mutable_list_default_is_unsupported(self):
        self.source.write_text(SOURCE.replace("tag: list[str]", "tag: list[str] = []"))
        self.assertIn("tag", self.cli(code=2))
        self.assertFalse(self.calls.exists())

    def test_json_array_schema_and_rejections(self):
        with server(self.root, "collect", api=True) as host:
            status, body = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            operation = json.loads(body)["paths"]["/collect"]["post"]
            schema = operation["requestBody"]["content"]["application/json"]["schema"]
            self.assertEqual(schema["required"], ["tag"])
            tag = schema["properties"]["tag"]
            self.assertEqual(tag["type"], "array")
            self.assertEqual(tag["maxItems"], 128)
            self.assertEqual(tag["items"]["type"], "string")
            for value in (
                "one,two",
                1,
                None,
                True,
                {},
                [None],
                ["a", 2],
                [False],
                [[]],
                ["x"] * 129,
            ):
                with self.subTest(value=value):
                    status, raw = api_request(
                        host, "/collect", json.dumps({"tag": value})
                    )
                    self.assertEqual(status, 400, raw)
                    error = json.loads(raw)["errors"][0]
                    self.assertEqual(
                        (error["field"], error["code"]), ("tag", "invalid_string_list")
                    )
            for body in ("{}", '{"tag":["a"],"tag":["b"]}'):
                self.assertEqual(api_request(host, "/collect", body)[0], 400)
            self.assertFalse(self.calls.exists())
            for value in ([], [""], TAGS, ["x"] * 128):
                status, raw = api_request(host, "/collect", json.dumps({"tag": value}))
                self.assertEqual(status, 200, raw)
                self.assertEqual(json.loads(raw), value)

    def test_query_only_accumulates_list_fields(self):
        self.source.write_text(SOURCE + '\nimport hug\nhug.get("/tags")(collect)\n')
        with server(self.root, "file.py", dev=True) as host:
            for path in (
                "/tags",
                "/tags?tag=a&count=1&count=2",
                "/tags?" + "&".join(["tag=x"] * 129),
            ):
                self.assertEqual(api_request(host, path)[0], 400)
            self.assertFalse(self.calls.exists())
            for values in (["one,two"], [""], TAGS):
                query = urlencode({"tag": values}, doseq=True)
                status, raw = api_request(host, f"/tags?{query}")
                self.assertEqual(status, 200, raw)
                self.assertEqual(json.loads(raw), values)

    def test_composed_form_edits_draft_before_redirecting_on_submission(self):
        self.source.write_text(
            SOURCE
            + """
import hug

@hug.page("/")
def home():
    return hug.form(collect)
"""
        )
        with server(self.root, "file.py", dev=True) as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            cookie = cookie.split(";")[0]
            fields = [*Form(page).hidden(), ("tag", "one"), ("_hug_edit", "add:tag")]
            status, _, edited = request(host, fields, Cookie=cookie)
            self.assertEqual(status, 200)
            form = Form(edited)
            self.assertEqual([row.get("value", "") for row in form.rows()], ["one", ""])
            self.assertFalse(self.calls.exists())
            submit = [*form.hidden(), ("tag", "one"), ("tag", "two")]
            self.assertEqual(request(host, submit, Cookie=cookie)[0], 303)
            self.assertEqual(self.calls.read_text(), "!")
            self.assertIn('["one","two"]', unescape(request(host, Cookie=cookie)[2]))

    def test_add_and_remove_only_change_the_draft(self):
        with server(self.root, "collect") as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            cookie = cookie.split(";")[0]
            form = Form(page)
            self.assertEqual(len(form.rows()), 1)
            self.assertIn(("_hug_list.tag", "true"), form.hidden())
            for edit, tags, expected in (
                ("add:tag", ['a"<b>'], ['a"<b>', ""]),
                ("add:tag", ["first", ""], ["first", "", ""]),
                ("remove:tag:1", ["first", "middle", "last"], ["first", "last"]),
                ("remove:tag:0", ["first", "last"], ["last"]),
                ("remove:tag:0", ["last"], []),
            ):
                with self.subTest(edit=edit, tags=tags):
                    self.assertTrue(
                        any(
                            button.get("name") == "_hug_edit"
                            and button.get("value") == edit
                            for button in form.buttons
                        )
                    )
                    fields = [*form.hidden(), ("count", "bad"), ("_hug_edit", edit)]
                    fields.extend(("tag", value) for value in tags)
                    status, _, page = request(host, fields, Cookie=cookie)
                    self.assertEqual(status, 200)
                    self.assertNotIn('aria-invalid="true"', page)
                    form = Form(page)
                    self.assertIn(
                        ("count", "bad"),
                        [(item.get("name"), item.get("value")) for item in form.inputs],
                    )
                    rows = form.rows()
                    self.assertEqual([row.get("value", "") for row in rows], expected)
                    self.assertEqual(len({row["id"] for row in rows}), len(rows))
                    for row in rows:
                        self.assertIn(row["id"], form.labels)
                        self.assertNotIn("required", row)
                    self.assertTrue(
                        any("autofocus" in item for item in [*rows, *form.buttons])
                    )
            self.assertFalse(self.calls.exists())
            self.assertIn(("_hug_list.tag", "true"), form.hidden())
            status, _, page = request(host, form.hidden(), Cookie=cookie)
            self.assertEqual(status, 200)
            self.assertIn('<pre id="hug-result">[]</pre>', page)
            self.assertEqual(self.calls.read_text(), "!")

    def test_form_rejects_malformed_edits_and_preserves_rows_after_validation(self):
        with server(self.root, "collect") as host:
            _, cookie, page = request(host)
            cookie = cookie.split(";")[0]
            fields = [*Form(page).hidden(), *(("tag", value) for value in TAGS)]
            self.assertEqual(request(host, fields + [("_hug_edit", "add:tag")])[0], 403)
            for extra in (
                [("_hug_edit", "add:count")],
                [("tag", "x")] * (128 - len(TAGS)) + [("_hug_edit", "add:tag")],
                [("_hug_edit", "remove:tag:999")],
                [("_hug_edit", "add:tag"), ("_hug_edit", "add:tag")],
                [("count", "2"), ("count", "3")],
            ):
                self.assertEqual(request(host, fields + extra, Cookie=cookie)[0], 400)
            status, _, page = request(host, fields + [("count", "bad")], Cookie=cookie)
            self.assertEqual(status, 400)
            self.assertEqual([row.get("value", "") for row in Form(page).rows()], TAGS)
            self.assertFalse(self.calls.exists())
            status, _, page = request(host, fields, Cookie=cookie)
            self.assertEqual(status, 200)
            result = page.split('<pre id="hug-result">', 1)[1].split("</pre>", 1)[0]
            self.assertEqual(json.loads(unescape(result)), TAGS)
            self.assertEqual(self.calls.read_text(), "!")
