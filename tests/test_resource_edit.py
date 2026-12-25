"""Exercise an installed, protected editor with two books and one shared form key."""

import re
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

EXAMPLE = Path(__file__).resolve().parents[1] / "research/resource-edit/books.py"
ADA = {"Authorization": "Demo Ada"}
LIN = {"Authorization": "Demo Lin"}
HISTORY = "/books/7"
GARDENS = "/books/8"


def submission(html, title):
    return {
        "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1],
        "_hug_form": "rename",
        "title": title,
    }


class ResourceEdit(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copy(EXAMPLE, root)
        self.host = self.enterContext(server(root, "books.py", dev=True))

    def load(self, path, headers):
        status, cookie, html = request(self.host, path=path, **headers)
        self.assertEqual(status, 200)
        self.assertIn(f'action="{path}"', html)
        self.assertNotIn('name="book_id"', html)
        self.assertNotIn('name="_actor"', html)
        return headers | {"Cookie": cookie.split(";")[0]}, html

    def titles(self, history, gardens):
        for path, title in ((HISTORY, history), (GARDENS, gardens)):
            _, html = self.load(path, ADA)
            self.assertIn(f"Current title: {title}", html)

    def test_cross_resource_and_stale_tab_cannot_retarget_the_write(self):
        # Ada can legitimately edit either resource. Authorization alone cannot distinguish them.
        headers, first = self.load(HISTORY, ADA)
        old = submission(first, "Unwanted")
        self.assertEqual(request(self.host, old, path=GARDENS, **headers)[0], 409)
        for key, value in (("book_id", "8"), ("_actor", "Lin")):
            self.assertEqual(
                request(self.host, old | {key: value}, path=HISTORY, **headers)[0], 400
            )
        self.titles("Local History", "Modern Gardens")

        _, second = self.load(GARDENS, headers)
        for stale in (HISTORY, GARDENS):
            self.assertEqual(request(self.host, old, path=stale, **headers)[0], 403)
        self.assertEqual(
            request(
                self.host, submission(second, "Glasshouses"), path=GARDENS, **headers
            )[0],
            303,
        )
        _, refreshed = self.load(GARDENS, headers)
        self.assertIn("Renamed book 8.", refreshed)
        self.titles("Local History", "Glasshouses")

    def test_denied_account_and_correction(self):
        for path, headers in ((HISTORY, {}), (GARDENS, LIN), ("/books/99", ADA)):
            status, _, body = request(self.host, path=path, **headers)
            self.assertEqual(status, 403)
            self.assertNotIn("Current title", body)
            self.assertNotIn("_hug_csrf", body)

        headers, html = self.load(HISTORY, LIN)
        attempted = submission(html, "Unwanted")
        self.assertEqual(request(self.host, attempted, path=GARDENS, **headers)[0], 403)
        self.assertEqual(
            request(self.host, attempted, path=HISTORY, **(headers | ADA))[0], 409
        )
        status, _, bad = request(
            self.host, submission(html, " "), path=HISTORY, **headers
        )
        self.assertEqual(status, 400)
        self.assertIn("Enter a title.", bad)
        self.titles("Local History", "Modern Gardens")
        self.assertEqual(
            request(self.host, submission(bad, "Atlas"), path=HISTORY, **headers)[0],
            303,
        )
        self.titles("Atlas", "Modern Gardens")


class DirectEdit(unittest.TestCase):
    def test_writer_rechecks_permissions_independently(self):
        app = runpy.run_path(str(EXAMPLE))
        with self.assertRaises(PermissionError):
            app["rename_gardens"]("Other", _actor="Lin")
        app["permissions"]["Ada"].remove(8)
        with self.assertRaises(PermissionError):
            app["rename_gardens"]("Other", _actor="Ada")
        self.assertEqual(app["titles"][8], "Modern Gardens")
