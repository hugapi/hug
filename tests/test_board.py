"""Exercise the board through the installed executable, including real storage."""

import json
import re
import shutil
import tempfile
import unittest
from html import unescape
from pathlib import Path

import test_runtime
from test_runtime import FIXTURE, api_request, request, server


class Board(unittest.TestCase):
    cli = test_runtime.RuntimeTests.cli

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.script = self.root / "board.py"
        shutil.copy(FIXTURE.parents[1] / "board/board.py", self.script)

    def load(self, host):
        status, cookie, page = request(host)
        self.assertEqual(status, 200, page)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
        return cookie.split(";")[0], {"_hug_form": "create_post", "_hug_csrf": token}

    def test_browser_titles_respect_explicit_choices_and_avoid_query_values(self):
        self.script.write_text(
            """import hug

@hug.page("/")
def home():
    return hug.column(hug.heading("Details", level=2), hug.row(hug.heading("Offers & rates")))

@hug.page("/custom", title="Short <title>")
def custom():
    return hug.heading("Long title")

@hug.page("/search")
def search(query: str):
    return hug.heading(query)
"""
        )
        with server(self.root, "board.py", dev=True) as host:
            for path, title in [
                ("/", "Offers &amp; rates"),
                ("/custom", "Short &lt;title&gt;"),
                ("/search?query=sensitive", "search"),
            ]:
                status, _, html = request(host, path=path)
                self.assertEqual(status, 200)
                self.assertIn(f"<title>{title}</title>", html)

    def test_write_redirect_restart_and_public_history(self):
        with server(self.root, "board.py", dev=True) as host:
            cookie, form = self.load(host)
            db = self.root / "board.sqlite3"
            for values, expected in (
                ({"email": "bad", "text": "  "}, 400),
                ({"_hug_form": "missing"}, 409),
                ({"_hug_csrf": "bad"}, 403),
            ):
                status, _, html = request(host, form | values, Cookie=cookie)
                self.assertEqual(status, expected)
                if status == 400:
                    self.assertIn("email address", html)
                    self.assertIn("whitespace", html)
            self.assertFalse(db.exists())
            data = form | {"email": "ada@example.org", "text": "<b>hello</b>"}
            self.assertEqual(request(host, data, Cookie=cookie)[0], 303)
            self.assertTrue(db.is_file())
            self.assertNotIn("ada@example.org", request(host)[2])
            _, _, page = request(host, Cookie=cookie)
            self.assertIn('value="ada@example.org"', page)
            self.assertIn("Saved.", page)
            self.assertNotIn(
                'aria-invalid="true"', page.split("<body")[1].split("<script")[0]
            )
            self.assertIn("&lt;b&gt;hello&lt;/b&gt;", page)
            _, _, again = request(host, Cookie=cookie)
            self.assertNotIn("ada@example.org", again)
            self.assertEqual(again.count("&lt;b&gt;hello&lt;/b&gt;"), 1)
            for i in range(20):
                self.assertEqual(
                    request(host, data | {"text": f"entry {i:02}"}, Cookie=cookie)[0],
                    303,
                )
        with server(self.root, "board.py", dev=True) as host:
            _, _, page = request(host)
            self.assertEqual(page.count("entry "), 20)
            self.assertNotIn("ada@example.org", page)
            link = re.search(r'data-page="older" href="([^"]+)"', page)[1]
            _, _, older = request(host, path=unescape(link))
            self.assertIn("&lt;b&gt;hello&lt;/b&gt;", older)
            self.assertNotIn("entry 19", older)
            status, _, table = request(host, **{"X-Hug-Table": "recent_posts"})
            self.assertEqual(status, 200)
            self.assertNotIn("<form", table)
            self.assertNotIn("ada@example.org", table)
            self.assertEqual(table.count("entry "), 20)
        result = json.loads(self.cli("recent_posts").stdout)
        self.assertEqual(len(result["items"]), 20)
        self.assertEqual(set(result["items"][0]), {"created", "text"})
        self.assertIn("+00:00", result["items"][0]["created"])
        cursor = result["next_cursor"]
        self.assertEqual(
            len(
                json.loads(self.cli("recent_posts", "--cursor", cursor).stdout)["items"]
            ),
            1,
        )

    def test_second_edit(self):
        self.script.write_text(
            self.script.read_text()
            .replace("hug.NonEmpty()", "hug.NonEmpty(), hug.TextArea(rows=5)")
            .replace("page_size=20", "page_size=10")
        )
        with server(self.root, "board.py", dev=True) as host:
            cookie, form = self.load(host)
            values = form | {"email": "ada@example.org", "text": "  "}
            status, _, error = request(host, values, Cookie=cookie)
            self.assertEqual(status, 400)
            self.assertIn('<textarea rows="5"', error)
            self.assertIn("whitespace", error)
            for i in range(11):
                values["text"] = f"Line one\nTest post {i}"
                self.assertEqual(request(host, values, Cookie=cookie)[0], 303)
            _, _, page = request(host, Cookie=cookie)
            self.assertEqual(page.count("Test post "), 10)
            self.assertIn('name="text" autofocus', page)
            self.assertNotIn("Test post 0<", page)

    def test_nullable_text(self):
        self.script.write_text(
            'def describe(note: str | None): return "absent" if note is None else "value:" + note\n'
        )
        self.assertEqual(self.cli("describe", "--null-note").stdout, "absent\n")
        self.assertEqual(self.cli("describe", "--note", "").stdout, "value:\n")
        self.cli("describe", code=2)
        self.cli("describe", "--null-note", "--note", "one", code=2)
        with server(self.root, "describe", api=True) as host:
            self.assertEqual(
                api_request(host, "/describe", '{"note":null}'), (200, b'"absent"')
            )
            self.assertEqual(api_request(host, "/describe", "{}")[0], 400)
        with server(self.root, "describe") as host:
            cookie, form = self.load(host)
            form.pop("_hug_form")
            for marker, expected in (
                ({}, "value:"),
                ({"_hug_null.note": "true"}, "absent"),
            ):
                status, _, page = request(
                    host, form | {"note": ""} | marker, Cookie=cookie
                )
                self.assertEqual(status, 200)
                self.assertIn(f'<pre id="hug-result">{expected}</pre>', page)

    def test_generated_interfaces_share_constraints(self):
        self.assertIn(
            "invalid_email", self.cli("create_post", "bad", "bad", code=2).stderr
        )
        with server(self.root, "create_post", api=True) as host:
            status, body = api_request(
                host, "/create-post", '{"email":"bad","text":" "}'
            )
            self.assertEqual(status, 400)
            self.assertEqual(
                {e["code"] for e in json.loads(body)["errors"]},
                {"invalid_email", "empty"},
            )
            self.assertFalse((self.root / "board.sqlite3").exists())
        with server(self.root, "create_post") as host:
            cookie, form = self.load(host)
            form.pop("_hug_form")
            self.assertEqual(
                request(host, form | {"email": "bad", "text": " "}, Cookie=cookie)[0],
                400,
            )
            self.assertFalse((self.root / "board.sqlite3").exists())
