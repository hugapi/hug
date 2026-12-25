"""Enhanced refreshes must still belong to the account of the open form."""

import re
import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

APP = """
from pathlib import Path
import hug

def account(request):
    if request.authorization not in ("Demo Ada", "Demo Lin"):
        raise PermissionError
    return request.authorization.split()[1]

def save(note: str, *, _actor):
    raise AssertionError

def history(*, _actor):
    Path("read").write_text(_actor)
    return [{"name": _actor}]

@hug.page("/books/{book}", provide={"_actor": account})
def desk(book: int, *, _actor):
    return hug.column(hug.form(save), hug.table(history, columns=["name"]))
"""


class RefreshScope(unittest.TestCase):
    def test_fresh_provider_same_page_and_form_before_reader(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "app.py").write_text(APP)
        host = self.enterContext(server(root, "app.py", dev=True))
        path = "/books/7"
        status, cookie, page = request(host, path=path, Authorization="Demo Ada")
        self.assertEqual(200, status)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
        headers = {
            "Cookie": cookie.split(";")[0],
            "X-Hug-Table": "history",
            "X-Hug-Scope": token,
            "Authorization": "Demo Ada",
        }
        self.assertEqual(200, request(host, path=path, **headers)[0])
        read = root / "read"
        read.unlink()
        for address, changes in (
            (path, {"Authorization": "Demo Lin"}),
            ("/books/8", {}),
            (path, {"X-Hug-Scope": "stale"}),
            (path, {"Cookie": ""}),
        ):
            status, _, body = request(host, path=address, **(headers | changes))
            self.assertEqual(409, status)
            self.assertNotIn("Lin", body)
            self.assertFalse(read.exists())
        self.assertEqual(
            403, request(host, path=path, **(headers | {"Authorization": "none"}))[0]
        )
        self.assertFalse(read.exists())
        # A fresh visit now uses Lin's access and invalidates Ada's earlier form.
        self.assertEqual(
            200,
            request(
                host, path=path, Cookie=headers["Cookie"], Authorization="Demo Lin"
            )[0],
        )
        self.assertEqual(409, request(host, path=path, **headers)[0])
        self.assertEqual("Lin", read.read_text())
