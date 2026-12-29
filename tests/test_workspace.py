"""Exercise the actual installed object worker and fresh Python replay."""

import base64
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import namedtuple
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path

from hug._presentation_objects import present, table_view
from hug._workspace import Workspace


class PresentationTests(unittest.TestCase):
    def test_inert_bounded_values(self):
        calls = []

        class Surprise:
            def __getattribute__(self, name):
                calls.append(name)
                raise AssertionError

            def __repr__(self):
                calls.append("repr")
                raise AssertionError

        value = Surprise()
        self.assertEqual(present(value)["kind"], "opaque")
        nested = {"value": value, "password": "hidden", "_other": "hidden"}
        nested["cycle"] = nested
        text = json.dumps(present(nested))
        self.assertLess(len(text), 4096)
        self.assertNotIn("hidden", text)
        self.assertEqual(calls, [])
        stream = (i for i in range(10))
        self.assertEqual(present(stream)["kind"], "iterator")
        self.assertEqual(next(stream), 0)
        self.assertLess(len(present("a" * 100000)["text"]), 8200)
        self.assertIn("bit integer", present(2**100000)["text"])

    def test_table_caption_counts_selected_columns_across_pages(self):
        rows = [{"city": "Oslo", "n": n} for n in range(3)]
        page = table_view(rows, {"columns": [1], "offset": 2, "limit": 1})
        self.assertEqual(page["all_columns"], ["city", "n"])
        self.assertEqual(page["columns"], ["n"])
        self.assertEqual(page["rows"], [["2"]])
        self.assertEqual(page["text"], "3 rows · 1 visible column")
        self.assertEqual(table_view(rows, {})["text"], "3 rows · 2 visible columns")
        self.assertEqual(present(rows[:1])["text"], "1 row · 2 visible columns")

    def test_table_controls_do_not_mutate_or_search_hidden_cells(self):
        rows = [{"city": "Oslo", "n": n, "password": "secret"} for n in range(1010)]
        page = table_view(
            rows,
            {
                "query": "OSLO",
                "sort": 1,
                "descending": True,
                "offset": 2,
                "limit": 2,
                "columns": [1, 0],
            },
        )
        self.assertEqual(page["all_columns"], ["city", "n"])
        self.assertEqual(page["rows"], [["997", "Oslo"], ["996", "Oslo"]])
        self.assertTrue(page["limited"])
        self.assertEqual(page["text"], "1000 matching rows · first 1,000 searched")
        self.assertEqual(
            table_view(rows, {"sort": 1})["text"], "1000 rows · first 1,000 sorted"
        )
        self.assertEqual(
            table_view(rows[:1], {"query": "Oslo"})["text"], "1 matching row"
        )
        self.assertEqual(table_view(rows[:1], {"sort": 0})["text"], "1 row")
        self.assertEqual(rows[0]["n"], 0)
        self.assertEqual(table_view(rows, {"query": "secret"})["count"], 0)
        self.assertEqual(
            table_view(rows, {"query": "Oslo", "columns": [1]})["count"], 0
        )
        for bad in ({"columns": [-1]}, {"sort": True}, {"offset": -1}, {"limit": 51}):
            with self.assertRaises(ValueError):
                table_view(rows, bad)

    def test_collection_pages_keep_indices_and_reserve_space_for_siblings(self):
        values = list(range(55))
        values[0] = [values] * 100
        self.assertEqual(len(present(values)["rows"]), 20)
        page = present(values, offset=40)
        self.assertEqual((page["count"], page["offset"]), (55, 40))
        self.assertEqual(page["rows"][0], ["40", "40"])
        self.assertEqual(page["rows"][-1], ["54", "54"])
        mapping = {f"item{i}": i for i in range(40)}
        mapping["password"] = "hidden"
        page = present(mapping, offset=20)
        self.assertEqual(page["rows"][-1], ["item39", "39"])
        self.assertNotIn("hidden", json.dumps(present(mapping, offset=40)))

    def test_records(self):
        @dataclass
        class Row:
            city: str
            api_key: str

        Point = namedtuple("Point", "x y")
        self.assertEqual(present(Point(1, 2))["rows"], [["x", "1"], ["y", "2"]])
        self.assertEqual(present(Row("Lima", "hidden"))["rows"], [["city", "Lima"]])
        self.assertEqual(
            present(
                [{"day": n, "token": "hidden"} for n in range(100)], offset=50, limit=2
            )["rows"],
            [["50"], ["51"]],
        )

    @unittest.skipUnless(find_spec("packaging"), "requires packaging")
    def test_version_preview_is_bounded_and_ignores_subclasses(self):
        from packaging.version import Version

        calls = []

        class CustomVersion(Version):
            def __str__(self):
                calls.append(self)
                return "custom"

        self.assertEqual(present(Version("1.2RC3")), {"kind": "text", "text": "1.2rc3"})
        self.assertEqual(present(CustomVersion("1"))["kind"], "opaque")
        self.assertEqual(calls, [])
        self.assertEqual(len(present(Version("1+" + "a" * 1000))["text"]), 161)

    @unittest.skipUnless(find_spec("babel"), "requires Babel")
    def test_locale_identifier(self):
        from babel.core import Locale

        locale = Locale("fr", "FR")
        self.assertEqual(present(locale), {"kind": "text", "text": "fr_FR"})
        locale.territory = object()
        self.assertEqual(present(locale)["kind"], "opaque")

    @unittest.skipUnless(find_spec("bs4"), "requires Beautiful Soup")
    def test_decoded_markup_needs_plain_stored_text(self):
        from bs4.dammit import UnicodeDammit

        decoded = UnicodeDammit("café")
        self.assertEqual(present(decoded), {"kind": "text", "text": "café"})
        decoded.unicode_markup = object()
        self.assertEqual(present(decoded)["kind"], "opaque")

    @unittest.skipUnless(
        all(
            find_spec(m)
            for m in ("bs4", "pydantic", "numpy", "pandas", "jinja2", "rich", "pint")
        ),
        "optional presentation libraries",
    )
    def test_optional_adapters(self):
        import jinja2
        import numpy
        import pandas
        import pint
        from bs4 import BeautifulSoup
        from pydantic import BaseModel
        from rich.text import Text

        class Item(BaseModel):
            name: str
            secret: str

        cases = [
            (numpy.arange(1000000), "array", "1000000"),
            (pandas.DataFrame([{"name": "Sue", "secret": "hidden"}]), "table", "Sue"),
            (pint.Quantity(3, "m"), "quantity", "meter"),
            (Text("Headline"), "text", "Headline"),
            (BeautifulSoup("<h1>Text</h1>", "html.parser"), "table", "h1"),
            (
                jinja2.Template("{% block banner %}hidden{% endblock %}"),
                "template",
                "banner",
            ),
            (Item(name="Star", secret="hidden"), "tree", "Star"),
        ]
        for value, kind, expected in cases:
            with self.subTest(kind=kind):
                preview = present(value)
                self.assertEqual(preview["kind"], kind)
                self.assertIn(expected, json.dumps(preview))
                self.assertNotIn("hidden", json.dumps(preview))


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.worker = Workspace()
        self.addCleanup(self.worker.close)

    def send(self, op, **fields):
        response = self.worker.request({"op": op, **fields})
        self.assertTrue(response["ok"], response.get("error"))
        return response

    @unittest.skipUnless(find_spec("PIL"), "Pillow required")
    def test_pillow_reuse_and_export(self):
        from PIL import Image

        image = self.send(
            "call",
            module="PIL.Image",
            name="new",
            args=["RGB", [40, 30], "blue"],
            label="image",
            approval="once",
        )["result"]
        self.assertIn("resize", image["members"])
        small = self.send(
            "invoke",
            token=image["token"],
            name="resize",
            args=[[8, 6]],
            approval="once",
            label="small",
        )["result"]
        gray = self.send(
            "invoke",
            token=small["token"],
            name="convert",
            args=["L"],
            approval="once",
            label="gray",
        )["result"]
        self.send(
            "invoke",
            token=image["token"],
            name="paste",
            args=[{"$ref": gray["token"]}, [0, 0]],
            approval="once",
        )
        preview = self.send("inspect", token=image["token"])["result"]["preview"]
        self.assertIn("40 × 30", preview["text"])
        self.assertTrue(preview["ascii"])
        pixels = Image.open(io.BytesIO(base64.b64decode(preview["png"])))
        self.assertNotEqual(pixels.getpixel((0, 0)), pixels.getpixel((39, 29)))
        source = self.send("source")["source"]
        self.assertNotIn(image["token"], source)
        output = subprocess.check_output(
            [
                sys.executable,
                "-I",
                "-c",
                source
                + "\nimport sys\nsys.stdout.buffer.write(image.convert('RGBA').tobytes())",
            ]
        )
        self.assertEqual(output, pixels.tobytes())

    def test_iterator_and_bytes_require_explicit_conversion(self):
        token = self.send(
            "call", module="builtins", name="iter", args=[[1, 2, 3]], approval="once"
        )["result"]["token"]
        self.assertFalse(self.worker.request({"op": "take", "token": token})["ok"])
        self.assertFalse(
            self.worker.request(
                {"op": "take", "token": token, "limit": 51, "approval": "once"}
            )["ok"]
        )
        for expected in ([["0", "1"], ["1", "2"]], [["0", "3"]]):
            page = self.send("take", token=token, limit=2, approval="once")["result"]
            self.assertEqual(page["preview"]["rows"], expected)
            preview = self.send("inspect", token=token)["result"]["preview"]
            self.assertIn("Preview leaves the iterator in place.", preview["text"])
        data = self.send(
            "call", module="builtins", name="bytes", args=[[65, 66]], approval="once"
        )["result"]
        for encoding, expected in (("ascii", "AB"), ("utf-8", "AB"), ("hex", "4142")):
            value = self.send(
                "decode", token=data["token"], encoding=encoding, approval="once"
            )["result"]
            self.assertEqual(value["preview"]["text"], expected)
        source = self.send("source")["source"]
        self.assertIn("itertools.islice", source)
        subprocess.run([sys.executable, "-I", "-c", source], check=True)

    def test_source_save_is_exclusive_and_revision_bound(self):
        with tempfile.TemporaryDirectory() as root, contextlib.chdir(root):
            self.send(
                "call",
                module="datetime",
                name="date",
                args=[2024, 2, 29],
                approval="once",
            )
            preview = self.send("source")
            request = {
                "op": "save",
                "filename": "workflow.py",
                "digest": preview["digest"],
            }
            for bad in (
                "../outside.py",
                "/absolute.py",
                ".hidden.py",
                "other.txt",
                "datetime.py",
            ):
                self.assertFalse(
                    self.worker.request({**request, "filename": bad})["ok"]
                )
            self.assertTrue(self.worker.request(request)["ok"])
            self.assertEqual(Path("workflow.py").read_text(), preview["source"])
            self.assertFalse(self.worker.request(request)["ok"])
            self.send("call", module="math", name="sqrt", args=[4], approval="once")
            self.assertFalse(
                self.worker.request({**request, "filename": "stale.py"})["ok"]
            )
            self.assertFalse(Path("stale.py").exists())

    def test_recover_only_completed_prefix_after_partial_mutation(self):
        with tempfile.TemporaryDirectory() as root, contextlib.chdir(root):
            row = self.send(
                "call", module="builtins", name="dict", label="row", approval="session"
            )["result"]["token"]
            update = {"op": "invoke", "token": row, "name": "update"}
            self.send(**update, args=[{"before": 1}], approval="session")
            error = self.worker.request(
                dict(update, args=[[["changed", 2], ["private detail"]]])
            )
            self.assertFalse(error["ok"])
            self.assertIn("ValueError", error["error"])
            self.assertIn(
                "changed", str(self.send("inspect", token=row)["result"]["preview"])
            )
            history = self.send("history")["history"]
            self.assertEqual(history[-1]["exception"], "ValueError")
            refused = self.worker.request({"op": "source"})
            self.assertFalse(refused["ok"])
            self.assertTrue(refused["recoverable"])
            preview = self.send("source", prefix=True)
            self.send(**update, args=[{"later": 3}])
            self.send("call", module="math", name="sqrt", args=[4], approval="once")
            self.send("release", token=row)
            self.assertFalse(self.worker.request({"op": "source"})["ok"])
            recovered = self.send("source", prefix=True)
            source = recovered["source"]
            self.assertIn("# Omitted step 3 (row.update raised ValueError)", source)
            self.assertNotIn("private detail", str((source, error, history)))
            self.assertNotIn("import math", source)
            save = {
                "op": "save",
                "filename": "prefix.py",
                "digest": recovered["digest"],
            }
            for bad in (
                save,
                dict(save, prefix="true"),
                dict(save, prefix=True, digest=preview["digest"]),
            ):
                self.assertFalse(self.worker.request(bad)["ok"])
                self.assertFalse(Path("prefix.py").exists())
            self.send(**save, prefix=True)
            self.assertEqual(Path("prefix.py").read_text(), source)
            subprocess.run(
                [sys.executable, "-I", "-c", source + "assert row == {'before': 1}"],
                check=True,
            )
            self.send("stop")
            self.assertFalse(self.worker.request(dict(save, prefix=True))["ok"])
            self.assertFalse(
                self.worker.request({"op": "source", "prefix": True})["ok"]
            )
            self.assertEqual(self.send("source")["source"], "")
            self.assertFalse(
                self.worker.request(
                    {"op": "call", "module": "builtins", "name": "dict"}
                )["ok"]
            )

    def test_native_shape_refusal_keeps_the_script_complete(self):
        token = self.send("call", module="builtins", name="list", approval="once")[
            "result"
        ]["token"]
        append = {"op": "invoke", "token": token, "name": "append"}
        before = self.send("source")
        for bad in ({"args": []}, {"args": [1, 2]}, {"kwargs": {"object": 1}}):
            reply = self.worker.request({**append, **bad, "approval": "session"})
            self.assertFalse(reply["ok"])
            self.assertIn("not run", reply["error"])
            self.assertEqual(self.send("source"), before)
        self.assertFalse(self.worker.request(dict(append, args=[1]))["ok"])
        self.send(**append, args=[1], approval="once")
        self.assertIn(".append(1)", self.send("source")["source"])

    def test_scope_and_grants(self):
        request = {
            "op": "call",
            "module": "datetime",
            "name": "date",
            "args": [2024, 2, 29],
        }
        self.assertFalse(self.worker.request(request)["ok"])
        result = self.worker.request({**request, "approval": "session"})["result"]
        self.assertEqual(result["type"], "datetime.date")
        self.assertTrue(self.worker.request(request)["ok"])
        self.send("revoke")
        self.assertFalse(self.worker.request(request)["ok"])
        other = Workspace()
        self.addCleanup(other.close)
        inspect = {"op": "inspect", "token": result["token"]}
        self.assertFalse(other.request(inspect)["ok"])
        self.send("release", token=result["token"])
        self.assertFalse(self.worker.request(inspect)["ok"])
        self.send("reset")
        self.assertEqual(self.send("list")["objects"], [])

    def test_cancel_discards_process(self):
        self.send("list")
        replies = []
        thread = threading.Thread(
            target=lambda: replies.append(
                self.worker.request(
                    {
                        "op": "call",
                        "module": "time",
                        "name": "sleep",
                        "args": [10],
                        "approval": "once",
                    }
                )
            )
        )
        thread.start()
        try:
            deadline = time.monotonic() + 2
            while not self.worker._busy.locked() and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertTrue(self.worker._busy.locked())
            self.assertFalse(self.worker.request({"op": "list"})["ok"])
            self.send("stop")
        finally:
            thread.join(timeout=2)
        self.assertFalse(thread.is_alive())
        self.assertFalse(replies[0]["ok"])
        self.assertEqual(self.send("list")["objects"], [])

    def test_timeout_and_invalid_input(self):
        self.worker.timeout = 0.2
        start = time.monotonic()
        reply = self.worker.request(
            {
                "op": "call",
                "module": "time",
                "name": "sleep",
                "args": [10],
                "approval": "once",
            }
        )
        self.assertFalse(reply["ok"])
        self.assertLess(time.monotonic() - start, 4)
        self.assertFalse(
            self.worker.request({"op": "call", "args": [float("nan")]})["ok"]
        )
        self.assertFalse(
            self.worker.request({"op": "call", "args": ["x" * 300000]})["ok"]
        )
