"""Compare source inspection with public bytes from two fresh board stores."""

import json
import os
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing

import test_board
from test_runtime import HUG, api_request, request, server

EMAIL = "board-marker@example.org"
TABLE = {"X-Hug-Table": "recent_posts"}


class BoardExposure(unittest.TestCase):
    cli = test_board.Board.cli

    def setUp(self):
        test_board.Board.setUp(self)
        self.source = self.script.read_text()

    def inspect_cli(self, *args, status=0):
        env = dict(os.environ, HUG_PYTHON=sys.executable)
        if "--runtime" not in args:
            env.update(PATH="", HUG_PYTHON="missing")
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            check=False,
            env=env,
            timeout=10,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("_email", result.stdout)
        return result.stdout

    def test_source_reports_public_field_added_without_starting_python(self):
        for name, field in (("before", "_email"), ("after", "email")):
            self.script.write_text(self.source.replace("_email: str", f"{field}: str"))
            self.inspect_cli("check", "--strict", "--json", "board.py")
            snapshot = self.inspect_cli("inspect", "recent_posts", "--json")
            fields = {
                item["name"]: item["type"]
                for item in json.loads(snapshot)["output_fields"]
            }
            expected = {"created": "datetime", "text": "str"}
            if field == "email":
                expected["email"] = "str"
            self.assertEqual(fields, expected)
            (self.root / f"{name}.json").write_text(snapshot)
        report = self.inspect_cli(
            "diff", "--strict", "before.json", "after.json", status=1
        )
        self.assertIn("output field added", report)
        self.assertIn("email", report)
        self.assertFalse((self.root / "board.sqlite3").exists())

    def test_only_registered_history_claims_a_known_output(self):
        for name, field in (("before", "_email"), ("after", "email")):
            self.script.write_text(
                self.source.replace("_email: str", f"{field}: str")
                + '\nhug.post("/history")(recent_posts)\n'
            )
            snapshot = self.inspect_cli("inspect", "--runtime", "board.py", "--json")
            (self.root / f"{name}.json").write_text(snapshot)
        report = json.loads(
            self.inspect_cli(
                "diff", "--strict", "--json", "before.json", "after.json", status=1
            )
        )
        self.assertCountEqual(
            [(c["binding"]["name"], c["kind"], c["field"]) for c in report["changes"]],
            [("/", "unknown", None), ("/history", "output_added", "items.email")],
        )
        self.assertFalse((self.root / "board.sqlite3").exists())

    def check_outputs(self, field):
        self.cli("create_post", EMAIL, "Sunrise")
        with closing(sqlite3.connect(self.root / "board.sqlite3")) as db:
            (payload,) = db.execute("SELECT payload FROM hug_records").fetchone()
            self.assertEqual(json.loads(payload)[field], EMAIL)

        output = self.cli("recent_posts").stdout
        with server(self.root, "recent_posts", api=True) as host:
            status, raw = api_request(host, "/recent-posts", "{}")
            self.assertEqual(status, 200, raw)
        self.assertEqual(json.loads(output), json.loads(raw))
        for result in (output, raw.decode()):
            (item,) = json.loads(result)["items"]
            self.assertEqual(item["text"], "Sunrise")
            self.assertNotIn("_email", result)
            if field == "email":
                self.assertEqual(item["email"], EMAIL)
            else:
                self.assertNotIn(EMAIL, result)
                self.assertNotIn("email", item)

        with server(self.root, "board.py", dev=True) as host:
            for headers in ({}, TABLE):
                status, _, html = request(host, **headers)
                self.assertEqual(status, 200, html)
                self.assertIn("Sunrise", html)
                self.assertNotIn(EMAIL, html)

    def test_stored_private_field_never_leaves_reader(self):
        self.check_outputs("_email")

    def test_public_field_expands_reader_but_table_remains_narrow(self):
        self.script.write_text(self.source.replace("_email: str", "email: str"))
        self.check_outputs("email")

    def test_stale_column_points_back_to_reader_without_reading_rows(self):
        source = self.source.replace(
            'columns=["created", "text"]', 'columns=["created", "txet"]'
        )
        self.script.write_text(source)
        result = self.inspect_cli("check", "--strict", "--json", "board.py", status=1)
        (error,) = json.loads(result)["diagnostics"]
        self.assertEqual(error["code"], "HUG-TABLE-001")
        lines = source.splitlines()
        self.assertIn('"txet"', lines[error["line"] - 1])
        self.assertIn("def recent_posts(", lines[error["related"]["line"] - 1])
        self.assertNotIn("txet", result)
        self.assertFalse((self.root / "board.sqlite3").exists())
        self.script.write_text(self.source)
        self.inspect_cli("check", "--strict", "--json", "board.py")

    def test_private_column_refused_even_with_data_present(self):
        self.cli("create_post", EMAIL, "Sunrise")
        self.script.write_text(
            self.source.replace('columns=["created"', 'columns=["_email"')
        )
        self.assertIn(
            "HUG-TABLE-001",
            self.inspect_cli("check", "--strict", "--json", "board.py", status=1),
        )
        with server(self.root, "board.py", dev=True) as host:
            for headers in ({}, TABLE):
                status, _, html = request(host, **headers)
                self.assertEqual(status, 500)
                self.assertNotIn("Sunrise", html)
                self.assertNotIn(EMAIL, html)

    def test_split_page_checks_public_row_and_alias_without_loading_python(self):
        model, page = self.source.split("@hug.page", 1)
        self.script.write_text(model)
        app = self.root / "app.py"
        content = (
            "import hug\nfrom board import create_post, recent_posts as feed\n@hug.page"
            + page.replace("recent_posts,", "feed,")
        )
        app.write_text(content)
        self.inspect_cli("check", "--strict", "--json", "app.py")
        app.write_text(
            content.replace(
                'columns=["created", "text"]', 'columns=["created", "txet"]'
            )
        )
        report = self.inspect_cli("check", "--strict", "--json", "app.py", status=1)
        (error,) = json.loads(report)["diagnostics"]
        self.assertEqual(error["code"], "HUG-TABLE-001")
        self.assertEqual(error["related"]["line"], 2)
        self.assertIn("recent_posts in board.py:", error["correction"])
        self.assertNotIn("txet", report)

        # Do not make a claim about an ambiguous or replaced target.
        app.write_text(app.read_text() + "\nfeed = replacement\n")
        self.inspect_cli("check", "--strict", "--json", "app.py")
        self.assertFalse((self.root / "board.sqlite3").exists())
