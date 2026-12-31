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

    def test_cli_bounds_on_a_route_explain_scope_without_failing_strict(self):
        source = """from pathlib import Path
Path("imported").touch()
import hug

@hug.get("/adult")
@hug.bounds(age=(18, None))  # private-value
def adult(age: int):
    return age
"""
        (note,) = self.check(source)
        self.assertEqual((note["code"], note["severity"]), ("HUG-CLI-002", "note"))
        self.assertEqual((note["line"], note["related"]["line"]), (6, 5))
        self.assertIn("CLI", note["reason"])
        self.assertIn("HTTP", note["reason"])
        self.assertIn("hug.Range", note["correction"])
        result = self.cli("check", "--stdin", "board.py", data=source.encode())
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"HUG-CLI-002", result.stderr)

    def test_inferred_http_paths(self):
        for verb in ("get", "post", "put", "delete", "patch", "head", "options"):
            for declaration in (
                f"{verb}()",
                f'route("{verb}")',
                f'route("{verb}",None)',
                f"{verb}(path=None)",
            ):
                source = f'@hug.{declaration}\ndef item(): pass\n@hug.{verb}("/item")\ndef other(): pass'
                self.assertEqual(
                    [item["code"] for item in self.check(source, 1)],
                    ["HUG-ROUTE-001"],
                    declaration,
                )

    def test_reserved_arguments(self):
        for path, name in [
            ("/id", "hug_user"),
            ("/id", "hug_session"),
            ("/{request}", "request"),
            ("/{response}", "response"),
        ]:
            source = f'@hug.get("{path}")\ndef show({name}): pass'
            self.assertEqual(self.check(source, 1)[0]["code"], "HUG-ROUTE-004")
            self.assertEqual(
                self.check(source.replace(f"({name})", f"({name}: str)")), []
            )

    def test_composed_and_converted_directives(self):
        self.assertEqual(
            self.check("""import hug
def load(id: int) -> str: pass
@hug.get("/a/{id}")
@hug.inject(hug_row=load)
def show(hug_row): return hug_row
"""),
            [],
        )
        for option in ("args=None", "args={'other':int}", "provide={'_db':db}"):
            source = f'@hug.get("/m", {option})\ndef m(hug_user,other): pass'
            self.assertEqual(self.check(source, 1)[0]["code"], "HUG-ROUTE-004")
        self.assertEqual(
            self.check('@hug.get("/m",args={"hug_user":str})\ndef m(hug_user): pass'),
            [],
        )
        self.assertEqual(
            self.check(
                '@hug.get("/m",args=config)\ndef m(hug_user): pass', strict=False
            )[0]["severity"],
            "unresolved",
        )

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
                "/hello/{person}.html",
                "/hello/{person}/{person}",
                "/hello/{_private}",
                "/hello/{*path}",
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

    def test_versioned_aliases(self):
        source = """import hug
@hug.get("/echo", versions=False)
def bare(): pass
@hug.get(("/echo","/repeat"), versions=range(1, 4))
def numbered(): pass
"""
        self.assertEqual(self.check(source), [])
        (conflict,) = self.check(source + "hug.get('/v2/repeat')(other)", 1)
        self.assertEqual(
            (conflict["code"], conflict["related"]["line"]), ("HUG-ROUTE-001", 4)
        )
        (unknown,) = self.check(
            source + "hug.get('/repeat',versions=choose())(other)", strict=False
        )
        self.assertEqual(unknown["severity"], "unresolved")

        self.assertEqual(
            self.check("""@hug.get(("/u/{i}", "/user/{i}"), args={"i":int})
def read(i):return i"""),
            [],
        )
        for option in ("", "versions=1", "versions=False", "examples='i=abc'"):
            self.assertEqual(
                self.check(f"@hug.get('/u/{{i}}', {option})\ndef read(i):return i"),
                [],
            )
        dynamic = self.check(
            "@hug.get('/u/{i}', versions=V)\ndef read(i):return i", strict=False
        )
        self.assertEqual(
            [(d["code"], d["severity"]) for d in dynamic],
            [("HUG-ROUTE-002", "unresolved")],
        )
        for bad, code in (
            ("bad//path", "HUG-ROUTE-003"),
            ("/x/{missing}", "HUG-ROUTE-004"),
        ):
            findings = self.check(
                f"@hug.get('{bad}',versions=choose())\ndef show():pass", 1, strict=False
            )
            self.assertIn(
                (code, "error"), [(item["code"], item["severity"]) for item in findings]
            )

    def test_required_route_inputs_and_matching_method_pairs(self):
        self.assertEqual(
            self.check("""
from typing import Annotated, Literal
from datetime import date
@hug.get('/books/{book_id}')
def book(book_id: int, /): pass
def save(*, book_id: str, title: str): pass
hug.post('/books/{book_id}')(save)
@hug.page('/edition/{language}/{day}/')
def edition(language: Literal["en","fr"], day: date): pass
@hug.stream('/changes/{n}')
def changes(n: Annotated[int, "number"]): pass
"""),
            [],
        )
        for signature in (
            "",
            "other: int",
            "item: int = 1",
            "item: str | None",
            "item: list[str]",
            "item: Annotated[str, hug.Email()]",
        ):
            with self.subTest(signature=signature):
                text = '@hug.get("/books/{item}")\ndef book(' + signature + "): pass"
                (item,) = self.check(text, 1, strict=False)
                self.assertEqual((item["code"], item["line"]), ("HUG-ROUTE-004", 1))
                self.assertIn("item: str", item["correction"])
        for source in [
            'hug.page("/{item}")(imported)',
            '@hug.get("/{item}")\ndef book(item: Custom): pass',
        ]:
            (item,) = self.check(source, strict=False)
            self.assertEqual(
                (item["code"], item["severity"]), ("HUG-ROUTE-004", "unresolved")
            )
            self.assertEqual(self.check(source, 1), [item])
        for kind in ("ui", "assets"):
            text = (
                f'hug.{kind}("/books/{{item}}", directory="private-value")'
                if kind == "assets"
                else '@hug.ui("/books/{item}")\ndef show(item: str): pass'
            )
            (item,) = self.check(text, 1)
            self.assertEqual(item["code"], "HUG-ROUTE-003")

    def test_route_choices_must_fit_in_one_segment(self):
        for value in [
            "",
            ".",
            "..",
            "private-value/next",
            "x\\y",
            "x%",
            "a\nb",
            "é",
            "blue sky",
        ]:
            for alias in (True, False):
                choice = f'Literal["plain", {value!r}]'
                declaration = f"Kind = {choice}\n" if alias else ""
                hint = "Kind" if alias else choice
                source = (
                    "from typing import Literal\n"
                    + declaration
                    + '@hug.get("/items/{item}")\n'
                    + f"def show(item: {hint}): pass"
                )
                with self.subTest(alias=alias, value=value):
                    if value in ("é", "blue sky"):
                        self.assertEqual(self.check(source), [])
                    else:
                        (issue,) = self.check(source, 1, strict=False)
                        self.assertEqual(issue["code"], "HUG-ROUTE-004")

    def test_more_specific_json_paths_in_both_registration_orders(self):
        pattern = '@hug.get("/books/{item}")\ndef book(item: str): pass'
        for other in [
            '@hug.get("/books/new")\ndef latest(): pass',
            '@hug.post("/books/new")\ndef save(): pass',
            '@hug.route("PUT", "/{section}/{key}")\ndef save(section: str, key: str): pass',
        ]:
            for pair in [(pattern, other), (other, pattern)]:
                with self.subTest(pair=pair):
                    self.assertEqual(self.check("\n".join(pair)), [])

    def test_overlaps_in_both_registration_orders(self):
        path = '@hug.get("/books/{item}")\ndef book(item: str): pass'
        mount = 'hug.assets("/books", directory="private-value")'
        for first, second in [
            (path, '@hug.page("/books/new")\ndef save(): pass'),
            (path, '@hug.stream("/books/new")\ndef lines(): pass'),
            (path, '@hug.post("/{section}/new")\ndef save(section: str): pass'),
            (path, '@hug.page("/books/{key}")\ndef show(key: str): pass'),
            (path, mount),
            (mount, '@hug.get("/{section}/logo")\ndef logo(section: str): pass'),
            (mount, '@hug.get("/books/new")\ndef new(): pass'),
            (mount, 'hug.assets("/books/more", directory="assets")'),
        ]:
            for a, b in [(first, second), (second, first)]:
                with self.subTest(first=a, second=b):
                    (issue,) = self.check(a + "\n" + b, 1)
                    self.assertEqual(issue["code"], "HUG-ROUTE-001")
                    self.assertEqual(issue["related"]["line"], 1)
                    self.assertEqual(issue["line"], len(a.splitlines()) + 1)
        self.assertEqual(
            self.check(path + '\n@hug.post("/books/new/")\ndef new(): pass'), []
        )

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
