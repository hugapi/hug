"""Verify explicit reader choices through the installed HTTP worker."""

import re
import tempfile
import unittest
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from test_runtime import request, server

APP = """from pathlib import Path
from typing import Literal
import hug

def identify(request) -> str:
    if request.authorization != "Member" or Path("revoked").exists():
        raise PermissionError
    return "Ada"

def submit(title: str, *, _actor: str):
    with Path("writes").open("a") as stream:
        print(_actor, title, file=stream)

def recent(*, category: Literal["All", "Books", "Tools", "A & B"] = "All",
           region: Literal["Nearby", "Everywhere"] = "Nearby", _actor: str):
    with Path("reads").open("a") as stream:
        print(_actor, category, region, file=stream)
    return [{"title": f"{category} {i}"} for i in range(3)]

@hug.page("/", provide={"_actor": identify})
def home(*, _actor: str):
    writer = hug.form(submit)
    return hug.column(
        writer,
        hug.table(recent, key="left", filters=["category"], columns=["title"], page_size=1, refresh_on=writer.success),
        hug.row(hug.table(recent, key="right", filters=["category"], columns=["title"], page_size=1), key="desk"),
    )
"""


class ReaderFilters(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(APP, encoding="utf-8")
        self.host = self.enterContext(server(self.root, "app.py", dev=True))
        self.member = {"Authorization": "Member"}
        status, cookie, page = request(self.host, **self.member)
        self.assertEqual(status, 200)
        self.member["Cookie"] = cookie.split(";")[0]
        self.form = {
            "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1],
            "_hug_form": "submit",
            "title": "Paper",
        }
        self.assertNotIn("Everywhere", page)
        self.assertIn("All 0", page)
        self.path = "/?filter.left.category=Books&filter.desk.right.category=Tools&cursor.left=1&cursor.desk.right=2"

    def test_two_independent_readers_and_retained_choices_after_write(self):
        status, _, page = request(self.host, path=self.path, **self.member)
        self.assertEqual(status, 200)
        self.assertIn("Books 1", page)
        self.assertIn("Tools 2", page)
        link = unescape(re.search(r'data-page="older" href="([^"]+)"', page)[1])
        self.assertEqual(
            parse_qs(urlsplit(link).query),
            {
                "filter.left.category": ["Books"],
                "filter.desk.right.category": ["Tools"],
                "cursor.left": ["2"],
                "cursor.desk.right": ["2"],
            },
        )
        # Reader-only choices never become form arguments or change its authority.
        from http.client import HTTPConnection
        from urllib.parse import urlencode

        connection = HTTPConnection(self.host, timeout=5)
        self.addCleanup(connection.close)
        connection.request(
            "POST",
            self.path,
            urlencode(self.form),
            self.member | {"Content-Type": "application/x-www-form-urlencoded"},
        )
        response = connection.getresponse()
        self.assertEqual(response.status, 303)
        follow = response.getheader("Location")
        self.assertEqual(
            parse_qs(urlsplit(follow).query), parse_qs(urlsplit(self.path).query)
        )
        status, _, feedback = request(self.host, path=follow, **self.member)
        self.assertEqual(status, 200)
        self.assertIn("Saved.", feedback)
        self.assertIn("Books 1", feedback)
        self.assertIn("Tools 2", feedback)
        self.assertEqual((self.root / "writes").read_text().splitlines(), ["Ada Paper"])

    def test_bad_choices_prevent_partial_reads_and_writes(self):
        before = (self.root / "reads").read_text()
        for invalid in (
            "filter.left.region=Everywhere",
            "filter.unknown.category=Books",
            "filter.desk.right.category=Unknown",
            "filter.left.category=All&filter.left.category=Tools",
            "filter.left._actor=Lin",
            "filter.left.category=",
            "filter.left.limit=1",
        ):
            for values in (None, self.form):
                with self.subTest(invalid=invalid, write=values is not None):
                    self.assertEqual(
                        request(self.host, values, path="/?" + invalid, **self.member)[
                            0
                        ],
                        400,
                    )
        self.assertEqual(before, (self.root / "reads").read_text())
        self.assertFalse((self.root / "writes").exists())

    def test_fragment_and_revocation(self):
        partial = self.member | {"X-Hug-Table": "desk.right"}
        path = "/?filter.desk.right.category=A+%26+B"
        status, _, body = request(self.host, path=path, **partial)
        self.assertEqual(status, 200)
        self.assertIn("A &amp; B 0", body)
        self.assertNotIn("filter.left.category", body)
        before = (self.root / "reads").read_text()
        self.assertEqual(
            before.splitlines(), ["Ada All Nearby"] * 2 + ["Ada A & B Nearby"]
        )
        (self.root / "revoked").touch()
        for values, headers in [
            (None, partial),
            (None, self.member),
            (self.form, self.member),
        ]:
            self.assertEqual(request(self.host, values, path=path, **headers)[0], 403)
        self.assertEqual(before, (self.root / "reads").read_text())
        self.assertFalse((self.root / "writes").exists())
