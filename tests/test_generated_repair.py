"""Follow a real board input rename from working form through reviewed repair."""

import json
import os
import re
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from test_runtime import FIXTURE, request, server

GENERATOR = os.environ.get("HUG_REPAIR_FIXTURE")


@unittest.skipUnless(
    GENERATOR, "Set HUG_REPAIR_FIXTURE to the repair_fixture executable"
)
class GeneratedRepairTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"
        self.board = self.root / "board.py"

    def propose(self, command, workspaces):
        def snapshot():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

        original = snapshot()
        proc = subprocess.run(
            [Path(GENERATOR).resolve(), command],
            cwd=self.root,
            input=json.dumps(workspaces),
            check=False,
            capture_output=True,
            encoding="utf-8",
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(snapshot(), original)
        files = json.loads(proc.stdout)
        self.assertEqual(set(files), {"app.py"})
        return files["app.py"]

    def form(self, host):
        status, cookie, page = request(host)
        self.assertEqual(status, 200, page)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        self.assertIn("_hug_csrf", fields)
        self.assertIn(f'data-refresh-on="{fields["_hug_form"]}"', page)
        return cookie.split(";")[0], fields, page

    def posts(self):
        with closing(sqlite3.connect(self.root / "board.sqlite3")) as db:
            return [
                json.loads(row[0])
                for row in db.execute(
                    "SELECT payload FROM hug_records WHERE collection='posts' ORDER BY id"
                )
            ]

    def test_repair_keeps_reader_and_existing_posts(self):
        source = (FIXTURE.parents[1] / "board/board.py").read_text(encoding="utf-8")
        actions = source.partition("@hug.page(")[0]
        self.board.write_text(actions, encoding="utf-8")
        page = self.propose("draft", {"board.py": actions})
        self.app.write_text(page, encoding="utf-8")
        before = {"board.py": actions, "app.py": page}
        with server(self.root, "app.py", dev=True) as host:
            cookie, fields, _ = self.form(host)
            data = fields | {"email": "ada@example.org", "text": "First post"}
            self.assertEqual(request(host, data, Cookie=cookie)[0], 303)
            stale_cookie, stale_fields, _ = self.form(host)
        original = self.posts()
        self.assertEqual([post["text"] for post in original], ["First post"])

        renamed = actions.replace("text: Annotated", "message_body: Annotated").replace(
            "Post(email, text,", "Post(email, message_body,"
        )
        self.board.write_text(renamed, encoding="utf-8")
        with server(self.root, "app.py", dev=True) as host:
            status, _, error = request(host)
            self.assertEqual(status, 500)
            self.assertNotIn("<form", error)
            stale = stale_fields | {"email": "ada@example.org", "text": "Stale post"}
            self.assertEqual(request(host, stale, Cookie=stale_cookie)[0], 403)
        self.assertEqual(self.posts(), original)

        after = before | {"board.py": renamed}
        repaired = self.propose("repair", [before, after])
        self.assertEqual(
            repaired,
            page.replace(
                'clear_on_success=["text"]', 'clear_on_success=["message_body"]'
            ).replace('focus_on_success="text"', 'focus_on_success="message_body"'),
        )
        self.app.write_text(repaired, encoding="utf-8")
        with server(self.root, "app.py", dev=True) as host:
            cookie, fields, page = self.form(host)
            self.assertIn('name="message_body"', page)
            self.assertIn("First post", page)
            # Use the current session to distinguish stale input from expired CSRF.
            old = fields | {"email": "eve@example.org", "text": "Stale post"}
            self.assertEqual(request(host, old, Cookie=cookie)[0], 400)
            self.assertEqual(self.posts(), original)
            data = fields | {"email": "bad", "message_body": "Second post"}
            status, _, invalid = request(host, data, Cookie=cookie)
            self.assertEqual(status, 400)
            self.assertIn('value="Second post"', invalid)
            self.assertEqual(self.posts(), original)
            data["email"] = "eve@example.org"
            self.assertEqual(request(host, data, Cookie=cookie)[0], 303)
            status, _, result = request(host, Cookie=cookie)
            self.assertEqual(status, 200)
            self.assertIn('value="eve@example.org"', result)
            self.assertIn('name="message_body" autofocus', result)
            self.assertNotIn('aria-invalid="true"', result)
            self.assertNotIn('value="Second post"', result)
            self.assertEqual(result.count("Second post"), 1)
            public = request(host)[2]
            self.assertIn("First post", public)
            self.assertIn("Second post", public)
            self.assertNotIn("ada@example.org", public)
            self.assertNotIn("eve@example.org", public)
        saved = self.posts()
        self.assertEqual(saved[:-1], original)
        self.assertEqual(saved[-1]["text"], "Second post")
        self.assertEqual(saved[-1]["_email"], "eve@example.org")
