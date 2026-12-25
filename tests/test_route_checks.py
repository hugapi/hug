"""Check the same route and selection declarations in the CLI and editor."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_lsp import HUG, frame, unpack

BOARD = """from pathlib import Path
Path("imported").touch()
from missing_app import home
hug.page("/board")(home)
@hug.get("/board", ["🦘", "_private"])
def read(): pass
@hug.post(path="/board", include="private-value")
def write(): pass
"""


class RouteChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def cli(self, *args, data, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON="absent", PATH=""),
            input=data,
            check=False,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertEqual(list(self.root.iterdir()), [])
        for marker in [b"_private", b"private-value"]:
            self.assertNotIn(marker, result.stdout + result.stderr)
        return result

    def check(self, source, status=0, *, strict=True):
        args = ["check", "--json", "--stdin", "board.py"]
        if strict:
            args.insert(1, "--strict")
        result = self.cli(*args, data=source.encode(), status=status)
        self.assertEqual(result.stderr, b"")
        return json.loads(result.stdout)["diagnostics"]

    def test_page_reserves_both_methods_for_imported_and_decorated_functions(self):
        get, private, post, invalid = self.check(BOARD, 1)
        human = self.cli("check", "--stdin", "board.py", data=BOARD.encode(), status=1)
        for item, method, line in [(get, "GET", 5), (post, "POST", 7)]:
            self.assertEqual(item["code"], "HUG-ROUTE-001")
            self.assertEqual((item["line"], item["related"]["line"]), (line, 4))
            self.assertIn(method, item["reason"])
            self.assertIn(item["reason"].encode(), human.stderr)
        for item in [private, invalid]:
            self.assertEqual(item["code"], "HUG-OUTPUT-001")
            self.assertIn(item["correction"].encode(), human.stderr)
        self.assertEqual(
            self.check("""
@hug.stream("/board", None)
def events(): pass
@hug.post("/board", include=None)
def write(): pass
"""),
            [],
        )

    def test_invalid_literal_routes_are_errors_without_importing_or_echoing(self):
        for kind in ("page", "ui", "get", "post", "stream"):
            for path in (
                "relative",
                "/hello/{person}",
                "/a//b",
                "/x/..",
                "/./x",
                "/?private-value",
                "/é",
            ):
                with self.subTest(kind=kind, path=path):
                    source = f"@hug.{kind}(path={path!r})\ndef app(): pass"
                    (item,) = self.check(source, 1, strict=False)
                    self.assertEqual(
                        (item["severity"], item["code"]), ("error", "HUG-ROUTE-003")
                    )
                    self.assertIn("Start with /", item["correction"])
        for path in ("/", "/v2.0/team-a_1/", "/.well-known"):
            self.assertEqual(self.check(f"hug.page({path!r})(home)"), [])

    def test_selection_shape_and_duplicates(self):
        for kind in ("get", "post", "stream"):
            for argument in [
                '["_private"]',
                'include="private-value"',
                "include=7",
                '{"name"}',
                "[None]",
                '[""]',
                "[False]",
                '("name","name")',
                '[], include=["name"]',
            ]:
                with self.subTest(kind=kind, argument=argument):
                    source = f'@hug.{kind}("/items", {argument})\ndef items(): pass'
                    (finding,) = self.check(source, 1, strict=False)
                    self.assertEqual(finding["severity"], "error")
                    self.assertEqual(finding["code"], "HUG-OUTPUT-001")
        self.assertEqual(
            self.check("""
@hug.get("/one", [])
@hug.get("/two", include=("name",))
@hug.get("/three", ["name"])
def items(): pass
"""),
            [],
        )

    def test_computed_selection_requires_review(self):
        code = '@hug.post("/save", choose())\ndef save(): pass'
        (item,) = self.check(code, strict=False)
        self.assertEqual(self.check(code, 1), [item])
        self.assertEqual(
            (item["severity"], item["code"]), ("unresolved", "HUG-OUTPUT-002")
        )

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_LSP") == "1", "requires experimental-lsp feature"
    )
    def test_editor_and_cli_agree_on_selections_and_related_route_locations(self):
        doc = {
            "uri": "untitled:board.py",
            "languageId": "python",
            "version": 1,
            "text": BOARD,
        }
        frames = [
            {"method": "initialize", "id": 1, "params": {}},
            {"method": "initialized"},
            {"method": "textDocument/didOpen", "params": {"textDocument": doc}},
            {"method": "shutdown", "id": 2},
            {"method": "exit"},
        ]
        _, opened, _ = unpack(self.cli("lsp", data=b"".join(map(frame, frames))).stdout)
        findings = opened["params"]["diagnostics"]
        for item, cli in zip(findings, self.check(BOARD, 1), strict=True):
            self.assertEqual(item["code"], cli["code"])
            self.assertEqual(item["data"]["correction"], cli["correction"])
            line = cli["line"] - 1
            prefix = BOARD.splitlines()[line][: cli["column"] - 1]
            self.assertEqual(
                item["range"]["start"],
                {"line": line, "character": len(prefix.encode("utf-16-le")) // 2},
            )
            if cli["related"]:
                (related,) = item["relatedInformation"]
                self.assertEqual(
                    related["location"]["range"]["start"]["line"],
                    cli["related"]["line"] - 1,
                )
