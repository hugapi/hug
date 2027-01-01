"""Trusted table plans only forward selected public choices to a reader."""

from __future__ import annotations

import gc
import tempfile
import unittest
import weakref
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs

from hug._pages import describe

import hug
from test_runtime import request, server


def plan(table):
    return describe(lambda **scope: table, None, None)


def books(
    *,
    category: Literal["all", "fiction"] = "all",
    format: Literal["paper", "e-book"] = "paper",
    internal: str = "local",
):
    return [{"title": f"{category} {format}", "_notes": internal}]


def categories():
    categories.calls += 1
    return Literal["all", "fiction"]


def library(*, _actor, category: categories() = "all"):
    return [{"title": _actor.title}]


class TableFilters(unittest.TestCase):
    def test_guide_uses_a_public_choice_without_displaying_extra_columns(self):
        guide = Path(__file__).resolve().parents[1] / "docs/table-filters.md"
        source = (
            guide.read_text(encoding="utf-8")
            .split("```python\n", 1)[1]
            .split("```", 1)[0]
        )
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "app.py").write_text(source, encoding="utf-8")
        host = self.enterContext(server(root, "app.py", dev=True))
        status, _, page = request(host)
        self.assertEqual(status, 200)
        self.assertIn('name="filter.mybooks.category"', page)
        self.assertIn("Frankenstein", page)
        self.assertIn("The Histories", page)
        status, _, page = request(host, path="/?filter.mybooks.category=fiction")
        self.assertEqual(status, 200)
        self.assertIn("Frankenstein", page)
        self.assertNotIn("The Histories", page)
        self.assertNotIn(">fiction</td>", page)

    def test_repeated_reader_resolves_once_and_does_not_cache_the_actor(self):
        class Account:
            title = "Book"

        categories.calls = 0
        build = plan(
            hug.row(
                hug.table(library, key="one", filters=["category"]),
                hug.table(library, key="two"),
            )
        )
        account = Account()
        reference = weakref.ref(account)
        first, second = build(_actor=account)[1]
        self.assertEqual(first[2](None, 5, {})["items"], [{"title": "Book"}])
        del first, second, account
        gc.collect()
        self.assertIsNone(reference())
        build(_actor=Account())
        self.assertEqual(categories.calls, 1)

    def test_snapshot_order_and_selection_are_local_to_each_placement(self):
        names = ["format", "category"]
        table = hug.table(books, key="mybooks", filters=names, columns=["title"])
        names.clear()
        self.assertEqual(table.filters, ("format", "category"))
        build = plan(hug.row(table, hug.table(books, key="other")))
        first, second = build()[1]
        self.assertEqual(
            first[8],
            [
                ("format", ["paper", "e-book"], "paper"),
                ("category", ["all", "fiction"], "all"),
            ],
        )
        self.assertEqual(second[8], [])
        query = parse_qs("filter.mybooks.category=fiction")
        selected = query[f"filter.{first[1]}.category"][0]
        self.assertEqual(
            first[2](None, 20, {"category": selected})["items"],
            [{"title": "fiction paper"}],
        )
        self.assertEqual(second[2](None, 20, {})["items"], [{"title": "all paper"}])
        with self.assertRaises(ValueError):
            second[2](None, 20, {"category": selected})
        first[8][1][1].append("unlisted")
        with self.assertRaises(ValueError):
            first[2](None, 20, {"category": "unlisted"})
        self.assertEqual(build()[1][0][8][1][1], ["all", "fiction"])

    def test_actor_cursor_and_unlisted_arguments_never_come_from_filters(self):
        seen = []

        def recent(
            *, _actor, cursor, limit, category: Literal["a", "b"] = "a", **extras
        ):
            seen.append((_actor, cursor, limit, category, extras))
            if _actor == "denied":
                raise PermissionError
            return hug.Page([{"title": category}])

        build = plan(hug.table(recent, filters=["category"], columns=["title"]))
        with self.assertRaises(PermissionError):
            build()
        read = build(_actor="owner")[2]
        denied = build(_actor="denied")[2]
        for values in [
            {"_actor": "owner"},
            {"cursor": "override"},
            {"limit": "500"},
            {"extra": "bad"},
            {"category": "unknown"},
            {"category": ["a"]},
            {"category": "a", "extra": "bad"},
        ]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                denied(None, 10, values)
        self.assertEqual(seen, [])
        with self.assertRaises(PermissionError):
            denied(None, 10, {"category": "a"})
        self.assertEqual(read("next", 5, {"category": "b"})["items"], [{"title": "b"}])
        self.assertEqual(
            seen, [("denied", None, 10, "a", {}), ("owner", "next", 5, "b", {})]
        )

    def test_invalid_filter_names_fail_before_planning(self):
        for names in [
            ["_actor"],
            ["category", "category"],
            ["cursor"],
            ["limit"],
            ["book.title"],
            [""],
            [2],
            "category",
        ]:
            with self.subTest(names=names), self.assertRaises((TypeError, ValueError)):
                hug.table(books, filters=names)

    def test_unsupported_reader_parameters_are_never_called_or_disclosed(self):
        def unsupported(
            positional: Literal["one"] = "one",
            *,
            token: Literal["canary"] = "canary",
            key: Literal["canary"] = "canary",
            text: str = "canary",
            mixed: Literal["one", 2] = "one",
            blank: Literal["one", "  "] = "one",
            multiline: Literal["one", "two\r\nthree"] = "one",
            hidden: Literal["one", "two\x00"] = "one",
            invisible: Literal["\u200b"] = "\u200b",
            undeclared: Literal["one"] = "canary",
            missing: Literal["one"],
            **extras,
        ):
            self.fail("Reader invoked while describing filters")

        for name in [
            "positional",
            "token",
            "key",
            "text",
            "mixed",
            "blank",
            "multiline",
            "hidden",
            "invisible",
            "undeclared",
            "missing",
            "other",
            "extras",
        ]:
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "Literal") as error,
            ):
                plan(hug.table(unsupported, filters=[name]))()
            self.assertNotIn("canary", str(error.exception))
