"""Opt-in installed rehearsal of full protected form session pools."""

import os
import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

APP = """from pathlib import Path
import hug

def identify(request):
    if request.authorization != "Demo Ada":
        raise PermissionError
    return "Ada"

@hug.ui("/charge", provide={"_actor": identify}, title="Restricted charge")
def charge(units: int, *, _actor):
    Path("called").touch()

def rename(title: str, *, _actor):
    Path("called").touch()

@hug.page("/books/{book_id}", provide={"_actor": identify})
def book(book_id: int, *, _actor):
    return hug.column(hug.heading(f"Private book {book_id}"), hug.form(rename))
"""

HTML = "text/html,application/xhtml+xml"
AUTH = "Demo Ada"
SESSION_LIMIT = 512


@unittest.skipUnless(os.getenv("HUG_TEST_SESSION_LIMIT") == "1", "opt-in loopback test")
class SessionLimit(unittest.TestCase):
    def test_protected_routes_keep_existing_sessions_and_refuse_new_ones(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app.py").write_text(APP, encoding="utf-8")
            with server(root, "app.py", dev=True) as host:
                for path, heading in (
                    ("/charge", "Restricted charge"),
                    ("/books/7", "Private book 7"),
                ):
                    with self.subTest(path=path):
                        self.exercise(host, path, heading)
            self.assertFalse((root / "called").exists())

    def exercise(self, host, path, heading):
        def visit(accept=HTML, **headers):
            return request(
                host, path=path, Authorization=AUTH, Accept=accept, **headers
            )

        status, header, form = visit()
        self.assertEqual(status, 200)
        self.assertIn(heading, form)
        cookie = header.split(";", 1)[0]
        # Omit cookies on every new visit. Keep the oldest for the recovery check.
        for _ in range(SESSION_LIMIT - 1):
            self.assertEqual(visit()[0], 200)

        status, header, notice = visit()
        self.assertEqual(status, 503)
        self.assertIsNone(header)
        self.assertIn("<title>Temporarily unavailable</title>", notice)
        self.assertIn("Try opening this page later.", notice)
        self.assertIn("check the outcome before submitting again", notice)
        for hidden in (
            heading,
            path,
            "Ada",
            "_hug_csrf",
            cookie,
            "<form",
            "<script",
            "href=",
            "http-equiv",
        ):
            self.assertNotIn(hidden, notice)
        for accept in ("application/json", "*/*"):
            self.assertEqual(visit(accept), (503, None, ""))
        if path.startswith("/books/"):
            self.assertEqual(visit(**{"X-Hug-Form": "rename"}), (503, None, ""))

        # Check the provider before revealing either capacity or form contents.
        for headers in ({}, {"Cookie": cookie}):
            status, header, body = request(host, path=path, Accept=HTML, **headers)
            self.assertEqual(status, 403)
            self.assertIsNone(header)
            self.assertNotIn(heading, body)
            self.assertNotIn("Temporarily unavailable", body)

        status, _, form = visit(Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn(heading, form)
        self.assertIn('name="_hug_csrf"', form)
