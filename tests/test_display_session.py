"""Presentation pages should not consume interactive sessions."""

import re
import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

APP = """
from pathlib import Path
import hug

def identify(request):
    if not request.authorization:
        raise PermissionError
    return "reader"

def save(title: str, *, _actor):
    Path("saved").write_text(title)
    return "Stored"

def records(*, _actor):
    return [{"title":"Authorized"}]

@hug.page("/", provide={"_actor":identify})
def home(*, _actor):
    mode = Path("mode").read_text()
    if mode == "write":
        return hug.column(hug.row(hug.form(save)))
    if mode == "read":
        return hug.column(hug.row(hug.table(records, columns=["title"])))
    return hug.column(hug.heading("Welcome"), hug.row(hug.text("Desk")))
"""


class DisplaySession(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(APP)
        self.mode = self.root / "mode"
        self.mode.write_text("display")
        self.host = self.enterContext(server(self.root, "app.py", dev=True))
        self.headers = {"Authorization": "demo"}

    def test_display_still_checks_access_and_never_sets_a_cookie(self):
        self.assertEqual(request(self.host)[0], 403)
        for extra in ({}, {"Cookie": "other=1"}):
            status, cookie, page = request(self.host, **self.headers, **extra)
            self.assertEqual(status, 200)
            self.assertIsNone(cookie)
            self.assertIn("Welcome", page)
            self.assertNotIn("<script", page)
            self.assertNotIn("_hug_csrf", page)
        for key in ("X-Hug-Table", "X-Hug-Form"):
            status, cookie, _ = request(self.host, **self.headers, **{key: "missing"})
            self.assertEqual(status, 404)
            self.assertIsNone(cookie)
        self.mode.write_text("read")
        status, cookie, page = request(self.host, **self.headers)
        self.assertEqual(status, 200)
        self.assertIn("Authorized", page)
        self.assertIsNone(cookie)
        self.assertIn("<script", page)
        refresh = {"X-Hug-Table": "records"}
        self.assertEqual(request(self.host, **refresh)[0], 403)
        status, cookie, rows = request(self.host, **self.headers, **refresh)
        self.assertEqual(status, 200)
        self.assertIsNone(cookie)
        self.assertIn("Authorized", rows)

    def test_display_retires_old_action_even_if_the_form_returns(self):
        self.mode.write_text("write")
        status, cookie, page = request(self.host, **self.headers)
        self.assertEqual(status, 200)
        self.headers["Cookie"] = cookie.split(";")[0]
        form = {
            "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1],
            "_hug_form": "save",
            "title": "Stale",
        }
        self.mode.write_text("display")
        self.assertEqual(request(self.host, **self.headers)[:2], (200, None))
        self.mode.write_text("write")
        self.assertEqual(request(self.host, form, **self.headers)[0], 409)
        self.assertFalse((self.root / "saved").exists())
        status, _, page = request(self.host, **self.headers)
        self.assertEqual(status, 200)
        form["_hug_csrf"] = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
        form["title"] = "Current"
        self.assertEqual(request(self.host, form, **self.headers)[0], 303)
        self.assertEqual((self.root / "saved").read_text(), "Current")
