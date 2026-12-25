"""A page can bind a reader to a resource without giving the browser that choice."""

import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

APP = """
from functools import partial
from pathlib import Path
from typing import Literal
import hug

def account(request):
    who = {"test a": "Ada", "test b": "Lin"}.get(request.authorization)
    if not who:
        raise PermissionError
    return who

def history(*, _book_id, _edition, _actor, cursor, limit, section: Literal["all", "notes"]="all"):
    if Path("revoked").exists() or (_actor == "Lin" and _book_id != 7):
        raise PermissionError("private-canary")
    if _edition != f"private-canary-{_book_id}":
        raise AssertionError("wrong edition")
    view = f"{_actor} {_book_id} {section} {cursor or 'latest'} {limit}"
    with Path("seen").open("a") as log:
        print(view, file=log)
    return hug.Page([{"view": view, "_edition": _edition}], next_cursor=None if cursor else "older")

def panel(number, key=None):
    bound = partial(history, _book_id=number, _edition=f"private-canary-{number}")
    table = hug.table(bound, key=key, columns=["view"], page_size=3, filters=["section"])
    # The application still owns the partial and can reuse or mutate it.
    bound.keywords.update(_book_id=99, _edition="changed", _actor="wrong")
    return table

@hug.page("/books/{book_id}", provide={"_actor": account})
def book(book_id: int, *, _actor):
    return panel(book_id)

@hug.page("/pair", provide={"_actor": account})
def pair(*, _actor):
    return hug.row(panel(7, "left"), panel(8, "right"))

def offline(*, _edition):
    raise LookupError(_edition)

@hug.page("/literal")
def literal():
    return hug.table(partial(offline, _edition="private-canary"), columns=["title"])

def unexpected():
    Path("seen").touch()
    return [{"view": "unexpected"}]

def positional(_actor, *, _id):
    return unexpected()

def private(_id):
    return unexpected()

def optional(*, _id=2):
    return unexpected()

def flexible(*, _id, **options):
    return unexpected()

class Number(int): pass
class Label(str): pass

@hug.page("/invalid/{case}", provide={"_actor": account})
def invalid(case: str, *, _actor):
    def local(*, _id):
        raise AssertionError
    reader = {
        "actor": partial(history, _actor="private-canary"),
        "positional-actor": partial(positional, "Ada", _id=7),
        "positional": partial(private, 7),
        "not-keyword-only": partial(private, _id=7),
        "default": partial(optional, _id=7),
        "filter": partial(history, section="notes"),
        "cursor": partial(history, cursor="older"),
        "limit": partial(history, limit=60),
        "extra": partial(history, _book_id=7, _edition="private-canary-7", _other=7),
        "catchall": partial(flexible, _id=7, _other=8),
        "local": partial(local, _id=7),
        "integer-subclass": partial(history, _book_id=Number(7)),
        "string-subclass": partial(history, _edition=Label("x")),
        "boolean": partial(history, _book_id=True),
        "float": partial(history, _book_id=7.5),
        "list": partial(history, _book_id=[7]),
        "none": partial(history, _book_id=None),
        "too-big": partial(history, _book_id=2**63),
        "empty": partial(history, _edition=""),
        "too-long": partial(history, _edition="é"*513),
        "control": partial(history, _edition="private-canary" + chr(10)),
    }[case]
    try:
        return hug.table(reader, key="audit")
    except (TypeError, ValueError) as error:
        if "private-canary" in str(error):
            raise AssertionError("private binding disclosed")
        return hug.text("Rejected at construction")
"""

ADA = {"Authorization": "test a"}
LIN = {"Authorization": "test b"}
FRAGMENT = {"X-Hug-Table": "history"}


class BoundReader(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "app.py").write_text(APP, encoding="utf-8")
        self.log = self.root / "stderr"
        self.host = self.enterContext(
            server(self.root, "app.py", dev=True, stderr_path=self.log)
        )
        self.seen = self.root / "seen"

    def get(self, path, headers, status=200):
        before = self.log.stat().st_size
        actual, _, body = request(self.host, path=path, **headers)
        self.assertEqual(actual, status, body[:200])
        for marker in ("private-canary", "_edition", "_book_id", "_actor"):
            self.assertNotIn(marker, body)
        self.assertFalse(
            b"private-canary" in self.log.read_bytes()[before:],
            "Reader identifier in server log",
        )
        return body

    def test_immutable_resource_per_request_with_fresh_actor_and_cursor(self):
        page = self.get("/books/7", ADA)
        self.assertIn('data-hug-table="history"', page)
        self.assertIn("Ada 7 all latest 3", page)
        path = "/books/8?filter.history.section=notes&cursor.history=older"
        self.assertIn("Ada 8 notes older 3", self.get(path, ADA | FRAGMENT))
        self.assertIn("Lin 7 all latest 3", self.get("/books/7", LIN | FRAGMENT))
        self.get(path, LIN | FRAGMENT, 403)
        self.get(path, {}, 403)
        (self.root / "revoked").touch()
        self.get(path, ADA | FRAGMENT, 403)
        self.get("/books/7", ADA, 403)
        self.assertEqual(
            self.seen.read_text().splitlines(),
            ["Ada 7 all latest 3", "Ada 8 notes older 3", "Lin 7 all latest 3"],
        )

    def test_repeated_reader_identity_and_choices_belong_to_each_placement(self):
        path = "/pair?filter.left.section=notes&cursor.right=older"
        page = self.get(path, ADA)
        self.assertIn("Ada 7 notes latest 3", page)
        self.assertIn("Ada 8 all older 3", page)
        left = self.get(path, LIN | {"X-Hug-Table": "left"})
        self.assertIn("Lin 7 notes latest 3", left)
        self.assertNotIn('data-hug-table="right"', left)
        self.get(path, LIN | {"X-Hug-Table": "right"}, 403)
        self.assertEqual(
            self.seen.read_text().splitlines(),
            ["Ada 7 notes latest 3", "Ada 8 all older 3", "Lin 7 notes latest 3"],
        )

    def test_literal_page_hides_bound_identifier_in_reader_error(self):
        for headers in ({}, {"X-Hug-Table": "offline"}):
            with self.subTest(headers=headers):
                body = self.get("/literal", headers)
                self.assertIn("data-failed", body)
                self.assertIn("Retry", body)
        self.assertEqual(
            self.log.read_bytes().count(b"RuntimeError: Bound reader failed"), 2
        )

    def test_only_selected_public_choices_reach_the_reader(self):
        for query in (
            "_book_id=8",
            "book_id=8",
            "filter.history._book_id=8",
            "filter.history._edition=other",
            "filter.history._actor=Ada",
            "filter.history.cursor=other",
            "filter.history.limit=90",
            "filter.history.extra=8",
            "filter.history.section=fiction",
            "filter.history.section=all&filter.history.section=notes",
        ):
            with self.subTest(query=query):
                self.get("/books/7?" + query, LIN | FRAGMENT, 400)
        self.assertFalse(self.seen.exists())

    def test_unsafe_or_ambiguous_partials_fail_at_construction(self):
        for case in (
            "actor",
            "positional-actor",
            "positional",
            "filter",
            "cursor",
            "limit",
            "local",
            "integer-subclass",
            "string-subclass",
            "boolean",
            "float",
            "list",
            "none",
            "empty",
            "too-big",
            "too-long",
            "control",
        ):
            with self.subTest(case=case):
                self.assertIn(
                    "Rejected at construction", self.get("/invalid/" + case, LIN)
                )
        self.assertFalse(self.seen.exists())

    def test_signature_mismatch_fails_before_invoking_reader(self):
        for case in ("not-keyword-only", "default", "extra", "catchall"):
            with self.subTest(case=case):
                self.get("/invalid/" + case, LIN, 500)
        self.assertFalse(self.seen.exists())
