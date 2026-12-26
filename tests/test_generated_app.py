"""Run Rust proposals verbatim in a disposable project with the installed worker."""

import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from http.client import HTTPException
from pathlib import Path

from test_runtime import FIXTURE, HUG, request, server

GENERATOR = os.environ.get("HUG_AUTHOR_FIXTURE")

GUARDED = '''"""Café board. Only members can post."""
import hug
from board import create_post, recent_posts  # share the reader


def member(request):
    if request.authorization != "test member":
        raise PermissionError
    return "member"


@hug.page("/", provide={"_actor": member})
def compose(*, _actor):
    # A moved archive must leave this policy alone.
    return hug.column(hug.form(create_post), hug.table(recent_posts, columns=["text"]))'''


def library_app(test):
    files = {
        "parcel_rates/__init__.py": """from .cost import postage as estimate
__all__ = ["estimate"]
""",
        "parcel_rates/cost.py": """from pathlib import Path

Path("imported").touch()

def postage(weight):
    with Path("calls").open("a") as log:
        print(weight, file=log)
    return weight * 125
""",
    }
    (test.root / "parcel_rates").mkdir()
    for name, source in files.items():
        (test.root / name).write_bytes(source.encode())

    def snapshot():
        return {
            path.relative_to(test.root): (path.read_bytes(), path.stat().st_mtime_ns)
            if path.is_file()
            else None
            for path in (test.root / "parcel_rates").rglob("*")
        }

    before = snapshot()
    test.addCleanup(lambda: test.assertEqual(snapshot(), before))
    proposal = GeneratedAppTests.propose(test, "library", json.dumps(files))
    test.assertIn("from parcel_rates import estimate", proposal["app.py"])
    test.assertIn("quote = hug.library.bind(estimate, weight=int)", proposal["app.py"])
    test.assertFalse((test.root / "imported").exists())
    test.assertFalse((test.root / "calls").exists())
    (test.root / "app.py").write_bytes(proposal["app.py"].encode())


@unittest.skipUnless(
    GENERATOR, "Set HUG_AUTHOR_FIXTURE to the author_fixture executable"
)
class GeneratedAppTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def propose(self, mode, source, *args, reject=False):
        def snapshot():
            return {
                path: path.read_bytes() if path.is_file() else None
                for path in self.root.rglob("*")
            }

        before = snapshot()
        result = subprocess.run(
            [Path(GENERATOR).resolve(), mode, *args],
            cwd=self.root,
            input=source,
            encoding="utf-8",
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(snapshot(), before, "Generating changed the project")
        if reject:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn("Cannot inspect", result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        files = json.loads(result.stdout)
        expected = {"app.py", "shipping.py"} if mode == "shipping" else {"app.py"}
        self.assertEqual(set(files), expected)
        return files

    def generate(self, mode, source="", *args):
        files = self.propose(mode, source, *args)
        for name, text in files.items():
            with (self.root / name).open("x", encoding="utf-8") as output:
                output.write(text)

        inspection = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py", "--json"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(inspection.returncode, 0, inspection.stderr)
        bindings = json.loads(inspection.stdout)["bindings"]
        self.assertEqual([(b["kind"], b["name"]) for b in bindings], [("page", "/")])
        return self.enterContext(server(self.root, "app.py", dev=True))

    def form(self, host, **headers):
        status, cookie, page = request(host, **headers)
        self.assertEqual(status, 200, page)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        self.assertIn("_hug_csrf", fields)
        self.assertIn("_hug_form", fields)
        return cookie.split(";")[0], fields, page

    @unittest.skipUnless(
        getattr(math, "__file__", None), "Requires a file-backed math extension"
    )
    def test_generated_compiled_form_uses_a_real_trusted_signature(self):
        extension = Path(math.__file__).parent

        def receipt(target):
            return subprocess.run(
                [
                    HUG,
                    "library",
                    target,
                    "--root",
                    extension,
                    "--inspect",
                    "--trust-library",
                    "--json",
                ],
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                cwd=self.root,
                text=True,
                capture_output=True,
                check=True,
                timeout=15,
            ).stdout

        # A different function with exactly the same parameter shape must fail.
        self.propose("inspected", receipt("math.sin"), extension, reject=True)
        host = self.generate("inspected", receipt("math.sqrt"), extension)
        app = (self.root / "app.py").read_text(encoding="utf-8")
        self.assertIn("from math import sqrt", app)
        self.assertIn("square_root = hug.library.bind(sqrt, x=float)", app)
        self.assertNotIn(str(extension), app)
        for action in ("/sqrt", "/square_root"):
            self.assertEqual(request(host, path=action)[0], 404)
        cookie, fields, page = self.form(host)
        self.assertIn("Square root", page)
        status, _, page = request(host, fields | {"x": "-1"}, Cookie=cookie)
        self.assertEqual(status, 500)
        self.assertNotIn("math domain error", page)
        cookie, fields, _ = self.form(host)
        self.assertEqual(request(host, fields | {"x": "81"}, Cookie=cookie)[0], 303)
        self.assertIn("<pre>9.0</pre>", request(host, Cookie=cookie)[2])

    def test_generated_library_form(self):
        library_app(self)
        host = self.enterContext(server(self.root, "app.py", dev=True))
        cookie, fields, page = self.form(host)
        self.assertIn("Estimate postage", page)
        self.assertTrue((self.root / "imported").exists())
        for path in ("/estimate", "/postage", "/quote"):
            self.assertEqual(request(host, path=path)[0], 404)
        calls = self.root / "calls"
        self.assertFalse(calls.exists())
        status, _, _ = request(host, fields | {"weight": "abc"}, Cookie=cookie)
        self.assertEqual(status, 400)
        self.assertFalse(calls.exists())
        cookie, fields, _ = self.form(host)
        status, _, _ = request(host, fields | {"weight": "10"}, Cookie=cookie)
        self.assertEqual(status, 303)
        status, _, page = request(host, Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn("<pre>1250</pre>", page)
        self.assertEqual(calls.read_text().splitlines(), ["10"])

    def test_attach_archive_then_move_it_without_changing_guarded_page(self):
        app = self.root / "app.py"
        board = self.root / "board.py"
        board.write_bytes((FIXTURE.parents[1] / "board/board.py").read_bytes())
        source = GUARDED.replace("\n", "\r\n")
        app.write_bytes(source.encode())
        files = {"app.py": source, "board.py": board.read_text(encoding="utf-8")}
        attached = self.propose("attach", json.dumps(files))["app.py"]
        self.assertTrue(attached.startswith(source + "\r\n"))
        self.assertNotIn("\n", attached.replace("\r\n", ""))
        self.assertEqual(attached.count("from board import"), 1)
        app.write_bytes(attached.encode())
        member = {"Authorization": "test member"}
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(request(host)[0], 403)
            cookie, form, _ = self.form(host, **member)
            form.update(email="ada@example.org", text="Published message")
            self.assertEqual(request(host, form, Cookie=cookie)[0], 403)
            self.assertEqual(request(host, form, Cookie=cookie, **member)[0], 303)
            status, _, page = request(host, path="/archive")
            self.assertEqual(status, 200)
            self.assertIn("Published message", page)
            self.assertNotIn("ada@example.org", page)
            self.assertNotIn("<form", page)

        files["app.py"] = attached
        moved = self.propose("move", json.dumps(files))["app.py"]
        self.assertEqual(moved, attached.replace('"/archive"', '"/history"'))
        app.write_bytes(moved.encode())
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(request(host, path="/archive")[0], 404)
            status, _, page = request(host, path="/history")
            self.assertEqual(status, 200)
            self.assertIn("Published message", page)
            self.assertNotIn("ada@example.org", page)
            self.assertEqual(request(host)[0], 403)
            self.form(host, **member)

    def test_board_imports_at_runtime_and_clears_only_a_successful_message(self):
        source = (FIXTURE.parents[1] / "board/board.py").read_text(encoding="utf-8")
        source += '\nfrom pathlib import Path\nPath("imported").touch()\n'
        (self.root / "board.py").write_text(source, encoding="utf-8")
        host = self.generate("board", source)
        self.assertTrue((self.root / "imported").is_file())
        cookie, form, page = self.form(host)
        self.assertIn("Generated board", page)
        self.assertIn("Publish message", page)
        self.assertIn(f'data-refresh-on="{form["_hug_form"]}"', page)
        data = form | {"email": "invalid", "text": "Draft message"}
        status, _, page = request(host, data, Cookie=cookie)
        self.assertEqual(status, 400)
        self.assertIn('value="Draft message"', page)
        self.assertFalse((self.root / "board.sqlite3").exists())
        data["email"] = "ada@example.org"
        self.assertEqual(request(host, data, Cookie=cookie)[0], 303)
        status, _, page = request(host, Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn('value="ada@example.org"', page)
        self.assertIn('name="text" autofocus', page)
        self.assertNotIn('aria-invalid="true"', page)
        self.assertNotIn('value="Draft message"', page)
        self.assertEqual(page.count("Draft message"), 1)
        public = request(host)[2]
        self.assertIn("Draft message", public)
        self.assertNotIn("ada@example.org", public)

    def test_shipping_replace_typed_placeholder_and_use_new_handler(self):
        host = self.generate("shipping")
        cookie, fields, page = self.form(host)
        self.assertIn("Calculate shipping", page)
        self.assertIn('name="weight"', page)
        self.assertIn('name="international"', page)
        self.assertEqual(
            request(host, fields | {"weight": "10"}, Cookie=cookie)[0], 500
        )

        path = self.root / "shipping.py"
        stub = path.read_text(encoding="utf-8")
        self.assertEqual(stub.count("raise NotImplementedError"), 1)
        edit = self.root / "shipping.tmp"
        edit.write_text(
            stub.replace(
                "raise NotImplementedError",
                "return weight * (4.50 if international else 1.25)",
            ),
            encoding="utf-8",
        )
        edit.replace(path)

        # A restarted worker issues a fresh session. Poll only reads, never retry a write.
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                status, _, page = request(host, Cookie=cookie)
                if (
                    status == 200
                    and fields["_hug_csrf"] not in page
                    and 'name="_hug_csrf"' in page
                ):
                    break
            except (OSError, HTTPException):
                pass
            time.sleep(0.05)
        else:
            self.fail("The generated app did not reload shipping.py")

        for values, expected in (({}, "12.5"), ({"international": "true"}, "45.0")):
            cookie, fields, _ = self.form(host)
            data = fields | {"weight": "10"} | values
            self.assertEqual(request(host, data, Cookie=cookie)[0], 303)
            status, _, page = request(host, Cookie=cookie)
            self.assertEqual(status, 200)
            self.assertIn(f"<pre>{expected}</pre>", page)

    def test_untouched_shipping_then_express_and_broken_annotation_recovery(self):
        path = self.root / "file.py"
        path.write_bytes(FIXTURE.read_bytes())
        original = path.read_text(encoding="utf-8")
        host = self.generate("existing", original)
        self.assertEqual(path.read_bytes(), FIXTURE.read_bytes())
        entry = (self.root / "app.py").read_bytes()

        def quote(expected, **options):
            cookie, fields, _ = self.form(host)
            values = fields | {"weight": "10"} | options
            self.assertEqual(request(host, values, Cookie=cookie)[0], 303)
            status, _, page = request(host, Cookie=cookie)
            self.assertEqual(status, 200)
            self.assertIn(f"<pre>{expected}</pre>", page)

        def edit(source, expected):
            temp = path.with_suffix(".tmp")
            temp.write_text(source, encoding="utf-8")
            temp.replace(path)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                try:
                    status, _, page = request(host)
                    if expected is None:
                        if status == 503 and "did not run" in page:
                            return
                    elif status == 200 and expected in page:
                        return
                except (OSError, HTTPException):
                    if os.name == "nt" and expected is None:
                        return
                time.sleep(0.05)
            self.fail(f"Did not observe expected reload state {expected!r}")

        quote("12.5")
        quote("45.0", international="true")
        express = original.replace("False):", "False, express: bool = False):").replace(
            "return weight", "return (5 if express else 0) + weight"
        )
        edit(express, 'name="express"')
        quote("17.5", express="true")
        edit(express.replace("weight: float", "weight: float["), None)
        edit(express, 'name="express"')
        quote("50.0", international="true", express="true")
        self.assertEqual((self.root / "app.py").read_bytes(), entry)
