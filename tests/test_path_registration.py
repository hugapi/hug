"""Path parameters across authored routes. No live callbacks during planning."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, request, server


class RegisteredPaths(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.root / "app.py"

    def check(self, code):
        self.script.write_text("import hug\nfrom pathlib import Path\n" + code)
        result = subprocess.run(
            [HUG, "check", "--runtime", "app.py", "--json"],
            check=False,
            capture_output=True,
            cwd=self.root,
            timeout=10,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        )
        self.assertNotEqual(result.returncode, 0, result)
        self.assertNotIn(b"private-canary", result.stdout + result.stderr)
        self.assertFalse((self.root / "called").exists())
        return json.loads(result.stdout)["diagnostics"]

    def test_reject_conflicts_in_both_orders(self):
        (self.root / "static").mkdir()
        pattern = 'hug.get("/books/{item}")(read)'
        for other in [
            'hug.page("/books/new")(read)',
            'hug.get("/books/{name}")(read)',
            'hug.post("/{section}/new")(read)',
            'hug.stream("/books/new")(read)',
            'hug.page("/{section}/new")(read)',
            'hug.assets("/books", directory="static")',
        ]:
            for pair in [(pattern, other), (other, pattern)]:
                with self.subTest(pair=pair):
                    self.check(
                        'def read(item: str): Path("called").touch()\n'
                        + "\n".join(pair)
                    )

    def test_literal_wins_on_loopback_in_either_order(self):
        dynamic = '@hug.get("/users/{user}")\ndef lookup(user: str): return user'
        fixed = '@hug.get("/users/me")\ndef current(): return "current"'
        for pair in [(dynamic, fixed), (fixed, dynamic)]:
            self.script.write_text("import hug\n" + "\n".join(pair))
            with self.subTest(pair=pair), server(self.root, "app.py", dev=True) as host:
                for path, value in [("/users/me", "current"), ("/users/x", "x")]:
                    status, _, body = request(host, path=path)
                    self.assertEqual((status, json.loads(body)), (200, value))
                self.assertEqual(request(host, path="/users/m%65")[0], 400)

    def test_capture_requires_one_visible_required_scalar(self):
        for declaration in (
            "other: int",
            "item: int = 2",
            "item: int | None",
            "item: list[str]",
        ):
            with self.subTest(declaration=declaration):
                (issue,) = self.check(
                    '@hug.get("/books/{item}")\n'
                    + f'def read({declaration}): Path("called").touch()'
                )
                self.assertEqual(issue["code"], "HUG-ROUTE-004")
        self.check('@hug.ui("/books/{item}")\ndef read(item: int): pass')
        self.check('@hug.get("/books/{_private-canary}")\ndef read(item: int): pass')

    def test_stream_path_and_query_validate_before_invocation(self):
        self.script.write_text("""import hug
from pathlib import Path
from collections.abc import Iterator

@hug.stream("/books/{item}/lines")
def lines(item: int, count: int=1) -> Iterator[int]:
    Path("called").touch()
    for i in range(count):
        yield item + i
""")
        with server(self.root, "app.py", dev=True) as host:
            for uri, code in [
                ("/books/bad/lines", "invalid_integer"),
                ("/books/4/lines?item=5", "duplicate_source"),
            ]:
                status, _, body = request(host, path=uri)
                self.assertEqual(status, 400)
                self.assertEqual(json.loads(body)["errors"][0]["code"], code)
            self.assertFalse((self.root / "called").exists())
            status, _, body = request(host, path="/books/4/lines?count=2")
            self.assertEqual((status, body.splitlines()), (200, ["4", "5"]))

    @unittest.skipUnless(importlib.util.find_spec("jinja2"), "requires hug[templates]")
    def test_template_is_fixed_and_escapes_the_segment(self):
        (self.root / "templates").mkdir()
        (self.root / "templates/book.html").write_text("{{ book }} / {{ copies }}")
        self.script.write_text("""import hug
from pathlib import Path

@hug.page("/books/{book}", template="book.html")
def book_view(book: str, copies: int=1):
    Path("called").touch()
    return {"book":book,"copies":copies}
""")
        with server(self.root, "app.py", dev=True) as host:
            for suffix in ("bad%2Fpart", "%252e", "%5C", "%00", "%ff", "Ada?book=Lin"):
                self.assertEqual(request(host, path="/books/" + suffix)[0], 400)
            self.assertFalse((self.root / "called").exists())
            status, _, body = request(host, path="/books/%3Cb%3E+%C3%A9?copies=2")
            self.assertEqual((status, body), (200, "&lt;b&gt;+é / 2"))
