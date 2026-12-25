"""Inline navigation discloses the destination, never the destination's data."""

import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

APP = """
from pathlib import Path
import hug

def reviewer(request):
    if request.authorization != "Demo reviewer" or Path("revoked").exists():
        raise PermissionError
    return "reviewer"

@hug.page("/")
def home():
    return hug.column(hug.heading("Reports"), hug.link("Review & <triage>", "/triage"))

@hug.page("/triage", provide={"_actor": reviewer})
def triage(*, _actor):
    Path("visited").touch()
    return hug.row(hug.text("Assigned reports"), hug.link("Back", "/"))

@hug.get("/api")
def data():
    return 1

@hug.page("/books/{number}")
def book(number: int):
    return hug.text(str(number))

@hug.page("/bad")
def bad(address: str, label: str = "Open"):
    return hug.link(label, address)
"""


class PageLinks(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(APP, encoding="utf-8")
        self.host = self.enterContext(server(self.root, "app.py", dev=True))

    def test_destination_checks_each_visit(self):
        status, _, home = request(self.host)
        self.assertEqual(status, 200)
        self.assertIn('href="/triage">Review &amp; &lt;triage&gt;</a>', home)
        self.assertNotIn("Assigned reports", home)
        self.assertEqual(request(self.host, path="/triage")[0], 403)
        self.assertFalse((self.root / "visited").exists())
        auth = {"Authorization": "Demo reviewer"}
        status, _, queue = request(self.host, path="/triage", **auth)
        self.assertEqual(status, 200)
        self.assertIn('href="/">Back</a>', queue)
        self.assertTrue((self.root / "visited").exists())
        (self.root / "revoked").touch()
        status, _, denied = request(self.host, path="/triage", **auth)
        self.assertEqual(status, 403)
        self.assertNotIn("Assigned reports", denied)

    def test_refuses_unknown_dynamic_and_non_page_destinations(self):
        from urllib.parse import urlencode

        for path in (
            "/missing",
            "/api",
            "/books/1",
            "/books/{number}",
            "//example.org",
            "https://example.org",
            "/?x",
            "/#",
        ):
            with self.subTest(path=path):
                status, _, body = request(
                    self.host, path="/bad?" + urlencode({"address": path})
                )
                self.assertEqual(status, 500)
                self.assertNotIn("href=", body)
        for label in (" ", "Two\nlines"):
            status, _, _ = request(
                self.host, path="/bad?" + urlencode({"address": "/", "label": label})
            )
            self.assertEqual(status, 500)
