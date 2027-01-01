"""A table may consume an existing batch without changing API projection."""

import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from hug._pages import describe

import hug
from test_page_cases import link
from test_runtime import api_request, request, server

GUIDE = Path(__file__).resolve().parents[1] / "docs/table-options.md"


def library():
    return (
        GUIDE.read_text(encoding="utf-8")
        .split("## Reuse a paged reader")[1]
        .split("```python\n")[1]
        .split("```")[0]
    )


@dataclass
class Row:
    title: str
    _private: str


@dataclass
class StaffRow(Row):
    internal: str


@dataclass
class Batch:
    items: tuple[Row, ...]
    next_cursor: str | None
    notes: object


def read(reader, **options):
    table = hug.table(reader, **options)
    return describe(lambda: table, None, None)()[2](None, 1, {})


class AdapterTests(unittest.TestCase):
    def test_reader_retains_declared_row_boundary(self):
        batch = Batch((StaffRow("Book", "private", "internal"),), None, object())

        def books(*, cursor, limit) -> Batch:
            return batch

        self.assertEqual(
            read(books), {"items": [{"title": "Book"}], "next_cursor": None}
        )
        batch.items = ()
        with self.assertRaisesRegex(ValueError, "Declared public fields: title"):
            read(books, columns=["internal"])

    def test_guarded_reader_authorizes_every_continuation(self):
        def books(*, cursor, limit, _actor) -> hug.Page[Row]:
            if _actor != "member" or cursor is not None:
                raise PermissionError
            return Batch((StaffRow("Book", "private", "internal"),), "older", None)

        build = describe(lambda **scope: hug.table(books), None, None)
        member = build(_actor="member")[2]
        self.assertEqual(member(None, 1, {})["items"], [{"title": "Book"}])
        with self.assertRaises(PermissionError):
            member("older", 1, {})
        with self.assertRaises(PermissionError):
            build(_actor="guest")[2](None, 1, {})

    def test_no_getter_or_iterator_and_no_unbounded_page(self):
        class Computed:
            @property
            def items(self):
                raise AssertionError("getter executed")

            next_cursor = None

        iterator = iter(["untouched"])

        def books(*, cursor, limit):
            return value

        value = SimpleNamespace(
            items=[{"title": "Book", "_private": 1}], next_cursor="next"
        )
        self.assertEqual(
            read(books), {"items": [{"title": "Book"}], "next_cursor": "next"}
        )
        for value in [
            Computed(),
            SimpleNamespace(items=[]),
            Batch(iterator, None, None),
            Batch([{}, {}], None, None),
            Batch([], "", None),
            Batch([], 42, None),
        ]:
            with self.subTest(kind=type(value)), self.assertRaises(ValueError):
                read(books)
        self.assertEqual(next(iterator), "untouched")

    def test_web_guide_pages_and_recovers_from_invalid_cursor(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        endpoint = """
@hug.get("/strict")
def strict() -> hug.Page[Book]:
    return books(cursor=None, limit=1)
"""
        (root / "app.py").write_text(library() + endpoint, encoding="utf-8")
        with server(root, "app.py", dev=True) as host:
            status, _, page = request(host)
            self.assertEqual(status, 200)
            self.assertIn("The Odyssey", page)
            self.assertNotIn(">A1<", page)
            older = link(page, "books", "older")
            bad = request(host, path="/?cursor.books=invalid")[2]
            self.assertIn("Could not load this table.", bad)
            self.assertNotIn("Invalid cursor", bad)
            last = request(host, path=older)[2]
            self.assertIn("The Histories", last)
            self.assertNotIn(">B2<", last)
            status, body = api_request(host, "/strict")
            self.assertEqual(status, 500)
            self.assertNotIn(b"The Odyssey", body)
