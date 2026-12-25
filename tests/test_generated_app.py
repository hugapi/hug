"""Run Rust proposals verbatim in a disposable project with the installed worker."""

import json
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


@unittest.skipUnless(
    GENERATOR, "Set HUG_AUTHOR_FIXTURE to the author_fixture executable"
)
class GeneratedAppTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def generate(self, mode, source=""):
        def snapshot():
            return {
                path: path.read_bytes() if path.is_file() else None
                for path in self.root.rglob("*")
            }

        before = snapshot()
        result = subprocess.run(
            [Path(GENERATOR).resolve(), mode],
            cwd=self.root,
            input=source,
            encoding="utf-8",
            capture_output=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(snapshot(), before, "Generating changed the project")
        files = json.loads(result.stdout)
        expected = {"app.py"} if mode == "board" else {"app.py", "shipping.py"}
        self.assertEqual(set(files), expected)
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

    def form(self, host):
        status, cookie, page = request(host)
        self.assertEqual(status, 200, page)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        self.assertIn("_hug_csrf", fields)
        self.assertIn("_hug_form", fields)
        return cookie.split(";")[0], fields, page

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
