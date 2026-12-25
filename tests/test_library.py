"""Exercise the library's public pages and both resource-bound callbacks."""

import runpy
import shutil
import tempfile
import unittest
from pathlib import Path

from test_resource_edit import ADA, GARDENS, HISTORY, LIN, submission
from test_runtime import request, server

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/library/books.py"


class Library(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copy(EXAMPLE, root)
        self.host = self.enterContext(server(root, EXAMPLE.name, dev=True))

    def open_book(self, path, headers):
        status, cookie, page = request(self.host, path=path, **headers)
        self.assertEqual(status, 200)
        self.assertIn('href="/"', page)
        self.assertIn('data-hug-table="history"', page)
        self.assertIn(f'action="{path}"', page)
        self.assertNotIn("_book_id", page)
        return headers | {"Cookie": cookie.split(";")[0]}, page

    def test_links_and_reads_follow_permissions(self):
        for actor in (ADA, LIN):
            status, _, page = request(self.host, **actor)
            self.assertEqual(status, 200)
            self.assertIn('href="/books/7"', page)
            self.assertEqual('href="/books/8"' in page, actor == ADA)
        for path, headers in (
            ("/", {}),
            (GARDENS, LIN),
            (GARDENS, LIN | {"X-Hug-Table": "history"}),
            ("/books/99", ADA),
        ):
            status, _, body = request(self.host, path=path, **headers)
            self.assertEqual(status, 403)
            self.assertNotIn("Modern Gardens", body)
            self.assertNotIn("_hug_csrf", body)

    def test_old_form_cannot_change_a_different_book(self):
        headers, page = self.open_book(HISTORY, ADA)
        stale = submission(page, "Wrong book")
        self.assertEqual(request(self.host, stale, path=GARDENS, **headers)[0], 409)
        headers, page = self.open_book(GARDENS, headers)
        self.assertEqual(request(self.host, stale, path=HISTORY, **headers)[0], 403)
        status, _, _ = request(
            self.host, submission(page, " Greenhouses "), path=GARDENS, **headers
        )
        self.assertEqual(status, 303)
        _, gardens = self.open_book(GARDENS, headers)
        self.assertIn("Title saved.", gardens)
        self.assertLess(
            gardens.index(">Greenhouses<"), gardens.index(">Modern Gardens<")
        )
        _, history = self.open_book(HISTORY, ADA)
        self.assertIn("Local History", history)
        self.assertNotIn("Greenhouses", history)
        self.assertNotIn("Wrong book", history + gardens)

    def test_limited_editor_can_correct_and_save(self):
        headers, page = self.open_book(HISTORY, LIN)
        invalid = submission(page, " ")
        self.assertEqual(request(self.host, invalid, path=GARDENS, **headers)[0], 403)
        status, _, error = request(self.host, invalid, path=HISTORY, **headers)
        self.assertEqual(status, 400)
        self.assertIn("Enter a title.", error)
        status, _, _ = request(
            self.host, submission(error, "Atlas"), path=HISTORY, **headers
        )
        self.assertEqual(status, 303)
        status, _, rows = request(
            self.host, path=HISTORY, **ADA, **{"X-Hug-Table": "history"}
        )
        self.assertEqual(status, 200)
        self.assertIn(">Atlas<", rows)
        self.assertIn(">Lin<", rows)


class LibraryRules(unittest.TestCase):
    def test_direct_calls_recheck_access(self):
        app = runpy.run_path(str(EXAMPLE))
        app["permissions"]["Ada"].remove(8)
        with self.assertRaises(PermissionError):
            app["rename"]("Other", _book_id=8, _actor="Ada")
        with self.assertRaises(PermissionError):
            app["history"](_book_id=8, _actor="Ada", cursor=None, limit=3)
