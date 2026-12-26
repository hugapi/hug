"""Concrete path arguments on an installed composed page, including stale tabs."""

import re
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from html import unescape
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode

from test_page_cases import link
from test_runtime import request, server

APP = """
from pathlib import Path
import time
from typing import Literal
import hug

def identify(request):
    Path("identified").touch()
    account = {"test a": "Ada", "test b": "Lin"}.get(request.authorization)
    if not account:
        raise PermissionError
    return account

def save(amount: int, *, _actor):
    with Path("writes").open("a") as log:
        print(_actor, amount, file=log)
    if amount == 99:
        while not Path("finish").exists():
            time.sleep(.01)
    return "receipt for " + _actor

def history(*, cursor, limit, _actor, category: Literal["new", "all"]="new"):
    return hug.Page([{"text": f"{_actor} {category} {cursor or 'latest'}"}],
                    next_cursor=None if cursor else "old+1")

@hug.page("/books/{book_id}", provide={"_actor": identify})
def book(book_id: int, /, tag: list[str], *, _actor):
    if book_id == 9:
        return hug.heading("Archived")
    return hug.column(
        hug.heading(f"{_actor} {book_id + 1} {' '.join(tag)}"),
        hug.form(save),
        hug.table(history, page_size=1, columns=["text"], filters=["category"]),
    )

@hug.page("/shelves/{shelf}", provide={"_actor": identify})
def shelves(shelf: str, *, _actor):
    if shelf.startswith("missing-"):
        raise LookupError(shelf)
    return hug.column(hug.heading(shelf), hug.form(save))
"""

FIRST = "/books/7?tag=a%2Bb&tag=c"
SECOND = FIRST.replace("/7", "/8")
ACTOR = {"Authorization": "test a"}
PARTIAL = {"X-Hug-Form": "save"}


def action(html):
    return unescape(re.search(r'<form[^>]+method="post" action="([^"]+)"', html)[1])


def form(html):
    return {
        "_hug_csrf": re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1],
        "_hug_form": "save",
        "amount": "5",
    }


class PagePaths(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(APP)
        self.writes = self.root / "writes"
        self.errors = self.root / "stderr"
        self.host = self.enterContext(
            server(self.root, "app.py", dev=True, stderr_path=self.errors)
        )

    def load(self, path=FIRST):
        status, cookie, page = request(self.host, path=path, **ACTOR)
        self.assertEqual(status, 200, page)
        self.headers = ACTOR | {"Cookie": cookie.split(";")[0]}
        self.form = form(page)
        self.assertEqual(action(page), path)
        return page

    def redirect(self, path):
        with closing(HTTPConnection(self.host, timeout=5)) as connection:
            connection.request(
                "POST",
                path,
                urlencode(self.form),
                self.headers | {"Content-Type": "application/x-www-form-urlencoded"},
            )
            with connection.getresponse() as response:
                self.assertEqual(response.status, 303)
                self.assertEqual(response.getheader("Location"), path)

    def test_invalid_or_duplicated_path_values_fail_before_identity(self):
        for path in (
            "/books/no-number?tag=c",
            FIRST + "&book_id=7",
            FIRST + "&book%5Fid=8",
            FIRST + "&_actor=other",
            "/shelves/secret-canary%2Fpath",
            "/shelves/%2E.",
            "/shelves/%252f",
        ):
            with self.subTest(path=path):
                self.assertEqual(request(self.host, path=path, **ACTOR)[0], 400)
        marker = self.root / "identified"
        self.assertFalse(marker.exists())
        self.load()
        marker.unlink()
        self.assertEqual(
            request(self.host, self.form, path=FIRST + "&book_id=7", **self.headers)[0],
            400,
        )
        self.assertFalse(marker.exists())
        self.assertFalse(self.writes.exists())
        self.assertNotIn("secret-canary", self.errors.read_text())

    def test_form_table_and_redirect_preserve_resource_and_explicit_filters(self):
        page = self.load()
        self.assertIn("Ada 8 a+b c", page)
        self.assertIn('method="get" action="/books/7"', page)
        self.assertNotIn('name="book_id"', page)
        filtered = FIRST + "&filter.history.category=all"
        status, _, page = request(self.host, path=filtered, **self.headers)
        self.assertEqual(status, 200)
        self.assertEqual(form(page), self.form)
        self.assertIn("Ada all latest", page)
        older = link(page, "history", "older")
        self.assertEqual(
            older, FIRST + "&cursor.history=old%2B1&filter.history.category=all"
        )
        status, _, fragment = request(
            self.host, path=older, **self.headers, **{"X-Hug-Table": "history"}
        )
        self.assertEqual(status, 200)
        self.assertIn("Ada all old+1", fragment)
        self.assertEqual(link(fragment, "history", "newest"), filtered)
        status, _, error = request(
            self.host, self.form | {"amount": "bad"}, path=older, **self.headers
        )
        self.assertEqual(status, 400)
        self.assertEqual(action(error), older)
        self.assertFalse(self.writes.exists())
        self.redirect(older)
        status, _, page = request(self.host, path=older, **self.headers)
        self.assertEqual(status, 200)
        self.assertIn("receipt for Ada", page)
        self.assertEqual(self.writes.read_text(), "Ada 5\n")

    def test_encoded_text_round_trips_without_exposing_concrete_paths_in_logs(self):
        path = "/shelves/private-canary+%C3%A9%3F%23%26"
        page = self.load(path)
        self.assertIn("private-canary+é?#&amp;", page)
        self.assertNotIn("private-canary", re.search(r"<title>(.*?)</title>", page)[1])
        self.redirect(path)
        status, _, page = request(self.host, path=path, **self.headers, **PARTIAL)
        self.assertEqual(status, 200)
        self.assertEqual(action(page), path)
        self.assertIn("receipt for Ada", page)
        self.assertNotIn("private-canary", self.errors.read_text())

    def test_page_exception_does_not_log_the_concrete_resource(self):
        status, _, body = request(
            self.host, path="/shelves/missing-private-canary", **ACTOR
        )
        self.assertEqual(status, 500)
        log = self.errors.read_text()
        self.assertNotIn("private-canary", body + log)
        self.assertIn("application callback failed", log)

    def test_guard_and_resource_scope_hold_even_for_an_identical_callback(self):
        self.assertEqual(request(self.host, path=FIRST)[0], 403)
        self.load()
        for path in (SECOND, FIRST.replace("/7", "/%37"), FIRST + "&tag=d"):
            self.assertEqual(
                request(self.host, self.form, path=path, **self.headers)[0], 409
            )
        for auth, status in (("test b", 409), ("denied", 403)):
            headers = self.headers | {"Authorization": auth}
            self.assertEqual(
                request(self.host, self.form, path=FIRST, **headers)[0], status
            )
        self.assertFalse(self.writes.exists())
        self.redirect(FIRST)
        status, _, second = request(self.host, path=SECOND, **self.headers)
        self.assertEqual(status, 200)
        self.assertNotIn("receipt for ", second)
        self.assertNotEqual(form(second)["_hug_csrf"], self.form["_hug_csrf"])
        status, _, expired = request(self.host, self.form, path=FIRST, **self.headers)
        self.assertEqual(status, 403)
        self.assertEqual(unescape(re.search(r'href="([^"]+)"', expired)[1]), FIRST)
        self.assertNotIn(
            "receipt for ", request(self.host, path=FIRST, **self.headers)[2]
        )
        self.assertEqual(self.writes.read_text(), "Ada 5\n")

    def switch_during_write(self, destination):
        self.load()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(
                request,
                self.host,
                self.form | {"amount": "99"},
                path=FIRST,
                **self.headers,
            )
            try:
                deadline = time.monotonic() + 3
                while not self.writes.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(self.writes.exists())
                status, cookie, page = request(
                    self.host, path=destination, **self.headers
                )
                self.assertEqual(status, 200)
            finally:
                (self.root / "finish").touch()
            self.assertEqual(pending.result()[0], 303)
        self.assertEqual(self.writes.read_text(), "Ada 99\n")
        return cookie, page

    def test_switching_paths_during_a_write_drops_the_late_notice(self):
        self.switch_during_write(SECOND)
        self.assertNotIn(
            "receipt for ", request(self.host, path=SECOND, **self.headers)[2]
        )

    def test_display_only_visit_preserves_commit_but_retires_the_form(self):
        cookie, archived = self.switch_during_write(FIRST.replace("/7", "/9"))
        self.assertIsNone(cookie)
        self.assertIn("Archived", archived)
        status, _, page = request(self.host, path=FIRST, **self.headers)
        self.assertEqual(status, 200)
        self.assertNotIn("receipt for ", page)
        self.assertNotEqual(form(page)["_hug_csrf"], self.form["_hug_csrf"])
        self.assertEqual(
            request(self.host, self.form, path=FIRST, **self.headers)[0], 403
        )
        self.assertEqual(self.writes.read_text(), "Ada 99\n")
