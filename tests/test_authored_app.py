"""Run a sibling app with the installed Hug worker, without an editor."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from http.client import HTTPException
from pathlib import Path

from test_runtime import HUG, request, server

ROOT = Path(__file__).resolve().parents[1]

PROTECTED = """import hug
from pathlib import Path
from board import create_post, recent_posts

def member(request):
    if request.authorization != "test member" or Path("revoked").exists():
        raise PermissionError
    return "member"

@hug.page("/", provide={"_actor": member})
def compose(*, _actor):
    return hug.form(create_post)

@hug.page("/archive", provide={"_actor": member})
def archive(*, _actor):
    return hug.table(recent_posts, columns=["text"])
"""

STUB = """def send(
    *,
    message: str,
) -> str:
    raise NotImplementedError
"""

IMPLEMENTED = STUB.replace(
    "raise NotImplementedError",
    '''"""Save message"""
    from pathlib import Path
    with Path("messages").open("a") as file:
        print(message, file=file)
    return "Saved"''',
)


class AuthoredAppTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"
        self.board = self.root / "board.py"
        shutil.copy(ROOT / "examples/board/board.py", self.board)
        guide = (ROOT / "docs/authored-app.md").read_text(encoding="utf-8")
        self.example = guide.split("```python\n")[1].split("```")[0]
        self.app.write_text(self.example)

    def inspect_app(self, *args):
        return subprocess.run(
            [HUG, "inspect", "--runtime", "app.py", *args],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            timeout=10,
            capture_output=True,
            text=True,
        )

    def form(self, host, key, **headers):
        status, cookie, page = request(host, **headers)
        self.assertEqual(status, 200, page)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        self.assertEqual(fields["_hug_form"], key)
        self.assertIn("_hug_csrf", fields)
        return fields, {"Cookie": cookie.split(";")[0], **headers}

    def test_imports_alone_register_nothing(self):
        self.app.write_text("from board import create_post, recent_posts, home\n")
        result = self.inspect_app()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No matching registration", result.stderr)

    def test_only_entry_module_routes_and_lifespans_run(self):
        with self.board.open("a") as file:
            file.write("""
@hug.get("/board-only")
def extra():
    return "private route"

@hug.lifespan
def library_hook():
    raise AssertionError("imported hook ran")
    yield
""")
        with self.app.open("a") as file:
            file.write("""
@hug.lifespan
def app_hook():
    from pathlib import Path
    Path("started").touch()
    yield
""")
        result = self.inspect_app("--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        snapshot = json.loads(result.stdout)
        self.assertEqual(snapshot["lifespans"], 1)
        self.assertEqual(
            [(b["kind"], b["name"]) for b in snapshot["bindings"]],
            [("page", "/"), ("page", "/archive")],
        )
        self.assertFalse((self.root / "started").exists())
        with server(self.root, "app.py", dev=True) as host:
            self.assertTrue((self.root / "started").exists())
            self.assertEqual(request(host, path="/board-only")[0], 404)
            fields, headers = self.form(host, "create_post")
            fields.update(email="test@example.org", text="First entry")
            self.assertEqual(request(host, fields, **headers)[0], 303)
            status, _, page = request(host, path="/archive")
            self.assertEqual(status, 200)
            self.assertIn("First entry", page)
            self.assertNotIn("test@example.org", page)
            self.assertNotIn("<form", page)

    def test_page_reserves_both_methods_in_its_own_module(self):
        for kind, method in (("get", "GET"), ("post", "POST"), ("page", "GET")):
            with self.subTest(kind=kind):
                self.app.write_text(
                    self.example
                    + f'\n@hug.{kind}("/archive")\ndef other(): return "extra"\n'
                )
                result = self.inspect_app()
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(
                    result.stderr, rf"Duplicate {method} /archive at lines \d+ and \d+"
                )

    def test_page_checks_access_again_before_calling_imported_functions(self):
        self.app.write_text(PROTECTED)
        with server(self.root, "app.py", dev=True) as host:
            for path in ("/", "/archive"):
                self.assertEqual(request(host, path=path)[0], 403)
            fields, headers = self.form(
                host, "create_post", Authorization="test member"
            )
            fields.update(email="test@example.org", text="Denied entry")
            revoked = self.root / "revoked"
            revoked.touch()
            self.assertEqual(request(host, fields, **headers)[0], 403)
            self.assertEqual(request(host, path="/archive", **headers)[0], 403)
            revoked.unlink()
            status, _, page = request(host, path="/archive", **headers)
            self.assertEqual(status, 200)
            self.assertNotIn("Denied entry", page)

    def test_edit_imported_typed_stub_without_replaying_failed_submit(self):
        actions = self.root / "actions.py"
        actions.write_text(STUB)
        self.app.write_text("""import hug
from actions import send

@hug.page("/")
def home():
    return hug.column(hug.heading(send.__doc__ or "Draft"), hug.form(send))
""")
        messages = self.root / "messages"
        with server(self.root, "app.py", dev=True) as host:
            fields, headers = self.form(host, "send")
            self.assertEqual(
                request(host, fields | {"message": "draft"}, **headers)[0], 500
            )
            replacement = self.root / "new.tmp"
            replacement.write_text(IMPLEMENTED)
            replacement.replace(actions)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                try:
                    status, _, page = request(host)
                    if status == 200 and "Save message" in page:
                        break
                except (OSError, HTTPException):
                    pass
                time.sleep(0.05)
            else:
                self.fail("Editing imported actions.py did not reload the page")
            self.assertFalse(messages.exists())
            fields, headers = self.form(host, "send")
            self.assertEqual(
                request(host, fields | {"message": "done"}, **headers)[0], 303
            )
            self.assertEqual(messages.read_text().splitlines(), ["done"])
