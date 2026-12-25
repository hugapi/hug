"""Exercise page filters through the installed server and its session store."""

import re
import tempfile
import unittest
from html import unescape
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from test_page_cases import link
from test_runtime import request, server

APP = """
from datetime import date
from pathlib import Path
import hug

def identity(request):
    Path("identified").touch()
    return "reader"

def send(project: int, *, _actor):
    Path("written").write_text(f"{_actor}:{project}")

def records(cursor, limit):
    return hug.Page([{"name": cursor or "latest"}], next_cursor=None if cursor else "old")

@hug.page("/", provide={"_actor":identity})
def home(project: int, /, tag: list[str], function: str = "all", active: bool = False, *, _actor):
    return hug.column(
        hug.heading(f"{_actor} {project+1} {function} {active}"),
        hug.text(" / ".join(tag)), hug.form(send), hug.table(records)
    )

@hug.page("/day")
def day(when: date, /):
    return when.strftime("%A")
"""
URL = "/?tag=a%2Bb&project=7&tag=%3C%26%C3%A9%3E"
OTHER = "/?project=9&tag=test"


def query(path):
    return parse_qs(urlsplit(path).query)


class PageQuery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "app.py").write_text(APP)
        self.host = self.enterContext(server(self.root, "app.py", dev=True))

    def load(self):
        status, cookie, page = request(self.host, path=URL)
        self.assertEqual(status, 200, page)
        self.cookie = cookie.split(";")[0]
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
        self.form = {"_hug_csrf": token, "_hug_form": "send", "project": "13"}
        return page

    def test_reject_before_providers(self):
        for url in [
            "/",
            "/?project=1",
            "/?project=bad&tag=a",
            URL + "&project=2",
            URL + "&_actor=admin",
            URL + "&unknown=x",
        ]:
            self.assertEqual(request(self.host, path=url)[0], 400, url)
        self.assertFalse((self.root / "identified").exists())
        self.assertFalse((self.root / "written").exists())

    def test_conversion_and_escaping(self):
        self.assertIn("Thursday", request(self.host, path="/day?when=2024-02-29")[2])
        page = request(self.host, path=URL + "&function=mine&active=true")[2]
        self.assertIn("reader 8 mine True", page)
        self.assertIn("a+b / &lt;&amp;é&gt;", page)

    def test_cursor_and_body_are_separate(self):
        page = self.load()
        self.assertIn("reader 8 all False", page)
        older = link(page, "records", "older")
        self.assertEqual(query(older), query(URL) | {"cursor.records": ["old"]})
        status, _, fragment = request(
            self.host, path=older, Cookie=self.cookie, **{"X-Hug-Table": "records"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(query(link(fragment, "records", "newest")), query(URL))
        status, _, invalid = request(
            self.host, self.form | {"project": "bad"}, path=older, Cookie=self.cookie
        )
        self.assertEqual(status, 400)
        action = unescape(re.search(r'<form[^>]+action="([^"]+)"', invalid)[1])
        self.assertEqual(query(action), query(older))
        self.assertEqual(
            request(self.host, self.form, path=action, Cookie=self.cookie)[0], 303
        )
        self.assertEqual((self.root / "written").read_text(), "reader:13")
        self.assertIn(">Saved.<", request(self.host, path=older, Cookie=self.cookie)[2])
        self.assertNotIn(
            ">Saved.<", request(self.host, path=older, Cookie=self.cookie)[2]
        )

    def test_scope_changes_reject_writes_and_drop_notices(self):
        self.load()
        self.assertEqual(
            request(self.host, self.form, path=OTHER, Cookie=self.cookie)[0], 409
        )
        self.assertFalse((self.root / "written").exists())
        self.assertEqual(
            request(self.host, self.form, path=URL, Cookie=self.cookie)[0], 303
        )
        status, _, page = request(self.host, path=OTHER, Cookie=self.cookie)
        self.assertEqual(status, 200)
        self.assertNotIn(">Saved.<", page)
        status, _, expired = request(self.host, self.form, path=URL, Cookie=self.cookie)
        self.assertEqual(status, 403)
        self.assertEqual(
            query(unescape(re.search(r'href="([^"]+)"', expired)[1])), query(URL)
        )

    def test_head_does_not_run_page_or_provider(self):
        conn = HTTPConnection(self.host, timeout=5)
        self.addCleanup(conn.close)
        conn.request("HEAD", URL)
        with conn.getresponse() as response:
            self.assertEqual(response.status, 405)
            self.assertEqual(
                {item.strip() for item in response.getheader("Allow").split(",")},
                {"GET", "POST"},
            )
            self.assertIsNone(response.getheader("Set-Cookie"))
        self.assertFalse((self.root / "identified").exists())
